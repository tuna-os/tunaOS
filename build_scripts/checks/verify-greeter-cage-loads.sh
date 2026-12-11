#!/usr/bin/env bash
# Greeter compositor contract: cage, which greetd-gtkgreet.sh starts the
# gtkgreet login screen under, loads its libraries.
#
# A cage package that names no wlroots dependency installs without it, and the
# login screen is then only "cage: error while loading shared libraries:
# libwlroots-0.20.so" (wolffish:niri, image-installer run 48614985222,
# tunaOS#5353). `cage -h` prints its usage only after the dynamic linker has
# loaded every library, so this check runs it.
#
# An image without cage passes.
#
# USAGE
#   verify-greeter-cage-loads.sh [--root DIR]
#
# Output, one line:
#   TUNAOS_GREETER_CAGE_OK
#   TUNAOS_GREETER_CAGE_SKIP reason=no-cage
#   TUNAOS_GREETER_CAGE_FAIL reason=<text>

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

cage="${root}/usr/bin/cage"
if [[ ! -x "$cage" ]]; then
	echo "TUNAOS_GREETER_CAGE_SKIP reason=no-cage"
	exit 0
fi

out="$("$cage" -h 2>&1 || true)"
if ! grep -qi 'usage' <<<"$out"; then
	echo "TUNAOS_GREETER_CAGE_FAIL reason=$(head -n1 <<<"$out")"
	exit 1
fi
echo "TUNAOS_GREETER_CAGE_OK"
