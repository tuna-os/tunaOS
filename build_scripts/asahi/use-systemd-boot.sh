#!/usr/bin/env bash
# Make a Fedora Apple Silicon image install with systemd-boot.
#
# The Mac boot chain ends in U-Boot, which keeps no EFI variables, and the Aura
# installer asks bootc for systemd-boot. bootc does that only with the composefs
# backend. A fedora-bootc base ships GRUB and shim as a bootupd payload and no
# systemd-boot, so the installer cannot install such an image.
set -euo pipefail

kver="${1:?usage: use-systemd-boot.sh <kver>}"

dnf -y install systemd-boot-unsigned

# The installers choose GRUB and ostree when they find this payload
# (live-iso/common/src/installer-recipe-backend.sh).
rm -rf /usr/lib/bootupd/updates /usr/lib/efi/grub2 /usr/lib/efi/shim

printf '[composefs]\nenabled = yes\n\n[sysroot]\nreadonly = true\n' >/usr/lib/ostree/prepare-root.conf

[ -f /usr/lib/systemd/boot/efi/systemd-bootaa64.efi ] || {
	echo "ERROR: systemd-boot-unsigned gave no systemd-bootaa64.efi" >&2
	exit 1
}

# What a composefs root needs in the initramfs. Not bootc/dracut-config.sh: it
# also names the host, and an overlay has no image name for that. A driver that
# the kernel has built in has no file, and dracut fails on such a name.
drivers=()
for driver in erofs overlay; do
	if [ -n "$(find "/usr/lib/modules/${kver}" -name "${driver}.ko*" -print -quit)" ]; then
		drivers+=("${driver}")
	fi
done
{
	echo 'add_dracutmodules+=" bootc "'
	[ "${#drivers[@]}" -eq 0 ] || echo "add_drivers+=\" ${drivers[*]} \""
} >/usr/lib/dracut/dracut.conf.d/30-apple-composefs.conf
