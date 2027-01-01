#!/usr/bin/env bash
# COSMIC live session: our installer on Rune, autostarted (tunaOS#4905).
# Contract: frontends/README.md. Run by install-frontend.sh.
set -euo pipefail
# shellcheck disable=SC1091
source "${MEDIUM_FRONTENDS:?run through install-frontend.sh}/lib.sh"
# shellcheck disable=SC1091
source "${MEDIUM_FRONTENDS}/rune/install-rune.sh"
fe_init "$1" cosmic
fe_install_rune cosmic org.tunaos.InstallerCosmic
fe_install_session_hook
fe_autostart "Install to disk" --icon org.tunaos.InstallerCosmic -- "${FE_RUNE_LAUNCHER}"
