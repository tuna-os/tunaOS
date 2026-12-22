#!/usr/bin/env bash
# Print the release line (major.minor) of the installed DankMaterialShell.
#
# Prints nothing when there is no dms or its version is not readable.
# `dms version` prints "dms v2.1.2" for a release and "dms (git) v2.2-5635" for
# a git build; the UI version of a git build is in the binary, not in a file.
# dms refuses to run as root ("This program should not be run as root", DMS
# main.go), so root asks as nobody, with no home for dms to write to.
#
#   dms-release-line.sh [ROOT]
set -euo pipefail

dms="${1:-}/usr/bin/dms"
[[ -x "$dms" ]] || exit 0
ask=(env HOME=/nonexistent "$dms" version)
if [[ "$(id -u)" -eq 0 ]]; then
	ask=(setpriv --reuid=65534 --regid=65534 --clear-groups "${ask[@]}")
fi
out="$("${ask[@]}" 2>/dev/null || true)"
sed -nE 's/^dms (\(git\) )?v?([0-9]+\.[0-9]+).*/\2/p' <<<"$out" | head -n1
