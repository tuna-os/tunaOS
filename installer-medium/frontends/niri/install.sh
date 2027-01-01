#!/usr/bin/env bash
# Niri live session: our installer on Rune, autostarted (tunaOS#4905).
# Contract: frontends/README.md. Run by install-frontend.sh.
set -euo pipefail
# shellcheck disable=SC1091
source "${MEDIUM_FRONTENDS:?run through install-frontend.sh}/lib.sh"
# shellcheck disable=SC1091
source "${MEDIUM_FRONTENDS}/rune/install-rune.sh"
fe_init "$1" niri
fe_install_rune niri org.tunaos.InstallerNiri
fe_install_session_hook
# niri/live-setup adds a second start path (spawn-at-startup), so the launcher
# runs with --once.
fe_autostart "Install to disk" --once --icon org.tunaos.InstallerNiri -- "${FE_RUNE_LAUNCHER}"
