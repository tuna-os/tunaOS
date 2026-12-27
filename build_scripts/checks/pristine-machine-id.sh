#!/usr/bin/env bash
# The image must not carry a machine-id (tunaOS#5103, tunaOS#5258). A package
# scriptlet commits one while the image builds: an apt postinst (dbus) on
# Debian and Ubuntu, and the systemd and dbus-daemon scriptlets on EL10
# (skipjack:gnome rev 97bb797 carried e524ac88... in /etc/machine-id and in
# /var/lib/dbus/machine-id). Every machine installed from such an image shares
# that identity, and fishermand refuses the medium ("postfix: medium carries a
# machine-id ...; it is not pristine", gurnard:pantheon run 45993359445, every
# skipjack cell of run 46703632252).
#
# Usage: pristine-machine-id.sh [uninitialized|empty]
#
# The argument is the value that replaces a committed id. Without it, a root
# that has dnf gets `empty` and every other root gets `uninitialized`:
#   - `uninitialized` makes the next boot a first boot. systemd commits a fresh
#     id and applies the full preset policy (the apt, pacman and zypper images).
#   - An empty file is not a first boot (machine-id(5)). The dnf bootc bases
#     ship it, and a first-boot preset pass there removes enablements made in
#     /etc (docs/ci-troubleshooting/failures/section-10-*.md).
# A file that already holds `uninitialized` is kept. An empty file is kept
# unless the target is `uninitialized`.
#
# /var/lib/dbus/machine-id is removed unless it is a symlink: libdbus reads
# /etc/machine-id first, and Debian makes the dbus path a link to it.
#
# MACHINE_ID_FILE, DBUS_MACHINE_ID_FILE and PRISTINE_ROOT are for the test suite.
set -euo pipefail

root="${PRISTINE_ROOT:-}"
file="${MACHINE_ID_FILE:-${root}/etc/machine-id}"
dbus_file="${DBUS_MACHINE_ID_FILE:-${root}/var/lib/dbus/machine-id}"

target="${1:-}"
if [[ -z "${target}" ]]; then
	if [[ -x "${root}/usr/bin/dnf" || -x "${root}/usr/bin/dnf5" ]]; then
		target=empty
	else
		target=uninitialized
	fi
fi
case "${target}" in
uninitialized) want='uninitialized' ;;
empty) want='' ;;
*)
	echo "ERROR: pristine-machine-id.sh: unknown target '${target}' (uninitialized|empty)" >&2
	exit 2
	;;
esac

got=""
if [[ -f "${file}" ]]; then
	got="$(<"${file}")"
fi
if [[ ! -f "${file}" || ("${got}" != uninitialized && "${got}" != "${want}") ]]; then
	printf '%s' "${want}" >"${file}"
	if [[ -n "${want}" ]]; then
		printf '\n' >>"${file}"
	fi
fi

if [[ -e "${dbus_file}" && ! -L "${dbus_file}" ]]; then
	rm -f "${dbus_file}"
fi

got="$(<"${file}")"
if [[ "${got}" != uninitialized && "${got}" != "${want}" ]]; then
	echo "ERROR: ${file} holds '${got}'; an image must ship '${want}' or 'uninitialized' (tunaOS#5258)" >&2
	exit 1
fi
if [[ -e "${dbus_file}" && ! -L "${dbus_file}" ]]; then
	echo "ERROR: ${dbus_file} is still a file; an image must not ship a D-Bus machine-id (tunaOS#5258)" >&2
	exit 1
fi
