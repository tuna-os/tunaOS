#!/bin/sh
# Loop-attach the ISO of this medium where it is a file or a mapped device, as
# in Ventoy's ISO mode (tunaOS#5908). Ventoy shows the ISO to the firmware as a
# disc, so GRUB starts the live entry, but Linux gets no such disc and the root
# never showed up (run 51750266554).
# Run by medium-exfat@.service in the initrd, one instance for each exFAT
# partition and for Ventoy's mapped device.
#
# An ISO stays attached only when one of its partitions is the root that the
# kernel command line names. The disk that holds it is mounted read-only and
# stays mounted: the loop device reads the file from it.
name="${1:?usage: medium-exfat.sh sdXN}"
dev="${MEDIUM_DEV:-/dev}"
run="${MEDIUM_RUN:-/run/medium-live}"

# Builtins read and match: the initrd of a GNOME OS image lacks tools (no dd).
root=""
read -r cmdline <"${MEDIUM_CMDLINE:-/proc/cmdline}"
set -f
for arg in $cmdline; do
	case "$arg" in
	root=UUID=*)
		key=ID_FS_UUID
		id="${arg#root=UUID=}"
		root="$dev/disk/by-uuid/$id"
		;;
	root=PARTUUID=*)
		key=ID_PART_ENTRY_UUID
		id="${arg#root=PARTUUID=}"
		root="$dev/disk/by-partuuid/$id"
		;;
	esac
done
set +f
[ -n "$root" ] || exit 0

# A USB (dd) boot has the root from the kernel, a CD boot from medium-sr0.
# Give both the time to show it before any disk is touched.
waited=0
while [ "$waited" -lt 15 ]; do
	[ ! -e "$root" ] || exit 0
	sleep 1
	waited=$((waited + 1))
done

# attach SOURCE: keep it on a loop device only when it holds the root.
attach() {
	loop="$(losetup --read-only --partscan --sector-size 512 --find --show "$1")" || return 1
	udevadm settle
	for part in "$dev/${loop##*/}p"*; do
		[ -e "$part" ] || continue
		# The newlines around both make this a match of a whole line.
		case "
$(udevadm info --query=property --name="$part")
" in *"
$key=$id
"*)
			echo "medium-exfat: the root is in $1, attached as $loop"
			return 0
			;;
		esac
	done
	losetup --detach "$loop"
	return 1
}

# udev starts an instance for each exFAT partition and for the mapped device.
# One searches at a time, and none after the root appeared: a medium that is
# attached twice has every UUID twice. A noclobber redirection is the lock: not
# every initrd has flock, and uutils mkdir lets two processes make one directory.
mkdir -p "$run" || exit 1
until (set -C && : >"$run/lock") 2>/dev/null; do
	[ ! -e "$root" ] || exit 0
	sleep 1
done
trap 'rm -f "$run/lock"' EXIT
trap 'exit 1' HUP INT TERM
[ ! -e "$root" ] || exit 0

if [ -e "$dev/mapper/ventoy" ] && attach "$dev/mapper/ventoy"; then
	exit 0
fi
# A mapped device holds no exFAT file system of its own.
case "$name" in dm-*) exit 0 ;; esac

mnt="$run/exfat/$name"
mkdir -p "$mnt"
mount -t exfat -o ro "$dev/$name" "$mnt" || exit 1
# No find: not every initrd has it. Ventoy allows folders; look two deep.
for iso in "$mnt"/*.[iI][sS][oO] "$mnt"/*/*.[iI][sS][oO] "$mnt"/*/*/*.[iI][sS][oO]; do
	[ -f "$iso" ] || continue
	[ ! -e "$root" ] || break
	! attach "$iso" || exit 0
done
umount "$mnt"
