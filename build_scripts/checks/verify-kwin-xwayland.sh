#!/usr/bin/env bash
# KWin session contract: a kwin whose session unit starts it with --xwayland
# is built with Xwayland support.
#
# plasma-kwin_wayland.service starts "kwin_wayland_wrapper --xwayland". A
# kwin built with KWIN_BUILD_X11=OFF has no Xwayland support and rejects the
# option: on the wolffish:kde medium it exited with "kwin: Unknown option
# 'xwayland'" until systemd gave up, and the Plasma session ended
# (image-installer run 48824663467, tuna-os/tunaos-packages #1233). Only a
# kwin built with X11 support links libxcb-composite.
#
# An image without the unit (no KWin session) passes.
#
# USAGE
#   verify-kwin-xwayland.sh [--root DIR]
#
# Output, one line:
#   TUNAOS_KWIN_XWAYLAND_OK lib=<path>
#   TUNAOS_KWIN_XWAYLAND_SKIP reason=<no-kwin-session|no-xwayland-option>
#   TUNAOS_KWIN_XWAYLAND_FAIL reason=<no-libkwin|no-x11-support>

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

unit="${root}/usr/lib/systemd/user/plasma-kwin_wayland.service"
if [[ ! -f "$unit" ]]; then
	echo "TUNAOS_KWIN_XWAYLAND_SKIP reason=no-kwin-session"
	exit 0
fi
if ! grep -q -- '--xwayland' "$unit"; then
	echo "TUNAOS_KWIN_XWAYLAND_SKIP reason=no-xwayland-option"
	exit 0
fi

lib=""
for candidate in "${root}"/usr/lib/libkwin.so.* "${root}"/usr/lib64/libkwin.so.*; do
	[[ -f "$candidate" ]] && {
		lib="$candidate"
		break
	}
done
if [[ -z "$lib" ]]; then
	echo "TUNAOS_KWIN_XWAYLAND_FAIL reason=no-libkwin"
	exit 1
fi

# NEEDED entries, read from the ELF file itself so the check also works on a
# root that is not the running system (--root).
if ! LC_ALL=C grep -aq 'libxcb-composite\.so' "$lib"; then
	echo "TUNAOS_KWIN_XWAYLAND_FAIL reason=no-x11-support"
	exit 1
fi
echo "TUNAOS_KWIN_XWAYLAND_OK lib=${lib#"${root}"}"
