#!/usr/bin/env bash
# Add the medium-only live boot entry to an installed disk (tunaOS#4907, #4913).
#
# Usage (CI, root): installer-medium/add-live-entry.sh CELL ROOT ESP [--dry-run]
#
# ROOT is the mounted root filesystem, ESP the mounted ESP. GRUB cells get a
# BLS live entry (ro tunaos.live, the GRUB default) plus a live kernel and
# initrd copied onto the ESP, so a CD boot that cannot see /boot still finds
# them. systemd-boot cells get a Type #1 live entry with a live-only initrd
# (setup-root-conf.toml cpio, Dakota's pattern) and the loader default.
# With --dry-run, print each file operation and exit 0.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "${HERE}/.." && pwd)"
CELL="${1:?usage: add-live-entry.sh CELL ROOT ESP [--dry-run]}"
MNT="${2:?usage: add-live-entry.sh CELL ROOT ESP [--dry-run]}"
ESP="${3:?usage: add-live-entry.sh CELL ROOT ESP [--dry-run]}"
DRY_RUN="${4:-}"
LIVE_ID=medium-live

row() {
	python3 -c 'import importlib.util,sys
from pathlib import Path
root = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("c", root / "scripts/lib/tunaos_config.py")
c = importlib.util.module_from_spec(spec); spec.loader.exec_module(c)
medium = c.installer_medium_policy()
cell = medium.cell(c.load(root / "tunaos.toml"), sys.argv[2])
print(cell[sys.argv[3]])' "${ROOT}" "${CELL}" "$1"
}

BOOTLOADER="$(row bootloader)"
ENTRY_TOOL="${HERE}/live-entry.py"

say() {
	echo "live-entry: $*"
}

# Kernel arguments of the live entry only, after `ro tunaos.live`. The
# installed system does not get them.
#
# SELinux stays enforcing in the live session. Two faults made the live boot
# of albacore:gnome fail with "cannot open shared object file: Permission
# denied" (runs 45582312346, 45709421932): the tmpfs upper layer of the live
# root had no labels (medium-live-root.service now relabels it), and the
# medium-only sysext had none, so the merged /usr/lib64 was unlabeled_t
# (sysext/selinux-pseudo.sh). With both fixed, enforcing=1 reached the
# installer, the install and the done page from USB and CD (run 45735319352).
#
# MEDIUM_LIVE_KARGS adds arguments for a diagnosis run: the pull request lane
# of image-installer.yml sets a serial console there, so the boot log of a
# guest that never reaches sshd is in the evidence.
LIVE_KARGS=()
# A live session with no locale runs as C.UTF-8, and then gnome-setup selects
# the first keyboard of its list, Dari (run 45651057509, tunaOS#5010). Only
# where the image has the locale: the kernel argument is for the live entry,
# the installed system takes what the person chooses.
for locale in "${MNT}"/ostree/deploy/*/deploy/*/usr/lib/locale "${MNT}"/state/deploy/*/usr/lib/locale; do
	if [[ -d "${locale}/en_US.utf8" ]] || grep -qsa 'en_US.utf8' "${locale}/locale-archive"; then
		LIVE_KARGS+=(locale.LANG=en_US.UTF-8)
		break
	fi
done
read -r -a extra_kargs <<<"${MEDIUM_LIVE_KARGS:-}"
LIVE_KARGS+=("${extra_kargs[@]}")

if [[ "${BOOTLOADER}" = "grub" ]]; then
	mapfile -t entries < <(find "${MNT}/boot/loader/entries/" -maxdepth 1 -name '*.conf' ! -name "${LIVE_ID}.conf" 2>/dev/null || true)
	if [[ "${DRY_RUN}" = "--dry-run" ]]; then
		say "grub: live-entry ${entries[0]:-<entry>} ${MNT}/boot/loader/entries/${LIVE_ID}.conf"
		say "grub: copy <kernel>+<initrd> to ${ESP}/EFI/tunaos-live/"
		say "grub: ventoy-config ${ESP}/EFI/tunaos-live/ventoy.cfg"
		say "grub: grubenv ${MNT}/boot/grub2/grubenv saved_entry=${LIVE_ID}"
		exit 0
	fi
	[[ ${#entries[@]} -eq 1 ]] || {
		echo "live-entry: expected one deployment entry, found ${#entries[@]}" >&2
		exit 1
	}
	python3 "${ENTRY_TOOL}" live-entry "${entries[0]}" "${MNT}/boot/loader/entries/${LIVE_ID}.conf" "${LIVE_KARGS[@]}"
	read -r kernel _ < <(
		python3 - "${entries[0]}" <<'PY'
import sys
for line in open(sys.argv[1]):
    key, _, value = line.partition(" ")
    if key == "linux":
        print(value.strip())
        break
PY
	)
	read -r -a initrds < <(
		python3 - "${entries[0]}" <<'PY'
import sys
print(" ".join(line.split(None, 1)[1].strip() for line in open(sys.argv[1]) if line.startswith("initrd")))
PY
	)
	mkdir -p "${ESP}/EFI/tunaos-live"
	cp -a "${MNT}/boot/${kernel#/boot/}" "${ESP}/EFI/tunaos-live/vmlinuz"
	: >"${ESP}/EFI/tunaos-live/initramfs.img"
	for initrd in "${initrds[@]}"; do
		cat "${MNT}/boot/${initrd#/boot/}" >>"${ESP}/EFI/tunaos-live/initramfs.img"
	done
	# Ventoy's GRUB2 mode runs its own GRUB, which reads this through
	# repart/iso-grub-stub.py and starts the two copies above (tunaOS#5908).
	python3 "${ENTRY_TOOL}" ventoy-config "${MNT}/boot/loader/entries/${LIVE_ID}.conf" \
		"${ESP}/EFI/tunaos-live/ventoy.cfg" "${MNT}/boot/grub2/grubenv"
	# A CD boot reads this payload off the ESP: fail now if it does not fit,
	# instead of shipping a medium that boots from USB only.
	avail="$(df --output=avail -B1 "${ESP}" | tail -n +2 | tr -d ' ')"
	[[ "${avail}" -ge 104857600 ]] || {
		echo "live-entry: only ${avail} bytes free on the ESP" >&2
		exit 1
	}
	# A CD boot reaches this menu through repart/iso-grub-stub.py. The kernel
	# and initrd on the ESP stay for firmware that shows GRUB the El Torito
	# image only.
	# live-entry.py takes IN OUT, then the arguments. The first real build
	# passed the entry id as OUT and stopped with "cat: /tmp/medium-grubenv:
	# No such file or directory" (run 45551665028).
	scratch="$(mktemp)"
	python3 "${ENTRY_TOOL}" grubenv "${MNT}/boot/grub2/grubenv" "${scratch}" "${LIVE_ID}"
	cat "${scratch}" >"${MNT}/boot/grub2/grubenv"
	rm -f "${scratch}"
	# The static grub.cfg of bootupd never reads saved_entry: it starts the
	# first entry, and blscfg puts the deployment entry first. The first
	# boot that showed the menu had "*Albacore (ostree:0)" selected and
	# started the deployment, not the live entry (run 45574919609, serial
	# log of the USB lane). That grub.cfg sources $prefix/custom.cfg after
	# blscfg (configs.d/41_custom.cfg), so the default goes there. On the
	# installed copy the live entry is gone, the id matches nothing, and
	# GRUB starts the first entry again.
	custom="${MNT}/boot/grub2/custom.cfg"
	if ! grep -qs '^# tunaos-medium: default' "${custom}"; then
		printf '%s\n' "# tunaos-medium: default to the live entry while it exists (add-live-entry.sh)" \
			"set default=\"${LIVE_ID}\"" >>"${custom}"
	fi
else
	mapfile -t entries < <(find "${ESP}/loader/entries/" -maxdepth 1 -name '*.conf' ! -name "${LIVE_ID}.conf" 2>/dev/null || true)
	if [[ "${DRY_RUN}" = "--dry-run" ]]; then
		say "systemd-boot: live-entry ${entries[0]:-<entry>} (Type#1 + live initrd, or UKI + live addon)"
		say "systemd-boot: loader.conf default=${LIVE_ID}.conf timeout=5"
		exit 0
	fi
	[[ ${#entries[@]} -eq 1 ]] || {
		echo "live-entry: expected one deployment entry, found ${#entries[@]}" >&2
		exit 1
	}
	# bootc's systemd-boot entries name no root: the initrd finds it through
	# systemd-gpt-auto-generator and the LoaderDevicePartUUID variable. A CD
	# boot starts systemd-boot from the El Torito image, so the firmware path
	# has no GPT partition and that variable is unset. Nothing then mounted
	# /sysroot, and switch-root stopped with "os-release file is missing"
	# (gurnard:pantheon run 45897897992). The live entry names the root
	# file system by UUID, as a GRUB entry does: the UUID survives the
	# CopyBlocks= of build-hybrid.sh, a PARTUUID does not (--seed=random).
	# The wait for that device also keeps udev up until medium-sr0 has
	# attached the disc. MEDIUM_ROOT_UUID replaces the lookup in tests.
	if ! grep -Eq '^options(.* )?root=' "${entries[0]}"; then
		root_uuid="${MEDIUM_ROOT_UUID:-$(findmnt -n -o UUID --mountpoint "${MNT}" 2>/dev/null || true)}"
		[[ -n "${root_uuid}" ]] || {
			echo "live-entry: no file system UUID for the root at ${MNT}" >&2
			exit 1
		}
		LIVE_KARGS=("root=UUID=${root_uuid}" "${LIVE_KARGS[@]}")
	fi
	# bootc names a UKI with the `uki` key when the image's systemd is 258 or
	# later, else with `efi` (bootc parsers/bls_config.rs EFIKey). Icefish's
	# entry has `uki`, and the Type #1 path below stopped with "entry has no
	# options line" (icefish:gnome, run 46968777722). The live entry keeps the
	# key of the image's entry.
	if grep -Eq '^(efi|uki) ' "${entries[0]}" && ! grep -q '^linux ' "${entries[0]}"; then
		read -r uki_key uki < <(grep -E '^(efi|uki) ' "${entries[0]}" | head -1)
		# systemd-stub reads the addons of a UKI from the directory named after
		# it with ".extra.d" appended (systemd src/boot/util.c get_extra_dir).
		mkdir -p "${ESP}/EFI/Linux/medium-live/boot.efi.extra.d"
		cp -a "${ESP}/${uki#/}" "${ESP}/EFI/Linux/medium-live/boot.efi"
		# A sealed UKI keeps its command line inside the UKI, with
		# composefs.digest= on it: bootc's composefs UKI entry has title, efi,
		# sort-key and version, and no options line (bootc 1.17.5
		# write_systemd_uki_config). An options line in the live entry would
		# replace that line when Secure Boot is off, and the root would not
		# mount. So such an entry gets its live kernel arguments in the addon,
		# which systemd-stub appends to the UKI's own line, and no options
		# line (tunaOS#5291, Icefish).
		if grep -q '^options' "${entries[0]}"; then
			addon_kargs=""
		else
			addon_kargs="${LIVE_KARGS[*]}"
		fi
		MEDIUM_LIVE_ADDON_KARGS="${addon_kargs}" \
			"${HERE}/build-live-addon.sh" "${ESP}/EFI/Linux/medium-live/boot.efi.extra.d/live.addon.efi"
		python3 - "${entries[0]}" "${ESP}/loader/entries/${LIVE_ID}.conf" "${uki_key}" "${LIVE_KARGS[@]}" <<'PY'
import sys
from pathlib import Path
lines = Path(sys.argv[1]).read_text().splitlines()
options = next((line for line in lines if line.startswith("options")), None)
entry = f"title TunaOS Live (try or install)\n{sys.argv[3]} /EFI/Linux/medium-live/boot.efi\n"
if options is not None:
    args = [a for a in options.split()[1:] if a not in ("rw", "ro", "tunaos.live")]
    entry += "options " + " ".join(args + ["ro", "tunaos.live"] + sys.argv[4:]) + "\n"
Path(sys.argv[2]).write_text(entry)
PY
	else
		live_cpio="${ESP}/EFI/Linux/medium-live/live.initrd"
		mkdir -p "$(dirname "${live_cpio}")"
		mkdir -p "${MNT}/tmp/medium-cpio/usr/lib/composefs"
		# Not on a btrfs seed medium (tunaOS#6497): its root is writable through
		# the zram sprout. With this file /etc and /var of the live session are
		# in a tmpfs, and the move to the disk would not carry them. Without it
		# they are the directories of the deployment, as on the installed disk.
		[[ "${MEDIUM_BTRFS_SEED:-0}" = 1 ]] ||
			cp -a "${HERE}/live/setup-root-conf.toml" "${MNT}/tmp/medium-cpio/usr/lib/composefs/setup-root-conf.toml"
		# The loop attach of a CD boot (medium-sr0, tunaOS#4913). The module
		# is in the initramfs that Containerfile.live builds on a dracut
		# image. An image with no dracut keeps its own initramfs, and a
		# BuildStream sibling is one: the initrd of Brussels has losetup,
		# udevadm and bash, no medium-sr0, and the CD stopped there with
		# "Timed out waiting for device /dev/disk/by-uuid/..." (run
		# 45923277131). On a dracut initramfs the same files replace
		# themselves. Secure Boot reads no initrd: shim checks systemd-boot
		# and the kernel.
		sr0="${HERE}/live/usr/lib/dracut/modules.d/90medium-sr0"
		install -D -m 0755 "${sr0}/medium-sr0.sh" "${MNT}/tmp/medium-cpio/usr/libexec/medium-sr0.sh"
		install -D -m 0644 "${sr0}/medium-sr0@.service" "${MNT}/tmp/medium-cpio/usr/lib/systemd/system/medium-sr0@.service"
		install -D -m 0644 "${sr0}/61-medium-sr0.rules" "${MNT}/tmp/medium-cpio/usr/lib/udev/rules.d/61-medium-sr0.rules"
		# The same for the ISO on a Ventoy disk (medium-exfat, tunaOS#5908).
		install -D -m 0755 "${sr0}/medium-exfat.sh" "${MNT}/tmp/medium-cpio/usr/libexec/medium-exfat.sh"
		install -D -m 0644 "${sr0}/medium-exfat@.service" "${MNT}/tmp/medium-cpio/usr/lib/systemd/system/medium-exfat@.service"
		install -D -m 0644 "${sr0}/61-medium-exfat.rules" "${MNT}/tmp/medium-cpio/usr/lib/udev/rules.d/61-medium-exfat.rules"
		# The image's initrd can lack the exFAT module. Add it, with the module
		# index that names it, from the live image: the mounted root is a
		# composefs sysroot, which has no /usr (as secure-boot/distro-files.sh).
		image="${MEDIUM_LIVE_TAG:-medium-live-${CELL%%:*}-${CELL##*:}}"
		image_root="$(podman image mount "${image}")"
		[[ -n "${image_root}" && -d "${image_root}" ]] || {
			echo "live-entry: cannot mount ${image}" >&2
			exit 1
		}
		exfat=0
		for mods in "${image_root}"/usr/lib/modules/*; do
			[[ -d "${mods}/kernel/fs/exfat" ]] || continue
			dest="${MNT}/tmp/medium-cpio/usr/lib/modules/${mods##*/}"
			mkdir -p "${dest}/kernel/fs"
			cp -a "${mods}/kernel/fs/exfat" "${dest}/kernel/fs/"
			cp -a "${mods}"/modules.* "${dest}/"
			exfat=1
		done
		podman image unmount "${image}" >/dev/null
		((exfat)) || say "no exFAT module in ${image}: a Ventoy boot needs it in the kernel or the image's initrd"
		# Compressed, so the kernel finds it wherever it starts. systemd-boot
		# joins the initrds of an entry with no padding, and the kernel reads
		# a plain cpio only at a 4-byte boundary after a compressed archive.
		# The plain one followed the image's initrd at an odd offset: "Initramfs
		# unpacking failed: invalid magic at start of compressed archive" (run
		# 45897897992), so the live setup-root-conf.toml never applied.
		(cd "${MNT}/tmp/medium-cpio" && find usr | cpio -o -H newc -R 0:0 --quiet | gzip -9n >"${live_cpio}")
		rm -rf "${MNT}/tmp/medium-cpio"
		python3 "${ENTRY_TOOL}" live-entry "${entries[0]}" "${ESP}/loader/entries/${LIVE_ID}.conf" "${LIVE_KARGS[@]}"
		# The entry names the file by its path on the ESP, not by the path of
		# the build mount. It goes after the last initrd of the image: a later
		# cpio wins, and the live one must replace setup-root-conf.toml.
		python3 - "${ESP}/loader/entries/${LIVE_ID}.conf" "/${live_cpio#"${ESP%/}"/}" <<'PY'
import sys
from pathlib import Path
path = Path(sys.argv[1])
lines = path.read_text().splitlines()
initrds = [i for i, line in enumerate(lines) if line.startswith("initrd")]
at = initrds[-1] + 1 if initrds else len(lines)
lines.insert(at, f"initrd {sys.argv[2]}")
path.write_text("\n".join(lines) + "\n")
PY
	fi
	scratch="$(mktemp)"
	python3 "${ENTRY_TOOL}" loader-conf "${ESP}/loader/loader.conf" "${scratch}" "${LIVE_ID}.conf" 5
	cat "${scratch}" >"${ESP}/loader/loader.conf"
	rm -f "${scratch}"
fi
say "${BOOTLOADER}: live entry ${LIVE_ID} ready"
