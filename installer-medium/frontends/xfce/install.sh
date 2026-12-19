#!/usr/bin/env bash
# shellcheck disable=SC1091,SC2034,SC2154
# Install the xfce installer frontend on the medium (tunaOS#4905, ADR 0018).
# Usage: install.sh ROOT [--dry-run] | --check-pin
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=frontend-common.sh
. "${HERE}/frontend-common.sh"
fe_desktop=xfce
# BOOTC_INSTALLER_BACKEND=daemon is the switch this frontend reads at the pinned source commit
fe_extra_env=(BOOTC_INSTALLER_BACKEND=daemon)

# The live-session files (autostart entry, boot hook, payload list) come from
# ../live-session.sh. It is read here, not at the top: --check-pin needs only
# the pin.
fe_autostart() {
	# shellcheck source=../live-session.sh disable=SC1091
	. "${MEDIUM_FRONTENDS:-${HERE}/..}/live-session.sh"
	ls_autostart "$1"
	# The greetd session of the EL10 cells runs on the user bus (tunaOS#5269).
	if [[ $1 == plan ]]; then
		fe_say "  live session launcher /usr/lib/medium-live/xfce-wayland-session (user bus)"
	else
		ls_put 0755 /usr/lib/medium-live/xfce-wayland-session <"${HERE}/wayland-session"
		sort -u -o "${ls_list}" "${ls_list}"
	fi
}

fe_main "$@"
