#!/usr/bin/env bash
# asahi-bootbin-sync — keep <ESP>/m1n1/boot.bin current on bootc/ostree systems.
#
# On dnf systems RPM %posttrans triggers run update-m1n1 when m1n1/U-Boot/DTBs
# change. bootc deploys never run package scriptlets on the machine, so nothing
# regenerates boot.bin after `bootc upgrade` — new kernels' DTBs and m1n1 fixes
# silently never reach the boot chain. This unit closes that gap:
# compare a content stamp of the deployed boot components against the one
# recorded on the ESP; when stale, back up boot.bin and run update-m1n1.
#
# Safe-by-design: never touches m1n1 stage 1 (Apple-signed, installer-owned);
# always keeps boot.bin.bak; no-ops on non-Apple hardware and when up to date.
set -euo pipefail

# Set by the tests only: every path below is looked up under this root.
root="${BOOTBIN_SYNC_ROOT:-}"

# Only Apple Silicon (Asahi) machines have this DT compatible.
grep -q "apple," "$root"/proc/device-tree/compatible 2>/dev/null || exit 0

ESP=""
for c in "$root/boot/efi" "$root/efi" "$root/boot"; do
	[ -d "$c/m1n1" ] && ESP="$c" && break
done
[ -n "$ESP" ] || {
	echo "asahi-bootbin-sync: no ESP with m1n1/ found; skipping"
	exit 0
}

# Content stamp over everything update-m1n1 would concatenate.
m1n1_bin=""
for c in "$root"/usr/lib64/m1n1/m1n1.bin "$root"/usr/lib/m1n1/m1n1.bin "$root"/usr/lib/asahi-boot/m1n1.bin; do
	[ -f "$c" ] && m1n1_bin="$c" && break
done
uboot_bin=""
for c in "$root"/usr/share/uboot/apple_m1/u-boot-nodtb.bin "$root"/usr/lib/u-boot-asahi/u-boot-nodtb.bin "$root"/usr/lib/u-boot/apple_m1/u-boot-nodtb.bin "$root"/usr/lib/asahi-boot/u-boot-nodtb.bin "$root"/usr/lib/asahi-boot/u-boot.bin; do
	[ -f "$c" ] && uboot_bin="$c" && break
done
kver=$(find "$root/usr/lib/modules" -mindepth 1 -maxdepth 1 -printf '%f\n' | sort -V | tail -1)
[ -n "$m1n1_bin" ] && [ -n "$uboot_bin" ] || {
	echo "asahi-bootbin-sync: m1n1/u-boot payloads not in image; skipping"
	exit 0
}

# The device trees update-m1n1 gets. Only files that exist: it fails on a glob
# that matches nothing.
dtb_dir="$root/usr/lib/modules/$kver/dtb/apple"
shopt -s nullglob
dtbs=("$dtb_dir"/t6*.dtb "$dtb_dir"/t81*.dtb)
shopt -u nullglob
[ "${#dtbs[@]}" -gt 0 ] || {
	echo "asahi-bootbin-sync: no t6*/t81* device trees in $dtb_dir; boot.bin not touched" >&2
	exit 1
}

stamp=$(cat "$m1n1_bin" "$uboot_bin" "${dtbs[@]}" | sha256sum | cut -d' ' -f1)
stamp_file="$ESP/m1n1/.bootbin.sha256"
boot_bin="$ESP/m1n1/boot.bin"

if [ -f "$stamp_file" ] && [ "$(cat "$stamp_file")" = "$stamp" ]; then
	exit 0
fi

# update-m1n1 exits 0 without writing boot.bin when its config disables it or
# names another TARGET. Say so, and leave no stamp: the setting may be removed.
for conf in "$root/etc/sysconfig/update-m1n1" "$root/etc/default/update-m1n1"; do
	[ -f "$conf" ] || continue
	reason=$(
		set +eu
		# shellcheck disable=SC1090
		. "$conf" >/dev/null 2>&1
		if [ -n "$M1N1_UPDATE_DISABLED" ]; then
			echo M1N1_UPDATE_DISABLED
		elif [ -n "$TARGET" ] && [ "$TARGET" != "$boot_bin" ]; then
			echo TARGET
		fi
	)
	[ -z "$reason" ] || {
		echo "asahi-bootbin-sync: $conf sets $reason; boot.bin not updated"
		exit 0
	}
done

# Flush the copy before the rename: on FAT the rename can reach the disk before
# the data does, and a power cut would then leave a short file.
copy_synced() {
	if cp -f "$1" "$2.tmp" && sync "$2.tmp" && mv -f "$2.tmp" "$2"; then
		sync -f "$ESP"
	else
		rm -f "$2.tmp"
		return 1
	fi
}

sha() { sha256sum <"$1" | cut -d' ' -f1; }

# boot.bin starts with m1n1 and then the device trees.
was_built() {
	local size
	size=$(cat "$m1n1_bin" "${dtbs[@]}" | wc -c)
	[ "$(head -c "$size" "$boot_bin" | sha256sum)" = "$(cat "$m1n1_bin" "${dtbs[@]}" | sha256sum)" ]
}

fail() {
	echo "asahi-bootbin-sync: $1" >&2
	# The partial output of update-m1n1 can fill the ESP.
	rm -f "$boot_bin.new"
	# An intact boot.bin is not rewritten.
	if [ -f "$boot_bin.bak" ] && ! { [ -f "$boot_bin" ] && [ "$(sha "$boot_bin")" = "$(sha "$boot_bin.bak")" ]; }; then
		echo "asahi-bootbin-sync: restoring backup" >&2
		copy_synced "$boot_bin.bak" "$boot_bin" ||
			echo "asahi-bootbin-sync: RESTORE FAILED; copy m1n1/boot.bin.bak to m1n1/boot.bin before you reboot" >&2
	fi
	exit 1
}

echo "asahi-bootbin-sync: boot components changed; regenerating boot.bin"
if [ -f "$boot_bin" ]; then
	copy_synced "$boot_bin" "$boot_bin.bak" || {
		echo "asahi-bootbin-sync: cannot back up boot.bin; boot.bin not touched" >&2
		exit 1
	}
fi
# The packaged configs point DTBS at /boot/dtb; install-bootbin-sync.sh lets
# BOOTBIN_SYNC_DTBS replace that.
export DTBS="${dtbs[*]}"
export BOOTBIN_SYNC_DTBS="$DTBS"

# update-m1n1 takes the output FILE as its argument, not a directory (#6132).
update-m1n1 "$boot_bin" || fail "update-m1n1 FAILED"
# Exit 0 does not prove that this file was written.
was_built || fail "update-m1n1 did not build $boot_bin from this image"

sync -f "$ESP" # boot.bin reaches the disk before the stamp does
echo "$stamp" >"$stamp_file"
sync -f "$ESP"
echo "asahi-bootbin-sync: boot.bin updated (backup at m1n1/boot.bin.bak)"
