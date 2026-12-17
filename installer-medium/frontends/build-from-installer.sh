#!/usr/bin/env bash
# Build one native frontend's Flatpak from a tuna-os/installer checkout, for a
# medium that tests that commit instead of the pin (image-installer.yml
# input installer_ref).
#
# Usage: installer-medium/frontends/build-from-installer.sh DESKTOP CHECKOUT OUTDIR [--dry-run]
#
# DESKTOP is kde, cosmic, niri or xfce. CHECKOUT is tuna-os/installer at the
# commit under test, with its submodules. The build is the one the
# installer's own CI runs (publish-oci.yml): flatpak-builder in the
# ghcr.io/flathub-infra/flatpak-github-actions image that
# shared/ci/frontends.json names, then `flatpak build-bundle --oci`. It
# writes OUTDIR/oci (the OCI layout) and OUTDIR/pin.env (frontend_pin.py
# override: the local digest, SOURCE_COMMIT = the checkout's commit).
# build-live-image.sh takes OUTDIR as MEDIUM_FRONTEND_OVERRIDE.
#
# Why build here and not pull: tuna-os/installer publishes a frontend image
# only from release.yml (prod) or a manual publish-flatpak.yml dispatch, to
# the moving tag ghcr.io/tuna-os/bootc-installer:<frontend>-<arch>. No image
# exists for a pull request or a dev commit, and no tag names a commit.
#
# Runs as root: podman shares the root storage on the runner's large volume
# with the medium build. --dry-run prints the commands and runs nothing.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DESKTOP="${1:?usage: build-from-installer.sh DESKTOP CHECKOUT OUTDIR [--dry-run]}"
SRC="${2:?usage: build-from-installer.sh DESKTOP CHECKOUT OUTDIR [--dry-run]}"
OUT="${3:?usage: build-from-installer.sh DESKTOP CHECKOUT OUTDIR [--dry-run]}"
DRY_RUN="${4:-}"
ARCH="${TUNA_FRONTEND_ARCH:-$(uname -m)}"

case "${DESKTOP}" in
kde | cosmic | niri | xfce) ;;
*)
	echo "build-from-installer: ${DESKTOP} has no native frontend (kde cosmic niri xfce)" >&2
	exit 1
	;;
esac
[[ "${SRC}" == /* && "${OUT}" == /* && "${OUT}" != / ]] || {
	echo "build-from-installer: CHECKOUT and OUTDIR must be absolute paths, OUTDIR not /" >&2
	exit 1
}
REF="$(git -C "${SRC}" rev-parse HEAD)"
[[ "${REF}" =~ ^[0-9a-f]{40}$ ]] || {
	echo "build-from-installer: ${SRC} HEAD is not a commit" >&2
	exit 1
}
declare -A row=()
while IFS='=' read -r key value; do
	row["${key}"]="${value}"
done < <(python3 "${HERE}/frontend_pin.py" row "${DESKTOP}" "${SRC}")
APP="${row[app-id]:?}"
MANIFEST="${row[manifest-path]:?}"
IMAGE="ghcr.io/flathub-infra/flatpak-github-actions:${row[flatpak-builder-image]:?}"

# The flatpak-builder arguments of flatpak/flatpak-github-actions v6.8 (the
# action publish-oci.yml uses), so the bundle matches what the installer's
# CI builds. The subject is the label the pin bump reads back. The action
# wraps the build in xvfb-run for its optional tests; a build without
# tests needs no display.
build=(flatpak-builder --repo=/out/repo --disable-rofiles-fuse
	--install-deps-from=flathub "--subject=Built from ${REF}" --force-clean
	--default-branch=master "--arch=${ARCH}" --state-dir /out/state /out/build "/src/${MANIFEST}")
bundle=(flatpak build-bundle --oci "--arch=${ARCH}" /out/repo /out/oci "${APP}")
# /var/lib/flatpak is a volume, as in publish-oci.yml: the image's
# preinstalled SDK must not sit in an overlay layer while it is updated.
# -t: flatpak-builder writes its progress through stdio, which a pipe holds
# in a full buffer, and a build that stalled printed nothing for 44 minutes
# after the image pull (runs 50169321631, 50169327321). The host network:
# the runner's podman has no working CNI bridge ("failed to find plugin
# bridge" in the same runs).
run=(podman run --rm -t --network host --privileged -v "${SRC}:/src" -v "${OUT}:/out" -v /var/lib/flatpak
	-w /src "${IMAGE}" bash -euo pipefail -c '"$@"' --)

echo "build-from-installer: ${APP} (${ARCH}) from tuna-os/installer ${REF}"
echo "build-from-installer: ${run[*]} ${build[*]}"
echo "build-from-installer: ${run[*]} ${bundle[*]}"
if [[ "${DRY_RUN}" = "--dry-run" ]]; then
	echo "build-from-installer: dry run: nothing built"
	exit 0
fi
rm -rf -- "${OUT}"
install -d "${OUT}"
"${run[@]}" flatpak remotes --show-details
"${run[@]}" "${build[@]}"
"${run[@]}" "${bundle[@]}"
# The runtime of a manifest that moved off the pin's branch is resolved on
# flathub (frontend_pin.py override).
flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
python3 "${HERE}/frontend_pin.py" override --pin "${HERE}/${DESKTOP}/pin.env" \
	--checkout "${SRC}" --desktop "${DESKTOP}" --oci "${OUT}/oci" --arch "${ARCH}" \
	--out "${OUT}/pin.env"
rm -rf -- "${OUT}/repo" "${OUT}/build" "${OUT}/state"
echo "build-from-installer: ${OUT}/oci $(sed -n "s/^OCI_DIGEST_${ARCH}=//p" "${OUT}/pin.env")"
