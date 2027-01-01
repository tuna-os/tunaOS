#!/usr/bin/env bash
# x13s-test-disk.sh <disk> <image> — install bonito:gnome-x13s on an external
# USB disk for the hardware test (docs/X13S-TEST-PLAN.md).
#
# It ERASES <disk>. It accepts only a whole disk that is connected by USB and has
# nothing mounted, so it cannot write the laptop's internal disk. It changes no
# firmware boot entry (--generic-image). Run as root on an arm64 Linux system
# that has podman, for example the X13s itself.
set -euo pipefail

disk="${1:?usage: x13s-test-disk.sh <disk, for example /dev/sda> <image>}"
image="${2:?usage: x13s-test-disk.sh <disk> <image>}"
die() {
	echo "ERROR: $*" >&2
	exit 1
}

[[ "$(uname -m)" == aarch64 ]] || die "this needs an arm64 computer, such as the X13s"
[[ "${EUID}" -eq 0 || -n "${X13S_TEST_ALLOW_USER:-}" ]] || die "run this with sudo"
command -v podman >/dev/null || die "podman is not installed"
disk="$(readlink -e "$disk")" || die "no such disk"
# Everything that makes the disk safe to erase. Run again just before the write:
# the download is long, and a disk can be mounted or swapped in that time.
check_disk() {
	[[ "$(lsblk -dno TYPE "$disk")" == disk ]] || die "$disk is not a whole disk"
	[[ "$(lsblk -dno TRAN "$disk")" == usb ]] || die "$disk is not a USB disk; refusing to erase it"
	# grep -q would close the pipe early; collect the mount points first.
	local mounted size
	mounted="$(lsblk -nro MOUNTPOINTS "$disk" | sed '/^$/d')"
	[[ -z "$mounted" ]] || die "$disk is in use (${mounted//$'\n'/, }); unmount it first"
	size="$(lsblk -bdno SIZE "$disk")"
	((size >= 30000000000)) || die "$disk is smaller than 30 GB"
}
identity() { lsblk -dno MAJ:MIN,SIZE,SERIAL,WWN "$disk"; }

check_disk
approved="$(identity)"
podman pull --platform linux/arm64 "$image"
echo "Image digest: $(podman image inspect --format '{{.Digest}}' "$image")"

check_disk
lsblk -o NAME,SIZE,MODEL,TRAN,LABEL "$disk"
read -r -p "Everything on $disk will be erased. Type ERASE to go on: " answer
[[ "$answer" == ERASE ]] || die "stopped; the disk was not changed"
check_disk
[[ "$(identity)" == "$approved" ]] || die "$disk is not the same disk as before; the disk was not changed"

podman run --rm --privileged --pid=host --security-opt label=type:unconfined_t \
	-v /dev:/dev -v /var/lib/containers:/var/lib/containers \
	"$image" bootc install to-disk --generic-image --wipe \
	--target-imgref "$image" "$disk"
sync
echo "Done. Restart, press F12 and choose the USB disk."
