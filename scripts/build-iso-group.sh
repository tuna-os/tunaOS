#!/usr/bin/env bash
# scripts/build-iso-group.sh — build ONE combined live ISO containing several
# desktop environments via tacklebox dedup (issue #455).
#
# tacklebox `shared_store.dedup` packs every bootable environment into a single
# shared squashfs. All desktops on a variant share the same Enterprise-Linux
# base, so dedup is ~80%+ — an extra desktop costs ~300 MB instead of a whole
# new ISO. The systemd-boot menu lists each environment by title; the user
# picks a desktop at boot.
#
# Groups are defined under `iso_groups:` in .github/build-config.yml. This
# script intersects a group's flavor list with the variant's actual
# `build_image: true` flavors, so variants that lack a desktop simply get a
# smaller ISO.
#
# Usage:
#   sudo ./scripts/build-iso-group.sh <variant> <group> [<repo>]
#     variant   yellowfin | albacore | skipjack | bonito
#     group     ""|default (flagship), community, nvidia, … (a suffix in iso_groups)
#     repo      local | ghcr   (default: ghcr)
#
# Outputs to project root as <variant>[-<group>]-<version>-<arch>.iso
#   e.g. yellowfin.iso → yellowfin-10.0-x86_64.iso
#        yellowfin-community-10.0-x86_64.iso

set -euo pipefail
# shellcheck source=lib/common.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"
# shellcheck source=lib/build-config.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib/build-config.sh"
# The media label names the project: tunaos.toml [project] name, through the
# generated identity adapter.
# shellcheck source=../build_scripts/lib/identity.env
. "$(dirname "${BASH_SOURCE[0]}")/../build_scripts/lib/identity.env"
# shellcheck source=lib/repo-shim.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib/repo-shim.sh"

VARIANT="${1:?usage: $0 <variant> <group> [repo]}"
# "default"/"flagship"/"" all select the empty-suffix flagship group.
GROUP_RAW="${2-default}"
REPO="${3:-ghcr}"

CONFIG="$(tunaos_build_config)"

if [[ "$EUID" -ne 0 && "${TUNAOS_ALLOW_UNPRIVILEGED:-0}" != "1" ]]; then
	echo "ERROR: tacklebox needs root for sgdisk / mkfs / mount" >&2
	echo "Run: sudo $0 $*" >&2
	exit 1
fi

if [[ ! -d "live-iso" ]]; then
	echo "ERROR: run from project root (live-iso/ not found in $(pwd))" >&2
	exit 1
fi

for tool in yq jq podman; do
	command -v "$tool" >/dev/null 2>&1 || {
		echo "ERROR: required tool '$tool' not found in PATH" >&2
		exit 1
	}
done

REPO_ROOT="$(pwd)"

# Normalise the group selector to its config suffix ("" for the flagship).
case "$GROUP_RAW" in
default | flagship | "") GROUP_SUFFIX="" ;;
*) GROUP_SUFFIX="$GROUP_RAW" ;;
esac

# ── Resolve the flavor list for this (variant, group) ───────────────────────
# group_flavors: what the group asks for, in priority order (first = default
#                boot entry).
# variant_flavors: what the variant can actually build.
# selected = group_flavors ∩ variant_flavors, preserving group order.
CONFIG_JSON="$(yq -o=json '.' "$CONFIG")"

if ! echo "$CONFIG_JSON" | jq -e --arg s "$GROUP_SUFFIX" \
	'.iso_groups[] | select((.suffix // "") == $s)' >/dev/null; then
	echo "ERROR: no iso_group with suffix '${GROUP_SUFFIX}' in $CONFIG" >&2
	echo "Available groups:" >&2
	echo "$CONFIG_JSON" | jq -r '.iso_groups[] | "  - \(.suffix // "" | if . == "" then "(flagship)" else . end)"' >&2
	exit 1
fi

mapfile -t GROUP_FLAVORS < <(echo "$CONFIG_JSON" | jq -r --arg s "$GROUP_SUFFIX" \
	'.iso_groups[] | select((.suffix // "") == $s) | .flavors[]')

mapfile -t OFFLINE_FLAVORS < <(echo "$CONFIG_JSON" | jq -r --arg s "$GROUP_SUFFIX" \
	'.iso_groups[] | select((.suffix // "") == $s) | .offline_flavors[]' 2>/dev/null || true)

if ((${#OFFLINE_FLAVORS[@]} == 0)); then
	OFFLINE_FLAVORS=("${GROUP_FLAVORS[@]}")
fi

mapfile -t VARIANT_FLAVORS < <(echo "$CONFIG_JSON" | jq -r --arg v "$VARIANT" \
	'.variants[] | select(.id == $v) | .flavors[] | select(.build_image == true) | .id')

if ((${#VARIANT_FLAVORS[@]} == 0)); then
	echo "ERROR: unknown variant '${VARIANT}' (no flavors in $CONFIG)" >&2
	exit 1
fi

# Intersect, preserving group/offline order.
SELECTED=()
for f in "${GROUP_FLAVORS[@]}"; do
	for v in "${VARIANT_FLAVORS[@]}"; do
		if [[ "$f" == "$v" ]]; then
			SELECTED+=("$f")
			break
		fi
	done
done

SELECTED_OFFLINE=()
for f in "${OFFLINE_FLAVORS[@]}"; do
	for v in "${VARIANT_FLAVORS[@]}"; do
		if [[ "$f" == "$v" ]]; then
			SELECTED_OFFLINE+=("$f")
			break
		fi
	done
done

if ((${#SELECTED[@]} == 0)); then
	echo "==> No flavors from group '${GROUP_SUFFIX:-flagship}' are built for ${VARIANT}; nothing to do." >&2
	exit 0
fi

# ── Names ───────────────────────────────────────────────────────────────────
if [[ -n "$GROUP_SUFFIX" ]]; then
	ISO_BASENAME="${VARIANT}-${GROUP_SUFFIX}"
	MEDIA_NAME="${TUNAOS_PROJECT_NAME} ${VARIANT^} ${GROUP_SUFFIX^}"
	MEDIA_NAME="$(tunaos_iso_media_name "$MEDIA_NAME")"
else
	ISO_BASENAME="${VARIANT}"
	MEDIA_NAME="${TUNAOS_PROJECT_NAME} ${VARIANT^}"
	MEDIA_NAME="$(tunaos_iso_media_name "$MEDIA_NAME")"
fi

echo "==> Building grouped ISO '${ISO_BASENAME}' for ${VARIANT}"
echo "    environments: ${SELECTED[*]}"
echo "    offline payloads: ${SELECTED_OFFLINE[*]}"

# ── Build the recipe ────────────────────────────────────────────────────────
# Build scratch: GitHub runners keep ~14 GB on / but ~60 GB on /mnt —
# community groups (5+ flavors of images + embedded store + squash +
# ISO) exhaust the root disk (run 29630690744: ENOSPC mid image-copy).
OUT_BASE="${TUNAOS_ISO_OUT_BASE:-.build/iso-group}"
if [[ -z "${TUNAOS_ISO_OUT_BASE:-}" && -d /mnt && -w /mnt ]]; then
	mkdir -p /mnt/tunaos-iso-build 2>/dev/null && OUT_BASE="/mnt/tunaos-iso-build"
fi
OUT_DIR="${OUT_BASE}/${ISO_BASENAME}"
mkdir -p "$OUT_DIR"
# Tacklebox resolves relative live_customize paths from the recipe directory
# (tacklebox docs/RECIPE-GEN.md), but the staged wrapper path is spelled from
# the invocation directory: a relative OUT_BASE would duplicate the prefix
# and fail tacklebox's file-existence check. Anchor it absolutely (logical
# path, so test tmpdir spellings survive).
OUT_DIR="$(cd "$OUT_DIR" && pwd)"
RECIPE_FILE="${OUT_DIR}/recipe.json"

# Assemble the bootable_environments array with jq so quoting/escaping is safe.
ENVS_JSON="[]"
FIRST_REF=""
# The image's repo files still name repo.tunaos.org; customize-live.sh reaches
# GHCR through the shim at this address (run 52018171740).
# The inert unit-test mode builds nothing, so it starts no daemon.
trap 'tunaos_unregister_repo_shim_user' EXIT
if [[ "${TUNAOS_ALLOW_UNPRIVILEGED:-0}" != "1" ]]; then
	tunaos_start_repo_shim "$REPO_ROOT"
fi
for flavor in "${SELECTED[@]}"; do
	ref="$(tunaos_image_ref "$VARIANT" "$flavor" "$REPO" "$flavor")"
	[[ -z "$FIRST_REF" ]] && FIRST_REF="$ref"
	if [[ "$REPO" == "local" ]]; then
		tunaos_import_to_root_storage "$ref"
	fi

	# Each environment must pair the published tracking ref in its image
	# recipe with the exact source ref tacklebox embeds for this ISO.
	customize_dir="${OUT_DIR}/live-customize/${flavor}"
	mkdir -p "$customize_dir"
	cp -a "${REPO_ROOT}/live-iso/common/src/." "$customize_dir/"
	cp "${REPO_ROOT}/image-versions.yaml" "$customize_dir/"
	cp "${REPO_ROOT}/build_scripts/lib/tunaos-repo.sh" "$customize_dir/"
	mv "${customize_dir}/customize-live.sh" "${customize_dir}/customize-live-real.sh"
	chmod 0755 "${customize_dir}/customize-live-real.sh"
	{
		echo '#!/usr/bin/env bash'
		echo 'export TUNA_SESSION_ROOT=/'
		if [[ -n "${TUNA_REPO_SHIM_ADDR:-}" ]]; then
			printf 'export TUNA_REPO_SHIM_ADDR=%q\n' "$TUNA_REPO_SHIM_ADDR"
		fi
		printf 'export TUNA_LIVE_PAYLOAD_REF=%q\n' "$ref"
		echo 'exec bash "$(dirname "${BASH_SOURCE[0]}")/customize-live-real.sh" "$@"'
	} >"${customize_dir}/customize-live.sh"
	chmod 0755 "${customize_dir}/customize-live.sh"

	# "Yellowfin GNOME (live)": the variant names the menu entry, the
	# flavor tells the entries of one medium apart.
	title="$(tunaos_live_menu_title "$ref" "$flavor")"
	ENVS_JSON="$(jq -c \
		--arg id "${VARIANT}-${flavor}" \
		--arg image "$ref" \
		--arg title "$title" \
		--arg desktop "$(tunaos_flavor_desktop "$flavor")" \
		--arg customize "${customize_dir}/customize-live.sh" \
		'. + [{id: $id, image: $image, title: $title, desktop: $desktop, live_customize: [$customize], modes: ["live"]}]' \
		<<<"$ENVS_JSON")"
done

OFFLINE_PAYLOADS_JSON="[]"
for flavor in "${SELECTED_OFFLINE[@]}"; do
	ref="$(tunaos_image_ref "$VARIANT" "$flavor" "$REPO" "$flavor")"
	if [[ "$REPO" == "local" ]]; then
		tunaos_import_to_root_storage "$ref"
	fi
	OFFLINE_PAYLOADS_JSON="$(jq -c --arg image "$ref" '. + [$image]' <<<"$OFFLINE_PAYLOADS_JSON")"
done

# No recipe kargs: tacklebox gives each live entry its own image's
# /usr/lib/bootc/kargs.d arguments (tuna-os/tacklebox#428).
jq -n \
	--arg media_name "$MEDIA_NAME" \
	--argjson envs "$ENVS_JSON" \
	--argjson offline "$OFFLINE_PAYLOADS_JSON" \
	'{
		media_name: $media_name,
		size: "35G",
		shared_store: {
			dedup: true,
			compression: "release",
			prune_source_images: true
		},
		bootable_environments: $envs,
		offline_payloads: $offline
	}' >"$RECIPE_FILE"

echo "==> Recipe:"
cat "$RECIPE_FILE"

# ── Build ───────────────────────────────────────────────────────────────────
ISO_OUT="${OUT_DIR}/${ISO_BASENAME}.iso"
echo "==> Building combined ISO with tacklebox..."
tunaos_run_tacklebox "$RECIPE_FILE" "$OUT_DIR" "$ISO_OUT"

# Hand ownership back to the invoking user.
chown_back() {
	[[ -n "${SUDO_USER:-}" ]] || return 0
	chown "${SUDO_UID:-$(id -u "$SUDO_USER")}:${SUDO_GID:-$(id -g "$SUDO_USER")}" "$1" 2>/dev/null || true
}
chown_back "$ISO_OUT"

# ── Copy to project root with version/arch in the name ──────────────────────
# Use the first (default) environment's image to read VERSION_ID + arch — all
# environments share the same EL base, so any of them gives the same answer.
# --log-driver=k8s-file: the same conmon-without-journald gap
# build-iso-tacklebox.sh documents at its identical pair of calls
# (tacklebox#235). The Kubic conmon these jobs install cannot log to the
# journal, so any container started on the default driver dies with
# "conmon failed: exit status 1" and exit 126.
#
# These two lines run AFTER the ISO is finished, purely to read VERSION_ID
# and arch for the filename — so without the flag the whole pipeline builds
# a correct ISO and then throws it away on a metadata lookup. That is
# exactly what happened to the first grouped ISO ever built successfully:
# job 97650065786 logged ">>> Tacklebox ISO complete" and TOTAL 13m39.511s,
# then failed here.
VERSION_ID=$(podman run --rm --log-driver=k8s-file --security-opt label=disable "$FIRST_REF" \
	sh -c '. /usr/lib/os-release && echo "${VERSION_ID}"')
ARCH=$(podman run --rm --log-driver=k8s-file --security-opt label=disable "$FIRST_REF" uname -m)

FINAL_ISO="${TUNAOS_FINAL_ISO:-${REPO_ROOT}/${ISO_BASENAME}-${VERSION_ID}-${ARCH}.iso}"
mv "$ISO_OUT" "$FINAL_ISO"
chown_back "$FINAL_ISO"

echo ""
echo "==> Done! ISO: ${FINAL_ISO} ($(du -h "$FINAL_ISO" | cut -f1))"
echo "    boot menu: ${SELECTED[*]}"
