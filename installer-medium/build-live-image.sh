#!/usr/bin/env bash
# Build the medium's live layer image (tunaOS#4907).
#
# Usage: installer-medium/build-live-image.sh CELL [--dry-run]
#
# CI builds Containerfile.live FROM the cell's published ref (never a moving
# tag: resolve-cell-image.sh prints the ref CI pinned) and tags it for the
# to-disk step. With --dry-run, print the podman command and exit 0.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CELL="${1:?usage: build-live-image.sh CELL [--dry-run]}"
DRY_RUN="${2:-}"
TAG="medium-live-${CELL%%:*}-${CELL##*:}"

# Frontend, fisherman repo and commit come from tunaos.toml, never from a tag.
# The resolver maps the flavor's desktop to a frontend directory (kde-nvidia
# is kde, tuna is tuna); it refuses a cell that is unverified or headless.
mapfile -t cfg < <(
	python3 - "${HERE}/.." "${CELL}" <<'PY'
import importlib.util
import sys
from pathlib import Path

root = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("c", root / "scripts/lib/tunaos_config.py")
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)
medium = c.installer_medium_policy()
primary = c.load(root / "tunaos.toml")
row = medium.cell(primary, sys.argv[2])
policy = primary["installer_medium"]
print(row["frontend"])
print(policy["fisherman_repo"])
print(policy["fisherman_ref"])
print(row["live_payload"] or "")
# A composefs cell whose image a BuildStream sibling repo publishes.
repo = row["image"].rsplit("@", 1)[0].rsplit(":", 1)[0]
sibling = any(s.get("image") == repo for s in primary.get("sibling_images", []))
print("squash" if sibling and row["backend"] == "composefs" else "layers")
print(row["bootloader"])
# The base row of the variant names the package with the distro's signed shim.
base = medium.load_signed_boot().get("secure_boot_bases", {}).get(sys.argv[2].partition(":")[0])
print(medium.load_secure_boot_bases().get(base, {}).get("shim_package", ""))
print(row["backend"])
PY
)
[[ ${#cfg[@]} -eq 8 ]] || {
	echo "live: cannot resolve cell ${CELL}" >&2
	exit 1
}
DESKTOP="${cfg[0]}" FISHERMAN_REPO="${cfg[1]}" FISHERMAN_REF="${cfg[2]}" LIVE_PAYLOAD="${cfg[3]}"
# A Secure Boot medium of a systemd-boot cell needs the distro's signed shim,
# which bootc does not install and the image does not ship (tunaOS#4955). The
# live layer downloads it. Empty for every other build: the layer is then the
# product layer. Stop here, before the build, when the base has no shim source.
DISTRO_SHIM_PACKAGE=""
if [[ "${MEDIUM_SECURE_BOOT:-}" = "distro-chain" && "${cfg[5]}" = "systemd-boot" ]]; then
	DISTRO_SHIM_PACKAGE="${cfg[6]}"
	[[ -n "${DISTRO_SHIM_PACKAGE}" && "${LIVE_PAYLOAD}" != "image" ]] || {
		echo "live: ${CELL}: a distro-chain medium with systemd-boot is not supported yet for this base: no shim_package in secure-boot/bases.toml" >&2
		exit 1
	}
fi
# live_payload = "image": the image carries the live payload already (its own
# project built it in, e.g. Icefish with Nix), so the live image is the cell
# image itself. A Containerfile.live layer would change the composefs digest
# that the image's sealed UKI names (tunaOS#5291).
if [[ "${LIVE_PAYLOAD}" = "image" ]]; then
	SOURCE_IMAGE="$("${HERE}/resolve-cell-image.sh" "${CELL}")"
	[[ -n "${SOURCE_IMAGE}" ]] || {
		echo "live: no image for cell ${CELL}" >&2
		exit 1
	}
	echo "live: ${CELL} carries its own live payload: ${SOURCE_IMAGE} -> ${TAG}, no Containerfile.live layer"
	if [[ "${DRY_RUN}" = "--dry-run" ]]; then
		echo "podman pull ${SOURCE_IMAGE}; podman tag ${SOURCE_IMAGE} ${TAG} (dry run)"
		exit 0
	fi
	podman pull "${SOURCE_IMAGE}"
	# An image that is older than its installer makes a medium that shows none.
	if [[ "${CELL}" = snapper:* ]] && ! podman run --rm --network=none --entrypoint /bin/sh "${SOURCE_IMAGE}" \
		-c 'test -f /usr/lib/systemd/user/snapper-live-installer.service'; then
		echo "live: ${SOURCE_IMAGE} carries no installer: publish a newer image with build-snapper.yml first" >&2
		exit 1
	fi
	podman tag "${SOURCE_IMAGE}" "${TAG}"
	exit 0
fi
# The BuildStream oci-builder writes layers with no tar end-of-archive marker
# (two zero blocks). The composefs importer of `bootc install
# --composefs-backend` then stops with "Unexpected EOF in splitstream"
# (tunaOS#5284: all five oci-builder layers of ghcr.io/tuna-os/tromso:latest,
# run 46703632252; bootc-dev/bootc#1703, composefs/composefs-rs#210). With
# --squash-all, podman writes the live image as one layer that has the marker.
SQUASH=()
if [[ "${cfg[4]}" = "squash" ]]; then
	SQUASH=(--squash-all)
fi
# An owner-approved gnome-setup compat set for this cell, or empty
# (frontends/gnome-setup/README.md, "Compat exceptions").
GNOME_SETUP_COMPAT="$("${HERE}/frontends/gnome-setup/compat/for-cell" "${CELL}")"

# Resolve once, as a statement: a failure inside "$(...)" in an argument does
# not stop the script, and the build then ran with an empty SOURCE_IMAGE
# ("no FROM statement found", bihar, 2026-11-25).
SOURCE_IMAGE="$("${HERE}/resolve-cell-image.sh" "${CELL}")"
[[ -n "${SOURCE_IMAGE}" ]] || {
	echo "live: no image for cell ${CELL}" >&2
	exit 1
}
# Visual qualification (#4103): MEDIUM_SOURCE_IMAGE pins the live layer to one
# digest of the yellowfin:gnome repository. Only this layer changes: the
# installed system still tracks the published ref (build-to-disk.sh).
if [[ -n "${MEDIUM_SOURCE_IMAGE:-}" ]]; then
	[[ "${CELL}" = "yellowfin:gnome" && "${MEDIUM_SOURCE_IMAGE}" =~ @sha256:[0-9a-f]{64}$ &&
		"${MEDIUM_SOURCE_IMAGE%@*}" = "${SOURCE_IMAGE%:*}" ]] || {
		echo "live: ${CELL}: MEDIUM_SOURCE_IMAGE must be a digest of ${SOURCE_IMAGE%:*} for yellowfin:gnome, not '${MEDIUM_SOURCE_IMAGE}'" >&2
		exit 1
	}
	SOURCE_IMAGE="${MEDIUM_SOURCE_IMAGE}"
fi
echo "podman build Containerfile.live (FROM ${SOURCE_IMAGE}) -> ${TAG}"
echo "live: frontend ${DESKTOP}, fishermand ${FISHERMAN_REPO} @ ${FISHERMAN_REF}${GNOME_SETUP_COMPAT:+, gnome-setup compat ${GNOME_SETUP_COMPAT}}"
if [[ ${#SQUASH[@]} -gt 0 ]]; then
	echo "live: ${SQUASH[*]}: BuildStream layers on a composefs cell (tunaOS#5284)"
fi
if [[ "${DRY_RUN}" = "--dry-run" ]]; then
	"${HERE}/daemon/build-fishermand.sh" "${FISHERMAN_REPO}" "${FISHERMAN_REF}" /stage --dry-run
	"${HERE}/frontends/build-frontend.sh" "${DESKTOP}" /work --dry-run
	"${HERE}/frontends/install-frontend.sh" "${DESKTOP}" /stage --dry-run
	echo "(dry run: no image built)"
	exit 0
fi
# --pull=missing, not never: the payload stage starts from a builder image
# that is pinned by digest, and a clean runner does not have it (a run on a
# clean host stopped here with "image not known"). The cell image is used as
# it is in local storage when it is there, so a caller that pulled an exact
# digest keeps it.
podman build --pull=missing "${SQUASH[@]}" -f "${HERE}/Containerfile.live" \
	--build-arg "SOURCE_IMAGE=${SOURCE_IMAGE}" \
	--build-arg "DESKTOP=${DESKTOP}" \
	--build-arg "FISHERMAN_REPO=${FISHERMAN_REPO}" \
	--build-arg "FISHERMAN_REF=${FISHERMAN_REF}" \
	--build-arg "GNOME_SETUP_COMPAT=${GNOME_SETUP_COMPAT}" \
	--build-arg "DISTRO_SHIM_PACKAGE=${DISTRO_SHIM_PACKAGE}" \
	--build-arg "MEDIUM_BTRFS_SEED=${MEDIUM_BTRFS_SEED:-0}" \
	--build-arg "MEDIUM_BACKEND=${cfg[7]}" \
	--build-context "bootc=${HERE}/../build_scripts/bootc" \
	--build-context "tunaos-tpm2=${HERE}/../build_scripts/dracut/73tunaos-tpm2" \
	-t "${TAG}" "${HERE}"
