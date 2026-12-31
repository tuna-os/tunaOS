#!/usr/bin/env bash
# Bake the fixed Flatpak set into the medium's /var (tunaOS#4907).
#
# Usage: installer-medium/flatpak/bake-flatpaks.sh CELL TARGET [--dry-run]
#
# TARGET is the mounted medium root, or a disk image to loop-mount (CI).
# Installs and DEPLOYS exactly the [flatpak_preinstall] table from tunaos.toml
# for the cell's desktop (common plus its desktop_additions), each app from the
# remote the table names (Flathub, FlatPark, or a project's tuna-os remote), into the medium's
# /var/lib/flatpak, so the apps run in the live session and on the installed
# system without a first-boot step. Then runs scripts/check-flatpak-medium.py
# against the store itself (flatpak list), not the list this script read, so
# the baked set and the generated policy can never drift. With --dry-run,
# print the install list and exit 0.
#
# A cell with `flatpak_set = "image"` ([[installer_medium.cells]], ohio:tuna)
# takes the set from the preinstall.d files of its own image instead
# (image-set.py), and the check compares the store with that same set (#6621).
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "${HERE}/../.." && pwd)"
CELL="${1:?usage: bake-flatpaks.sh CELL TARGET [--dry-run]}"
TARGET="${2:?usage: bake-flatpaks.sh CELL TARGET [--dry-run]}"
DRY_RUN="${3:-}"
# The live layer image that build-live-image.sh tagged (build-to-disk.sh uses
# the same name). Its flatpak applies the image's remotes.d to the store.
LIVE_TAG="${MEDIUM_LIVE_TAG:-medium-live-${CELL%%:*}-${CELL##*:}}"
# The desktop is the flavor up to its first dash (kde-nvidia bakes the kde
# set), as scripts/lib/installer_medium.py resolves it. The installer is the
# cell's frontend app ID (org.tunaos.InstallerXfce) or gnome-setup.
read -r DESKTOP INSTALLER FLATPAK_SET < <(python3 -c 'import importlib.util,sys
from pathlib import Path
root = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("c", root / "scripts/lib/tunaos_config.py")
c = importlib.util.module_from_spec(spec); spec.loader.exec_module(c)
cell = c.installer_medium_policy().cell(c.load(root / "tunaos.toml"), sys.argv[2])
print(cell["desktop"], cell["installer"], cell["flatpak_set"] or "policy")' "${ROOT}" "${CELL}")
[[ -n ${DESKTOP} && -n ${INSTALLER} ]] || {
	echo "flatpak: no desktop or installer for ${CELL}" >&2
	exit 1
}

# The resolved "ID BRANCH REMOTE" lines of an image-declared set.
image_set=""
apps() {
	if [[ "${FLATPAK_SET}" = "image" ]]; then
		[[ -z "${image_set}" ]] || printf '%s\n' "${image_set}"
		return
	fi
	python3 -c 'import importlib.util,sys
from pathlib import Path
root = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("c", root / "scripts/lib/tunaos_config.py")
c = importlib.util.module_from_spec(spec); spec.loader.exec_module(c)
for app in c.flatpak_policy().apps(c.load(root / "tunaos.toml"), sys.argv[2]):
    print(app["id"] + " " + app["branch"] + " " + app["remote"])' "${ROOT}" "${DESKTOP}"
}

# FlatPark's descriptor URL and pinned key ([flatpak_remotes.flatpark]), for the
# apps that name it (the GTK Office Suite, Compass): Flathub does not carry them.
flatpark_pin() {
	python3 -c 'import importlib.util,sys
from pathlib import Path
root = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("c", root / "scripts/lib/tunaos_config.py")
c = importlib.util.module_from_spec(spec); spec.loader.exec_module(c)
entry = c.load(root / "tunaos.toml").get("flatpak_remotes", {}).get("flatpark", {})
print(entry.get("url", ""), entry.get("gpg_fingerprint", ""))' "${ROOT}"
}

# A project's own tuna-os remote ([flatpak_preinstall] remote_url), for the apps
# that name it. Empty when the project runs no remote (TunaOS runs none), which
# the policy rejects for any app that needs it.
tuna_remote_url() {
	python3 -c 'import importlib.util,sys
from pathlib import Path
root = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("c", root / "scripts/lib/tunaos_config.py")
c = importlib.util.module_from_spec(spec); spec.loader.exec_module(c)
print(c.load(root / "tunaos.toml")["flatpak_preinstall"].get("remote_url", ""))' "${ROOT}"
}

if [[ "${FLATPAK_SET}" = "image" ]]; then
	echo "flatpak: bake the image-declared apps for ${DESKTOP} into the /var/lib/flatpak of ${TARGET}"
else
	echo "flatpak: bake $(apps | wc -l) apps for ${DESKTOP} into the /var/lib/flatpak of ${TARGET}"
fi
if [[ "${DRY_RUN}" = "--dry-run" ]]; then
	while read -r id branch remote; do
		[[ -n "${id}" ]] || continue
		echo "flatpak install --system --noninteractive --no-related ${remote} ${id}//${branch}"
	done < <(apps)
	[[ "${FLATPAK_SET}" != "image" ]] ||
		echo "image-set.py <root of ${LIVE_TAG}> --remote flathub --remote flatpark (dry run)"
	echo "podman run ${LIVE_TAG} flatpak remotes --system (applies the image's remotes.d to <root>/var/lib/flatpak, dry run)"
	echo "check-flatpak-medium.py --desktop ${DESKTOP} --installer ${INSTALLER} --store <root>/var/lib/flatpak (dry run)"
	exit 0
fi
[[ ${EUID} -eq 0 ]] || {
	echo "bake-flatpaks: run as root (loop devices)" >&2
	exit 1
}
mnt="${TARGET}"
if [[ ! -d "${TARGET}" ]]; then
	mnt="$(mktemp -d)"
	loop="$(losetup --find --show --partscan "${TARGET}")"
	udevadm settle
	# The ESP and the /boot of a GRUB cell come first: the root is the partition
	# that is neither.
	root_part="$(for p in "${loop}"p*; do
		ptype="$(blkid -p -s PART_ENTRY_TYPE -o value "$p" | tr '[:upper:]' '[:lower:]')"
		case "${ptype}" in
		c12a7328-f81f-11d2-ba4b-00a0c93ec93b | bc13c2ff-59e6-4262-a352-b275fd6f7172) continue ;;
		esac
		fstype="$(blkid -p -s TYPE -o value "$p" || true)"
		[[ -n "${fstype}" ]] && echo "$p" && break
	done)"
	mount "${root_part}" "${mnt}"
	# shellcheck disable=SC2064
	trap "umount ${mnt}; losetup -d ${loop}; rm -rf ${mnt}" EXIT
fi
# The system installation of the medium, not of the build host. flatpak has
# no --target-dir option; FLATPAK_SYSTEM_DIR names the installation. On an
# ostree or composefs medium the mounted root is the sysroot, so /var is the
# var directory of the deployment (medium-paths.sh).
# shellcheck disable=SC1091
source "${HERE}/../medium-paths.sh"
var_lib="$(medium_var_dir "${mnt}")/lib/flatpak"
mkdir -p "${var_lib}"
export FLATPAK_SYSTEM_DIR="${var_lib}"
REMOTE="${MEDIUM_FLATPAK_REMOTE:-flathub}"
REMOTE_URL="${MEDIUM_FLATPAK_REMOTE_URL:-https://dl.flathub.org/repo/flathub.flatpakrepo}"
flatpak remote-add --system --if-not-exists "${REMOTE}" "${REMOTE_URL}"
# The image's declaration names no remote, so FlatPark is needed to look it up.
if [[ "${FLATPAK_SET}" = "image" ]] || apps | grep -q ' flatpark$'; then
	read -r FLATPARK_URL FLATPARK_FPR < <(flatpark_pin)
	[[ -n "${FLATPARK_URL}" && -n "${FLATPARK_FPR}" ]] || {
		echo "flatpak: an app is declared on the flatpark remote but [flatpak_remotes.flatpark] is missing" >&2
		exit 1
	}
	# The same pin as the image (tuna-flatpak-remote.sh): only the reviewed key is trusted.
	flatpark_repo="$(mktemp --suffix=.flatpakrepo)"
	curl --retry 3 --fail -sSL -o "${flatpark_repo}" "${FLATPARK_URL}"
	"${ROOT}/build_scripts/lib/flatpakrepo-pin.sh" "${flatpark_repo}" "${FLATPARK_FPR}"
	flatpak remote-add --system --if-not-exists flatpark "${flatpark_repo}"
	rm -f "${flatpark_repo}"
fi
if apps | grep -q ' tuna-os$'; then
	TUNA_URL="${MEDIUM_TUNA_REMOTE_URL:-$(tuna_remote_url)}"
	[[ -n "${TUNA_URL}" ]] || {
		echo "flatpak: an app is declared on the tuna-os remote but flatpak_preinstall.remote_url is empty" >&2
		exit 1
	}
	flatpak remote-add --system --if-not-exists tuna-os "${TUNA_URL}"
fi
# A tuna-os remote is oci+https: flatpak asks org.flatpak.Authenticator.Oci
# for a token on the session bus. The root build of a runner has no session
# bus, and the install stopped with "Cannot autolaunch D-Bus without X11
# $DISPLAY" (albacore:gnome run 46686724738). The installs get a bus of their own.
session=()
if [[ -z "${DBUS_SESSION_BUS_ADDRESS:-}" ]] && command -v dbus-run-session >/dev/null; then
	# shellcheck disable=SC2034 # read by bake_install_apps
	session=(dbus-run-session --)
fi
# FlatPark publishes some apps for x86_64 only (org.tunaos.letters has no
# aarch64 build: image-installer run 51992376727 stopped at "Nothing matches
# org.tunaos.letters in remote flatpark"). See install-apps.sh for the skip.
# shellcheck disable=SC1091
source "${HERE}/install-apps.sh"
absent=()
arch="$(flatpak --default-arch)"
expected=()
if [[ "${FLATPAK_SET}" = "image" ]]; then
	rootfs="$(podman image mount "${LIVE_TAG}")"
	declared="$(mktemp)"
	expected=(--declared "${declared}")
	image_set="$(python3 "${HERE}/image-set.py" "${rootfs}" --arch "${arch}" \
		--remote "flathub=${REMOTE}" --remote flatpark=flatpark --apps-out "${declared}")"
	podman image unmount "${LIVE_TAG}" >/dev/null
	echo "flatpak: ${LIVE_TAG} declares $(wc -l <"${declared}") apps"
fi
bake_install_apps "${arch}" < <(apps)
# The image's own remotes.d. The flatpak of the build host added the remotes
# above and marked none of the image's /usr/share/flatpak/remotes.d or
# /etc/flatpak/remotes.d files applied, so the image's flatpak adds them at its
# first command on the medium. tromso:kde ships FlatPark there. Its live
# session's clock read 2011-11-11 (BuildStream's file date), so gpg refused
# the FlatPark key, made in 2026, as "created 5334 days in the future". Every
# `flatpak run` then stopped at "GPG: Unable to export keys: GPGME: No data"
# and the installer never started (image-installer run 48707206633). The
# image's flatpak applies them now, on the build host, so the medium and every
# system it installs start with them applied. A cell whose image ships no
# extra remote changes nothing.
if podman image exists "${LIVE_TAG}" 2>/dev/null; then
	podman run --rm --network=none --security-opt label=disable --entrypoint sh \
		-v "${var_lib}:/var/lib/flatpak" "${LIVE_TAG}" \
		-c 'command -v flatpak >/dev/null || exit 0; flatpak remotes --system --show-disabled'
else
	echo "flatpak: no local image ${LIVE_TAG}; the image's remotes.d is not applied" >&2
fi
# The native frontend's Flatpak is in the same store (install-frontend.sh,
# pinned by its pin.env): not part of the [flatpak_preinstall] set.
bake_absent_args
python3 "${ROOT}/scripts/check-flatpak-medium.py" --desktop "${DESKTOP}" --installer "${INSTALLER}" --store "${var_lib}" "${expected[@]}" "${absent[@]}"
[[ -z "${declared:-}" ]] || rm -f "${declared}"
echo "flatpak: baked"
