#!/usr/bin/env bash
# scripts/build-iso-tacklebox.sh — build a TunaOS live ISO via tacklebox.
#
# tacklebox (https://github.com/tuna-os/tacklebox) is a Go-based bootc →
# bootable-media orchestrator. Its `--iso` target produces a UEFI live ISO
# from a bootc OCI ref with no anaconda dependency (uses systemd-boot +
# dmsquash-live). This replaces the previous osbuild image-builder-cli
# approach for simpler, more reliable ISO generation.
#
# Usage:
#   sudo ./scripts/build-iso-tacklebox.sh <variant> <flavor> [<repo>] [<tag>]
#     variant   yellowfin | albacore | skipjack | bonito
#     flavor    base | gnome | gnome-hwe | kde | …
#     repo      local | ghcr   (default: local)
#     tag       defaults to <flavor>
#
# Outputs to project root as <variant>-<flavor>-<version>-<arch>.iso

set -euo pipefail

# Rootless steps (tacklebox drops to the invoking user for podman
# unshare/run, preserving XDG_RUNTIME_DIR) must not share /run/user/<uid>:
# root-context podman ops in the same pipeline can leave root-owned crun
# state there, after which every rootless op dies with "OCI permission
# denied". Hand the dropped user a private, freshly-owned runtime dir.
if [[ $EUID -eq 0 && -n "${SUDO_USER:-}" && "$SUDO_USER" != "root" ]]; then
	# Unpredictable name, for the same reason as in lib/storage.sh.
	XDG_RUNTIME_DIR=$(mktemp -d "/tmp/tbox-xdg-${SUDO_USER}-XXXXXX")
	install -d -o "$SUDO_USER" -g "$(id -g "$SUDO_USER")" -m 700 "$XDG_RUNTIME_DIR"
	export XDG_RUNTIME_DIR
	# The script owns the pipeline, so the script owns the cleanup -- on exit,
	# once every rootless podman step is done, never mid-pipeline.
	trap 'rm -rf "$XDG_RUNTIME_DIR"' EXIT
elif [[ $EUID -eq 0 ]]; then
	unset XDG_RUNTIME_DIR
fi

# shellcheck source=lib/common.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"
# The volume label starts with the project id (tunaos.toml [project] id).
# shellcheck source=../build_scripts/lib/identity.env
. "$(dirname "${BASH_SOURCE[0]}")/../build_scripts/lib/identity.env"
# shellcheck source=lib/squashfs-compat.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib/squashfs-compat.sh"
# shellcheck source=lib/platform-digest.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib/platform-digest.sh"
# shellcheck source=lib/hardware-live.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib/hardware-live.sh"
# shellcheck source=lib/repo-shim.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib/repo-shim.sh"

# Source registry resolution for TUNA_REGISTRY mirror overrides.
# Falls back to hardcoded ref if _registry.sh is unavailable.
if [[ -f "$(dirname "${BASH_SOURCE[0]}")/_registry.sh" ]]; then
	. "$(dirname "${BASH_SOURCE[0]}")/_registry.sh"
fi

VARIANT="${1:?usage: $0 <variant> <flavor> [repo] [tag]}"
FLAVOR="${2:?usage: $0 <variant> <flavor> [repo] [tag]}"
REPO="${3:-local}"
TAG="${4:-$FLAVOR}"
DEV="${5:-0}"

if [[ "$EUID" -ne 0 ]]; then
	echo "ERROR: tacklebox needs root for sgdisk / mkfs / mount" >&2
	echo "Run: sudo $0 $*" >&2
	exit 1
fi

if [[ ! -d "scripts" ]]; then
	echo "ERROR: run from project root (scripts/ not found in $(pwd))" >&2
	exit 1
fi

# Store the project root for later use when copying ISOs
REPO_ROOT="$(pwd)"

# ── Resolve the source bootc image ref ──────────────────────────────────────
# tunaos_image_ref + tunaos_import_to_root_storage are defined in
# scripts/lib/common.sh.

# Build the live squash out of ROOT's container storage, not the invoking
# user's.
#
# The Justfile calls this under `sudo -E`, which preserves HOME — and podman
# picks its store from HOME. So every root-context podman call here, and every
# one tacklebox makes, silently operates on the INVOKING USER's rootless store:
#
#   sudo -E             podman info --format '{{.Store.GraphRoot}}'
#     /var/home/<user>/.local/share/containers/storage
#   sudo env HOME=/root podman info --format '{{.Store.GraphRoot}}'
#     /var/lib/containers/storage
#
# A rootless store holds image files owned by the user on disk (container uid 0
# maps to the user's uid), and mksquashfs runs as real root with no user
# namespace — so it records uid 1000 for every file in the live root. MEASURED
# on a marlin:kde dev ISO: /usr, /usr/bin/sshd and /usr/share/empty.sshd all
# came out `755 james:james` inside LiveOS/*.rootfs.sfs.
#
# Almost nothing minds — mode 755 still reads and executes — but sshd checks
# its privilege-separation directory and refuses outright:
#
#   sshd: /usr/share/empty.sshd must be owned by root and not group or
#         world-writable
#   sshd.service: Main process exited, code=exited, status=255/EXCEPTION
#   sshd.service: Scheduled restart job, restart counter is at 1... 2... 3
#
# which is exactly what "kex_exchange_identification: Connection reset by peer"
# looks like from the host, over TCP and vsock alike. That is the e2e harness's
# only way into the guest, so it takes the dev ISO's whole purpose with it.
#
# It also quietly disabled tunaos_import_to_root_storage: its `podman image
# exists` probe found the image in the user's store and returned early, so
# root's store never got a copy and nobody noticed.
#
# The user's store is still reachable where this script means to use it — those
# calls go through `sudo -u "$SUDO_USER"` explicitly.
if [[ $EUID -eq 0 ]]; then
	export HOME="${TUNAOS_ROOT_HOME:-/root}"
	unset XDG_DATA_HOME XDG_CONFIG_HOME
fi

IMAGE_REF=$(tunaos_image_ref "$VARIANT" "$FLAVOR" "$REPO" "$TAG")
# Keep the name embedded in the offline store independent of how this ISO was
# built.  A developer can build from localhost/, but the installed system and
# bootc's direct live-ISO path must resolve the published image reference.
# Tacklebox copies IMAGE_REF into the store under this canonical ref; it does
# not pull a second image or require a local podman tag.
PAYLOAD_REF=$(tunaos_image_ref "$VARIANT" "$FLAVOR" ghcr "$TAG")
case "$(uname -m)" in
x86_64 | amd64) SOURCE_PLATFORM="linux/amd64" ;;
aarch64 | arm64) SOURCE_PLATFORM="linux/arm64" ;;
*)
	echo "ERROR: unsupported ISO build architecture: $(uname -m)" >&2
	exit 1
	;;
esac
# A hardware-profile flavor needs media made for its machine; a profile
# without a live path fails here, before anything is pulled
# (lib/hardware-live.sh). Generic flavors take the route they always took.
HARDWARE="$(tunaos_flavor_hardware "$VARIANT" "$FLAVOR")"
LIVE_ROUTE="$(tunaos_live_iso_route "$HARDWARE" "$SOURCE_PLATFORM")"
if [[ "$LIVE_ROUTE" != generic ]]; then
	echo "==> ${VARIANT}:${FLAVOR}: hardware profile ${HARDWARE}, live ISO route ${LIVE_ROUTE} (experimental)"
fi
if [[ "$REPO" == "local" ]]; then
	tunaos_import_to_root_storage "$IMAGE_REF"
else
	podman pull --platform "$SOURCE_PLATFORM" "$IMAGE_REF"
	# Registry image: tacklebox's Pull() lands it in root's store, but the live
	# squash mounts it via `sudo -u $SUDO_USER podman unshare`, which reads the
	# *invoking user's* rootless store (see tacklebox internal/install/{bootc,
	# live}.go). Without this, the squash fails with "image not known". Pre-pull
	# into the user's rootless store so the live path can mount it. The root-side
	# pull tacklebox still does feeds the install/metadata steps that use root's
	# store, so both stores end up with the image. No-op when not under sudo.
	REAL_USER="${SUDO_USER:-}"
	if [[ -n "$REAL_USER" && "$REAL_USER" != "root" ]]; then
		echo "==> Pre-pulling ${IMAGE_REF} into ${REAL_USER}'s rootless store (for live squash)..."
		sudo -u "$REAL_USER" -H podman pull --platform "$SOURCE_PLATFORM" "$IMAGE_REF"
	fi
fi
BASE_DIGEST="$(platform_manifest_digest "$IMAGE_REF" "$SOURCE_PLATFORM")"

# `tacklebox build --x13s-live` refuses a tag: the X13s media is built from
# the exact platform manifest resolved above, and so are its inputs.
SOURCE_REF="$IMAGE_REF"
if [[ "$LIVE_ROUTE" == x13s ]]; then
	_source_repo="${IMAGE_REF%%@*}"
	[[ "${_source_repo##*/}" == *:* ]] && _source_repo="${_source_repo%:*}"
	SOURCE_REF="${_source_repo}@${BASE_DIGEST}"
	if [[ "$REPO" == "local" ]]; then
		if ! podman image exists "$SOURCE_REF"; then
			echo "ERROR: ${SOURCE_REF} is not in root's image store; build the X13s live ISO from a registry image (repo ghcr)" >&2
			exit 1
		fi
	else
		podman pull --platform "$SOURCE_PLATFORM" "$SOURCE_REF"
		if [[ -n "${REAL_USER:-}" && "$REAL_USER" != "root" ]]; then
			sudo -u "$REAL_USER" -H podman pull --platform "$SOURCE_PLATFORM" "$SOURCE_REF"
		fi
	fi
fi

# ponytail: tacklebox runner delegated to common.sh tunaos_run_tacklebox

# ── Generate the recipe ─────────────────────────────────────────────────────
# Contract: docs/TACKLEBOX-CONTRACT.md
# Tacklebox schema: github.com/tuna-os/tacklebox/blob/main/internal/recipe/
# Single-environment, live-only — minimum useful recipe for a smoke ISO.

OUT_DIR="$(pwd)/.build/iso-tacklebox/${VARIANT}-${FLAVOR}"

# An aborted build leaves the offline store's bind mount behind, and tacklebox
# clears that directory as its last step: the NEXT build then runs to
# completion — squash, initramfs, xorriso, all of it — and dies at cleanup with
#
#   Error: clear .../tbox-offline-store: rm -rf ...: cannot remove
#   '.../tbox-offline-store/overlay': Device or resource busy
#
# which costs a full rebuild to learn. Unmount it here instead, where it costs
# nothing. Lazy, and non-fatal: a stale mount is the only thing this can hit,
# and a busy one that survives will surface at the same place it does today.
_stale_store="${OUT_DIR}/tbox-offline-store/overlay"
if mountpoint -q "$_stale_store" 2>/dev/null; then
	echo "==> Releasing stale offline-store mount from a previous run: ${_stale_store}"
	umount -l "$_stale_store" || true
fi

mkdir -p "$OUT_DIR"
RECIPE_FILE="${OUT_DIR}/recipe.json"

# Give tacklebox a private customization directory so dev-only markers never
# alter the production source tree. The customize script detects this marker
# and enables SSH only in the ephemeral live squashfs.
CUSTOMIZE_DIR="${OUT_DIR}/live-customize"
rm -rf "$CUSTOMIZE_DIR"
mkdir -p "$CUSTOMIZE_DIR"
cp -a "${REPO_ROOT}/live-iso/common/src/." "$CUSTOMIZE_DIR/"
cp "${REPO_ROOT}/image-versions.yaml" "$CUSTOMIZE_DIR/"
cp "${REPO_ROOT}/build_scripts/lib/tunaos-repo.sh" "$CUSTOMIZE_DIR/"
# The image's repo files still name repo.tunaos.org; customize-live.sh reaches
# GHCR through the shim at this address (run 52018171740).
# Keep the XDG cleanup above: this trap replaces it.
trap 'tunaos_unregister_repo_shim_user; [[ -n "${SUDO_USER:-}" && "${SUDO_USER}" != root && -n "${XDG_RUNTIME_DIR:-}" ]] && rm -rf "$XDG_RUNTIME_DIR"' EXIT
tunaos_start_repo_shim "$REPO_ROOT"
mv "${CUSTOMIZE_DIR}/customize-live.sh" "${CUSTOMIZE_DIR}/customize-live-real.sh"
chmod 0755 "${CUSTOMIZE_DIR}/customize-live-real.sh"
# An explicit 1 or 0 wins; unset or empty takes this cell's default (#4906).
TUNAOS_INSTALLER_ALLOW_BTRFS="$(python3 "${REPO_ROOT}/scripts/lib/btrfs_default.py" "$VARIANT" "$FLAVOR")"
{
	echo '#!/usr/bin/env bash'
	echo 'export TUNA_SESSION_ROOT=/'
	if [[ -n "${TUNA_REPO_SHIM_ADDR:-}" ]]; then
		printf 'export TUNA_REPO_SHIM_ADDR=%q\n' "$TUNA_REPO_SHIM_ADDR"
	fi
	printf 'export TUNA_LIVE_BASE_IMAGE=%q\n' "$IMAGE_REF"
	printf 'export TUNA_LIVE_BASE_DIGEST=%q\n' "$BASE_DIGEST"
	printf 'export TUNA_LIVE_PLATFORM=%q\n' "$SOURCE_PLATFORM"
	if [[ "$LIVE_ROUTE" == x13s ]]; then
		# X13s media carries no offline payload (tacklebox --x13s-live
		# refuses one), so the installer recipe keeps only the published imgref.
		echo 'export TUNA_LIVE_DEFER_LOCAL_IMGREF=1'
	else
		printf 'export TUNA_LIVE_PAYLOAD_REF=%q\n' "$PAYLOAD_REF"
	fi
	# The installer recipe is probed inside this container (#4906).
	if [[ "${TUNAOS_INSTALLER_ALLOW_BTRFS:-0}" == "1" ]]; then
		echo 'export TUNAOS_INSTALLER_ALLOW_BTRFS=1'
	fi
	echo 'exec bash "$(dirname "${BASH_SOURCE[0]}")/customize-live-real.sh" "$@"'
} >"${CUSTOMIZE_DIR}/customize-live.sh"
chmod 0755 "${CUSTOMIZE_DIR}/customize-live.sh"
if [[ "$DEV" == "1" ]]; then
	touch "${CUSTOMIZE_DIR}/.enable-sshd"
fi

# BEGIN installer-test-bundle
# Off by default. Set only by the test lane (installer-rune-xfce.yml,
# tunaOS#6612): an XFCE ISO with an unpublished installer Flatpak in place of
# the pinned one. Never set it for media that ships.
if [[ -n "${TUNAOS_INSTALLER_TEST_BUNDLE:-}" ]]; then
	if [[ "$FLAVOR" != xfce* || ! -s "$TUNAOS_INSTALLER_TEST_BUNDLE" ]]; then
		echo "ERROR: TUNAOS_INSTALLER_TEST_BUNDLE needs an xfce flavor and a non-empty file (${FLAVOR}: ${TUNAOS_INSTALLER_TEST_BUNDLE})" >&2
		exit 1
	fi
	cp "$TUNAOS_INSTALLER_TEST_BUNDLE" "${CUSTOMIZE_DIR}/installer-test.flatpak"
	touch "${CUSTOMIZE_DIR}/.installer-test-bundle"
fi
# END installer-test-bundle

# `desktop` maps an env to its session manager so livesys-* sets autologin
# correctly. Approximation from build_scripts/desktop/{gnome,kde,niri,cosmic,xfce}.sh.
DESKTOP="gnome"
case "$FLAVOR" in
kde*) DESKTOP="kde" ;;
niri*) DESKTOP="niri" ;;
cosmic*) DESKTOP="cosmic" ;;
xfce*) DESKTOP="xfce" ;;
gnome* | *) DESKTOP="gnome" ;;
esac

# Capped at the ISO 9660 32-character volume ID; see tunaos_iso_media_name.
MEDIA_NAME="$(tunaos_iso_media_name "${TUNAOS_PROJECT_ID}-${VARIANT}-${FLAVOR}")"

# The boot menu names the variant, as the installed boot entry does
# (tunaos_live_menu_title, scripts/lib/common.sh).
LIVE_TITLE="$(tunaos_live_menu_title "$IMAGE_REF")"

# kargs: console=ttyS0 for the CI serial gate. Tacklebox puts the image's own
# /usr/lib/bootc/kargs.d arguments ahead of these (tuna-os/tacklebox#428).
cat >"$RECIPE_FILE" <<EOF
{
  "media_name": "${MEDIA_NAME}",
  "size": "10G",
  "shared_store": {
    "format": "ext4"
  },
  "kargs": ["console=ttyS0"],
  "bootable_environments": [
    {
      "id": "${VARIANT}-${FLAVOR}",
      "title": $(jq -n --arg t "$LIVE_TITLE" '$t'),
      "image": "${IMAGE_REF}",
      "desktop": "${DESKTOP}",
      "live_customize": ["${CUSTOMIZE_DIR}/customize-live.sh"],
      "modes": ["live"]
    }
  ],
  "offline_payloads": [
    {
      "source": "${IMAGE_REF}",
      "ref": "${PAYLOAD_REF}"
    }
  ]
}
EOF

# The X13s route: one live-only environment from the pinned image and no
# offline payload, which is the only scope `tacklebox build --x13s-live`
# accepts. Its inputs (Fedora shim, GRUB and the dtbloader of the image's
# kernel build) are staged and checked by scripts/x13s-live-inputs.sh.
TACKLEBOX_ARGS=()
if [[ "$LIVE_ROUTE" == x13s ]]; then
	jq --arg image "$SOURCE_REF" \
		'.bootable_environments[0].image = $image | del(.offline_payloads)' \
		"$RECIPE_FILE" >"${RECIPE_FILE}.x13s"
	mv "${RECIPE_FILE}.x13s" "$RECIPE_FILE"
	X13S_INPUTS="${OUT_DIR}/x13s-live"
	rm -rf "$X13S_INPUTS"
	bash "${REPO_ROOT}/scripts/x13s-live-inputs.sh" "$SOURCE_REF" "$X13S_INPUTS"
	TACKLEBOX_ARGS=(--x13s-live "${X13S_INPUTS}/manifest.json")
fi

# ── Invoke tacklebox ────────────────────────────────────────────────────────

ISO_OUT="${OUT_DIR}/tunaos-${VARIANT}-${FLAVOR}.iso"

# A kernel without CONFIG_SQUASHFS_ZSTD cannot mount tacklebox's zstd live
# squashfs, so its ISO never boots (marlin arm64, tunaOS#2705). Such an image
# gets xz squashfs through a mksquashfs wrapper for this build only, and the
# finished ISO is checked below.
SQUASHFS_XZ=0
if tunaos_pkgbase_lacks_squashfs_zstd "$(tunaos_image_kernel_pkgbases "$IMAGE_REF")"; then
	SQUASHFS_XZ=1
	echo "==> ${IMAGE_REF}: kernel cannot mount zstd squashfs; building the live images with xz"
	# Keep the XDG and repo-shim cleanups above: this trap replaces them.
	trap 'tunaos_remove_mksquashfs_xz_shim; tunaos_unregister_repo_shim_user; [[ -n "${SUDO_USER:-}" && "${SUDO_USER}" != root && -n "${XDG_RUNTIME_DIR:-}" ]] && rm -rf "$XDG_RUNTIME_DIR"' EXIT
	tunaos_install_mksquashfs_xz_shim
fi
echo "==> Building ISO with tacklebox..."
echo "    image:  ${SOURCE_REF}"
if [[ "$LIVE_ROUTE" == generic ]]; then
	echo "    payload: ${PAYLOAD_REF} (embedded offline ref)"
fi
echo "    recipe: ${RECIPE_FILE}"
echo "    output: ${ISO_OUT}"

tunaos_run_tacklebox_reported "$RECIPE_FILE" "$OUT_DIR" "$ISO_OUT" "${TACKLEBOX_ARGS[@]}"

if [[ "$SQUASHFS_XZ" == 1 ]]; then
	tunaos_remove_mksquashfs_xz_shim
	echo "==> Checking the live squashfs compressors in ${ISO_OUT}"
	tunaos_assert_iso_squashfs_mountable "$ISO_OUT"
fi

# Hand ownership back to the invoking user so the ISO is usable without sudo.
if [[ -n "${SUDO_USER:-}" ]]; then
	chown "${SUDO_UID:-$(id -u "$SUDO_USER")}:${SUDO_GID:-$(id -g "$SUDO_USER")}" "$ISO_OUT" || true
fi

# The platform digest of the image this ISO carries, beside it, so a
# workflow that tests the ISO can record which image it tested
# (tested-digest, tunaOS#3381).
printf '%s\n' "$BASE_DIGEST" >"${OUT_DIR}/source-digest.txt"

# ── Copy ISO to project root (where the ISO jobs look for it) ──────────────
# Copy to project root with version info in filename (matching bootc-image-builder pattern)
cd - >/dev/null
REPO_ROOT="${REPO_ROOT:-.}"
# --log-driver=k8s-file: same conmon-without-journald gap as
# build-image-inner.sh's chunkah run (tacklebox#235) — the RunsOn runners
# cannot run any container on the default journald log driver.
VERSION_ID=$(podman run --rm --log-driver=k8s-file --security-opt label=disable \
	"$IMAGE_REF" \
	sh -c '. /usr/lib/os-release && echo "${VERSION_ID}"')
ARCH=$(podman run --rm --log-driver=k8s-file --security-opt label=disable \
	"$IMAGE_REF" uname -m)

FINAL_ISO="${REPO_ROOT}/${VARIANT}-${FLAVOR}-${VERSION_ID}-${ARCH}.iso"
cp "$ISO_OUT" "$FINAL_ISO"

if [[ -n "${SUDO_USER:-}" ]]; then
	chown "${SUDO_UID:-$(id -u "$SUDO_USER")}:${SUDO_GID:-$(id -g "$SUDO_USER")}" "$FINAL_ISO" || true
fi

# tacklebox writes what it checked, the hashes and the limitations of the
# X13s media beside the ISO. Keep it beside the final ISO and in the log.
if [[ "$LIVE_ROUTE" == x13s ]]; then
	cp "${ISO_OUT}.x13s-receipt.json" "${FINAL_ISO}.x13s-receipt.json"
	echo "==> X13s receipt (experimental, not hardware-qualified): ${FINAL_ISO}.x13s-receipt.json"
	jq 'del(.caller_claims.preparation_receipt)' "${FINAL_ISO}.x13s-receipt.json"
fi

echo ""
echo "==> Done! ISO: ${FINAL_ISO} ($(du -h "$FINAL_ISO" | cut -f1))"
