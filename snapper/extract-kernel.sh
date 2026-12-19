#!/bin/bash
# extract-kernel.sh KERNEL_SNAP_DIR OUT
#
# Lays the pc-kernel snap out the way bootc reads a kernel:
#   OUT/usr/lib/modules/<kver>/{vmlinuz,initramfs.img,<modules>}
#   OUT/usr/lib/firmware/
# The snap's own initrd (snap-bootstrap) is not used: it mounts a Core seed
# partition this disk does not have. The initramfs here is dracut with the
# bootc module, built for the snap's kernel version.
set -euxo pipefail
SNAP="$1"
OUT="$2"

ls -la "$SNAP"
KVER="$(ls "$SNAP/modules" | head -1)"
[ -n "$KVER" ] || {
	echo "no modules/<kver> in the kernel snap" >&2
	exit 1
}
echo "kernel version: $KVER"

mkdir -p "$OUT/usr/lib/modules" "$OUT/usr/lib/firmware"
cp -a "$SNAP/modules/$KVER" "$OUT/usr/lib/modules/"
if [ -d "$SNAP/firmware" ]; then
	cp -a "$SNAP/firmware/." "$OUT/usr/lib/firmware/"
fi

# vmlinuz: kernel.img on older snaps; on UC20+ the kernel is inside the UKI
# kernel.efi, in its .linux section.
dst="$OUT/usr/lib/modules/$KVER/vmlinuz"
if [ -f "$SNAP/kernel.img" ]; then
	cp "$SNAP/kernel.img" "$dst"
elif [ -f "$SNAP/kernel.efi" ]; then
	objdump -h "$SNAP/kernel.efi" | grep -E '\.(linux|initrd|cmdline|osrel|uname)' || true
	objcopy -O binary --only-section=.linux "$SNAP/kernel.efi" "$dst"
else
	echo "no kernel.img or kernel.efi in the kernel snap" >&2
	exit 1
fi
file "$dst" 2>/dev/null || true
ls -la "$dst"
[ -s "$dst" ]

# dracut reads modules and firmware from the build root.
ls -ld /lib /lib/modules /usr/lib/modules 2>&1 || true
for m in /usr/lib/modules /lib/modules; do
	mkdir -p "$m"
	[ -e "$m/$KVER" ] || cp -a "$OUT/usr/lib/modules/$KVER" "$m/"
done
cp -an "$OUT/usr/lib/firmware/." /usr/lib/firmware/ 2>/dev/null || true
depmod -a "$KVER"
for m in erofs overlay ext4 virtio_blk virtio_pci virtio_gpu; do
	modinfo -k "$KVER" -F filename "$m" 2>/dev/null || echo "$m: built in or absent"
done
grep -E 'CONFIG_EROFS_FS(_BACKED_BY_FILE)?=|CONFIG_OVERLAY_FS=|CONFIG_SECURITY_APPARMOR=|CONFIG_LSM=' \
	"$SNAP"/config-* 2>/dev/null || true

mkdir -p /var/tmp
# crypt, systemd-cryptsetup and tpm2-tss: an installed Snapper has a LUKS root
# sealed to the TPM (#5593). Without them the initramfs had no
# systemd-cryptsetup, no token plugin and no libtss2, and could not open it.
# The tools stage (snapper/Containerfile) installs their userspace.
cat >/etc/dracut.conf.d/90-snapper.conf <<'EOF'
reproducible=yes
hostonly=no
compress=zstd
add_dracutmodules+=" bootc crypt systemd-cryptsetup tpm2-tss "
omit_dracutmodules+=" pcsc plymouth "
systemdsystemconfdir=/etc/systemd/system
systemdsystemunitdir=/usr/lib/systemd/system
EOF
drivers=""
for m in erofs overlay ext4 virtio_blk virtio_scsi virtio_pci virtio_gpu; do
	if modinfo -k "$KVER" "$m" >/dev/null 2>&1 && [ "$(modinfo -k "$KVER" -F filename "$m")" != "(builtin)" ]; then
		drivers="$drivers $m"
	fi
done
[ -z "$drivers" ] || echo "add_drivers+=\" $drivers \"" >>/etc/dracut.conf.d/90-snapper.conf
cat /etc/dracut.conf.d/90-snapper.conf

dracut --force --no-hostonly --kver "$KVER" "$OUT/usr/lib/modules/$KVER/initramfs.img"
lsinitrd "$OUT/usr/lib/modules/$KVER/initramfs.img" >/tmp/initrd.list
grep -E 'bootc|initramfs-setup|erofs|overlay|medium' /tmp/initrd.list || true
# The live boot of the installer medium needs these in the initramfs (the same
# checks as installer-medium/Containerfile.live).
for want in medium-live-root.service systemd-volatile-root initrd-root-fs.target.d/10-medium-bootc.conf \
	bootc-root-setup.service.d/10-medium-live.conf medium-sr0; do
	grep -q "$want" /tmp/initrd.list || {
		echo "initramfs lacks $want" >&2
		exit 1
	}
done
# The TPM2 unlock of the installed root: the shared check (token plugin, as for
# every image, #5141), then the systemd-cryptsetup binary and the four
# libtss2 libraries systemd dlopen()s, which no check of a dracut module
# covers (#5354 found an initramfs with the plugin and no esys or rc).
/usr/local/bin/verify-initramfs-tpm2.sh "$OUT/usr/lib/modules/$KVER/initramfs.img"
for want in systemd-cryptsetup libtss2-esys.so.0 libtss2-rc.so.0 libtss2-mu.so.0 libtss2-tcti-device.so.0; do
	grep -q "/$want\b" /tmp/initrd.list || {
		echo "initramfs lacks $want: an installed Snapper could not unlock its TPM2-sealed root (#5593)" >&2
		exit 1
	}
done
ls -la "$OUT/usr/lib/modules/$KVER/"
