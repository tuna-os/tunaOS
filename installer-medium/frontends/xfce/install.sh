#!/usr/bin/env bash
# XFCE live session: our installer on Rune, autostarted (tunaOS#4905).
# Contract: frontends/README.md. Run by install-frontend.sh.
set -euo pipefail
# shellcheck disable=SC1091
source "${MEDIUM_FRONTENDS:?run through install-frontend.sh}/lib.sh"
# shellcheck disable=SC1091
source "${MEDIUM_FRONTENDS}/rune/install-rune.sh"
fe_init "$1" xfce
fe_install_rune xfce org.tunaos.InstallerXfce
fe_install_session_hook
# The greetd session of the EL10 cells runs on the user bus (tunaOS#5269).
fe_install 0755 "${MEDIUM_FRONTENDS}/xfce/wayland-session" /usr/lib/medium-live/xfce-wayland-session
fe_autostart "Install to disk" --icon org.tunaos.InstallerXfce -- "${FE_RUNE_LAUNCHER}"
