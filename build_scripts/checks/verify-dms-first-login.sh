#!/usr/bin/env bash
# DMS first-login contract: a new account gets no DMS window over its desktop.
#
# DMS opens "Welcome" on a first launch, and "What's New" on every other start
# until the account has a marker for the release line. /etc/skel's .firstlaunch
# suppresses the first and so causes the second: DMS 2.1 opened "What's New"
# over the installer and over the first desktop (wolffish:niri, image-installer
# run 50838111534, tunaOS#5975). So each /etc/skel directory with .firstlaunch
# must also have .changelog-<major.minor> of the DMS in the image.
#
# USAGE
#   verify-dms-first-login.sh [--root DIR]
#
# Output, one line:
#   TUNAOS_DMS_FIRST_LOGIN_OK release=<major.minor>
#   TUNAOS_DMS_FIRST_LOGIN_SKIP reason=<text>
#   TUNAOS_DMS_FIRST_LOGIN_FAIL reason=<text>
set -euo pipefail

root=""
while (($#)); do
	case "$1" in
	--root)
		root="${2:?--root needs a directory}"
		shift 2
		;;
	*)
		echo "usage: $0 [--root DIR]" >&2
		exit 2
		;;
	esac
done
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ ! -x "${root}/usr/bin/dms" ]]; then
	echo "TUNAOS_DMS_FIRST_LOGIN_SKIP reason=no-dms"
	exit 0
fi
dirs=()
for d in DankMaterialShell dms; do
	[[ -f "${root}/etc/skel/.config/${d}/.firstlaunch" ]] && dirs+=("$d")
done
if ((${#dirs[@]} == 0)); then
	echo "TUNAOS_DMS_FIRST_LOGIN_SKIP reason=no-firstlaunch-marker"
	exit 0
fi
release="$("${here}/../desktop/dms-release-line.sh" "$root")"
if [[ -z "$release" ]]; then
	echo "TUNAOS_DMS_FIRST_LOGIN_FAIL reason=dms version gave no release number"
	exit 1
fi
for d in "${dirs[@]}"; do
	if [[ ! -f "${root}/etc/skel/.config/${d}/.changelog-${release}" ]]; then
		echo "TUNAOS_DMS_FIRST_LOGIN_FAIL reason=/etc/skel/.config/${d} has no .changelog-${release}"
		exit 1
	fi
done
echo "TUNAOS_DMS_FIRST_LOGIN_OK release=${release}"
