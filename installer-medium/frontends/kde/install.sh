#!/usr/bin/env bash
# KDE live session: our installer on Rune, autostarted (tunaOS#4905).
# Contract: frontends/README.md. Run by install-frontend.sh.
set -euo pipefail
# shellcheck disable=SC1091
source "${MEDIUM_FRONTENDS:?run through install-frontend.sh}/lib.sh"
# shellcheck disable=SC1091
source "${MEDIUM_FRONTENDS}/rune/install-rune.sh"
fe_init "$1" kde
fe_install_rune kde org.tunaos.InstallerKde
# KDE has no boot hook: medium-live-setup writes the SDDM autologin.
fe_autostart "Install to disk" --icon org.tunaos.InstallerKde \
	--entry X-KDE-autostart-phase=2 -- "${FE_RUNE_LAUNCHER}"
