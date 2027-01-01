#!/usr/bin/env bash
# Our installer on Rune for GNOME. Usage: build.sh OUTDIR
#
# MEDIUM_GNOME_FRONTEND=gnome-setup builds gnome-setup instead: the Snapper
# medium keeps it (snapper/medium-payload.sh).
set -euo pipefail
frontends="$(dirname "${BASH_SOURCE[0]}")/.."
OUT="${1:?usage: build.sh OUTDIR}"
if [[ "${MEDIUM_GNOME_FRONTEND:-rune}" == gnome-setup ]]; then
	exec "${frontends}/gnome-setup/build.sh" "${OUT}"
fi
exec "${frontends}/rune/build.sh" gnome "${OUT}"
