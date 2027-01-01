#!/usr/bin/env bash
# The [tunaos] pacman repository for a Containerfile.arch desktop stage.
#
#   arch-tunaos-repo.sh add     trust the key, list [tunaos] before [extra], sync it
#   arch-tunaos-repo.sh remove  take it out again (the image cannot reach it at
#                               run time, docs/adr/0019-packages-from-ghcr.md)
#
# Before [extra], not after: pacman takes the first repository that provides a
# name and does not compare versions, so after [extra] the Arch build of
# xdg-desktop-portal-gnome wins over the TunaOS one (tunaOS#6206).
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../lib/tunaos-repo.sh
source "${here}/../lib/tunaos-repo.sh"
conf="${TUNAOS_PACMAN_CONF:-/etc/pacman.conf}"

case "${1:-}" in
add)
	grep -qx '\[extra\]' "${conf}" || {
		echo "ERROR: no [extra] section in ${conf}" >&2
		exit 1
	}
	pacman-key --init
	pacman-key --add "${here}/../../experiences/tuna/tideforge-public.gpg"
	pacman-key --lsign-key 4E5CC9F8B3B521793D95266E629BE6EA45188366
	# shellcheck disable=SC2016  # $arch is pacman's variable
	block="$(printf '[tunaos]\nSigLevel = Required DatabaseOptional\nServer = https://repo.tunaos.org/pacman/arch/$arch\n' | tunaos_repo_filter)"
	new="$(awk -v block="${block}" '$0 == "[extra]" { print block; print "" } { print }' "${conf}")"
	printf '%s\n' "${new}" >"${conf}"
	# Sync this repository alone: a plain -Sy would refresh the others too, and
	# an install after it is a partial upgrade.
	sync_conf="$(mktemp)"
	printf '[options]\nArchitecture = auto\nLogFile = /dev/null\nDBPath = %s\n%s\n' \
		"$(pacman-conf DBPath)" "${block}" >"${sync_conf}"
	pacman -Sy --noconfirm --config "${sync_conf}"
	rm -f "${sync_conf}"
	;;
remove)
	sed -i '/^\[tunaos\]$/,/^Server = /d' "${conf}"
	rm -f "$(pacman-conf DBPath)"/sync/tunaos.*
	;;
*)
	echo "usage: $0 add|remove" >&2
	exit 2
	;;
esac
