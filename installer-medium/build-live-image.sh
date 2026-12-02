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
PY
)
[[ ${#cfg[@]} -eq 4 ]] || {
	echo "live: cannot resolve cell ${CELL}" >&2
	exit 1
}
DESKTOP="${cfg[0]}" FISHERMAN_REPO="${cfg[1]}" FISHERMAN_REF="${cfg[2]}" LIVE_PAYLOAD="${cfg[3]}"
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
	podman tag "${SOURCE_IMAGE}" "${TAG}"
	exit 0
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
echo "podman build Containerfile.live (FROM ${SOURCE_IMAGE}) -> ${TAG}"
echo "live: frontend ${DESKTOP}, fishermand ${FISHERMAN_REPO} @ ${FISHERMAN_REF}${GNOME_SETUP_COMPAT:+, gnome-setup compat ${GNOME_SETUP_COMPAT}}"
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
podman build --pull=missing -f "${HERE}/Containerfile.live" \
	--build-arg "SOURCE_IMAGE=${SOURCE_IMAGE}" \
	--build-arg "DESKTOP=${DESKTOP}" \
	--build-arg "FISHERMAN_REPO=${FISHERMAN_REPO}" \
	--build-arg "FISHERMAN_REF=${FISHERMAN_REF}" \
	--build-arg "GNOME_SETUP_COMPAT=${GNOME_SETUP_COMPAT}" \
	-t "${TAG}" "${HERE}"
