#!/usr/bin/env bash
# verify-image-machine-id.sh <image>: fail when a built image ships a
# committed machine-id (tunaOS#5103, tunaOS#5258).
#
# Every machine installed from such an image shares that id, and fishermand
# refuses the medium: "postfix: medium carries a machine-id (e524ac88...); it
# is not pristine" (skipjack, run 46703632252). /etc/machine-id must be absent,
# empty or `uninitialized`. /var/lib/dbus/machine-id must be absent or hold
# no id: systemd reads it when /etc/machine-id is empty (machine-id(5)).
#
# The files are read from the finished image with `podman cp`, not from a
# build RUN step, so the check sees the last writer.
#
# Prints TUNAOS_IMAGE_MACHINE_ID_OK or TUNAOS_IMAGE_MACHINE_ID_FAIL. Exits 1
# on a committed id, and also when podman cannot read the image.

set -euo pipefail

image="${1:?usage: verify-image-machine-id.sh <image>}"

fail() {
	echo "  FAIL: $*" >&2
	echo "TUNAOS_IMAGE_MACHINE_ID_FAIL image=${image}" >&2
	exit 1
}

tmp="$(mktemp -d)"
ctr=""
cleanup() {
	if [[ -n "$ctr" ]]; then
		podman rm -f "$ctr" >/dev/null 2>&1 || true
	fi
	rm -rf "$tmp"
}
trap cleanup EXIT

ctr="$(podman create "$image" /bin/true)" || fail "podman create ${image} failed; cannot read the image's machine-id"
[[ -n "$ctr" ]] || fail "podman create ${image} printed no container id"

# copy <path in image> <dest>: 0 when copied, 1 when absent, fail otherwise.
copy() {
	local err
	if err="$(podman cp "${ctr}:$1" "$2" 2>&1)"; then
		return 0
	fi
	# podman 4.9: Error: "/etc/machine-id" could not be found on container …: no such file or directory
	[[ "$err" == *"no such file or directory"* ]] || fail "podman cp ${ctr}:$1: ${err}"
	return 1
}

etc_state=absent
if copy /etc/machine-id "${tmp}/machine-id"; then
	got="$(<"${tmp}/machine-id")"
	case "$got" in
	"") etc_state=empty ;;
	uninitialized) etc_state=uninitialized ;;
	*) fail "${image} ships /etc/machine-id '${got}'; every install would share it. Reset it with build_scripts/checks/pristine-machine-id.sh as the last layer" ;;
	esac
fi

# podman cp resolves a symlink and copies its target, so Debian's link to
# /etc/machine-id arrives with the content checked above. Judge the content.
dbus_state=absent
if copy /var/lib/dbus/machine-id "${tmp}/dbus-machine-id"; then
	got="$(<"${tmp}/dbus-machine-id")"
	case "$got" in
	"" | uninitialized) dbus_state=pristine ;;
	*) fail "${image} ships /var/lib/dbus/machine-id '${got}'; remove it with build_scripts/checks/pristine-machine-id.sh" ;;
	esac
fi

echo "TUNAOS_IMAGE_MACHINE_ID_OK image=${image} etc_machine_id=${etc_state} dbus_machine_id=${dbus_state}"
