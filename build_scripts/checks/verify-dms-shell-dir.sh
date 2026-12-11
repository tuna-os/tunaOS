#!/usr/bin/env bash
# DMS shell contract: a session that runs DankMaterialShell can find its UI.
#
# DMS 2.1 resolves its UI from -c, DMS_SHELL_DIR, a running instance, then the
# UI embedded in the binary; it no longer searches /usr/share/quickshell/dms.
# A dms built without the embedded UI then exits at every start with "this dms
# build has no embedded UI; pass -c <dir> or set DMS_SHELL_DIR", and niri shows
# a grey screen (wolffish:niri, image-installer run 48690694437, tunaOS#5353).
# This check requires DMS_SHELL_DIR in the user environment (environment.d) to
# name a directory that holds shell.qml.
#
# An image without dms passes.
#
# USAGE
#   verify-dms-shell-dir.sh [--root DIR]
#
# Output, one line:
#   TUNAOS_DMS_SHELL_DIR_OK dir=<dir>
#   TUNAOS_DMS_SHELL_DIR_SKIP reason=no-dms
#   TUNAOS_DMS_SHELL_DIR_FAIL reason=<text>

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

if [[ ! -x "${root}/usr/bin/dms" ]]; then
	echo "TUNAOS_DMS_SHELL_DIR_SKIP reason=no-dms"
	exit 0
fi

# environment.d: /etc overrides /usr/lib by file name; the last assignment wins.
dir=""
for d in "${root}/usr/lib/environment.d" "${root}/etc/environment.d"; do
	for f in "$d"/*.conf; do
		[[ -f "$f" ]] || continue
		v="$(sed -n -E 's/^[[:space:]]*DMS_SHELL_DIR=//p' "$f" | tail -n1)"
		[[ -n "$v" ]] && dir="$v"
	done
done
if [[ -z "$dir" ]]; then
	echo "TUNAOS_DMS_SHELL_DIR_FAIL reason=no DMS_SHELL_DIR in environment.d"
	exit 1
fi
if [[ ! -f "${root}${dir}/shell.qml" ]]; then
	echo "TUNAOS_DMS_SHELL_DIR_FAIL reason=${dir}/shell.qml is missing"
	exit 1
fi
echo "TUNAOS_DMS_SHELL_DIR_OK dir=${dir}"
