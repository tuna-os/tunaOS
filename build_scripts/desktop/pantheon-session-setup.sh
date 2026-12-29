#!/usr/bin/env bash
# Pantheon setup for the bases that do not run configure-desktop-runtime.sh.
#
# configure-desktop-runtime.sh runs only in Containerfile.ubuntu. It runs
# pantheon-lightdm-ordering.sh (LightDM after accounts-daemon, #5977) and
# pantheon-greeter-refresh.sh (the greeter shows "Account disabled" for the
# account Initial Setup made, until LightDM restarts: gurnard-pantheon,
# iso-builder run 44516439600) and pantheon-set-branding.sh (the variant
# wallpaper in the session and on the greeter). pantheon-terminal-shortcut.sh
# binds Super+T to the terminal. marlin:pantheon builds from
# Containerfile.arch, where install-desktop.sh is the only desktop step, so
# the profile names this operation in after_install.
#
# install-desktop.sh SOURCES after_install scripts, with its own "$1" (the
# desktop name) still set. pantheon-set-branding.sh reads "$1" as a target
# root, so all helpers run as child processes here, with no arguments.
set -euo pipefail

_pss_dir="/run/context/build_scripts/desktop"
bash "${_pss_dir}/pantheon-greeter-refresh.sh"
bash "${_pss_dir}/pantheon-lightdm-ordering.sh"
bash "${_pss_dir}/pantheon-session-user-units.sh"
bash "${_pss_dir}/pantheon-set-branding.sh"
bash "${_pss_dir}/pantheon-terminal-shortcut.sh"
unset _pss_dir
