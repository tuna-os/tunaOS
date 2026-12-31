#!/usr/bin/env bash
# ostree-layout.sh — lay out the bootc/ostree filesystem every variant needs.
#
# WHY THIS EXISTS
#
# A bootc image has to end up with the same shape whatever built it: a wiped
# /var, a /sysroot, and the seven top-level paths that are really aliases into
# /var. Three Containerfiles spelled that out by hand — Arch once, Debian once,
# Gentoo TWICE (the `system` and `desktop` stages carry byte-identical 25-line
# RUN blocks) — so the same layout was written four times in this repo.
#
# Four copies of a list is four chances to drop an entry, and one had:
#
#                        /root  /home  /opt  /srv  /mnt  /usr/local
#   Containerfile.arch     y      y      y     y     y       y
#   Containerfile.debian   y      y      y     y     y       y
#   Containerfile.gentoo   y      y      y     -     -       -
#
# All three `rm -rf /srv /opt /mnt /usr/local` on the way in. Gentoo never put
# /srv, /mnt or /usr/local back, while still declaring /var/srv, /var/mnt and
# /var/usrlocal in tmpfiles.d — so guppy ships with those three paths simply
# absent and their /var targets orphaned. Nothing about Gentoo makes that
# correct; it is a transcription gap, and it is exactly what a fourth copy of a
# list is for. Sharing the list closes it.
#
# WHAT STAYS IN THE CONTAINERFILE
#
# Anything genuinely per-distro: relocating the package database out of /var
# (dpkg on Debian, portage on Gentoo, both of which must happen BEFORE the wipe
# below), pacman cache removal, Gentoo's /dev pruning. This script is the part
# that is the same everywhere, and it is deliberately not a plugin system.
#
# USAGE
#   ostree-layout.sh
#
# TUNAOS_COMPOSEFS=no writes `enabled = no` in prepare-root.conf, for a
# traditional ostree image (EL10). Default is yes.

set -euo pipefail
printf "::group:: === bootc ostree layout ===\n"

# Prefix for every path this script touches. Empty in a build; the tests point
# it at a fixture tree. Same hook as TUNAOS_SYSROOT in dracut-config.sh.
R="${TUNAOS_SYSROOT:-}"

COMPOSEFS="${TUNAOS_COMPOSEFS:-yes}"
case "$COMPOSEFS" in
yes | no) ;;
*)
	echo "ERROR: TUNAOS_COMPOSEFS must be yes or no, got '${COMPOSEFS}'" >&2
	exit 1
	;;
esac

# The aliases, and where each points. Listed once so nothing can carry a
# partial set. /usr/local is two levels down, hence the extra ../.
declare -a ALIASES=(
	"root:var/roothome"
	"home:var/home"
	"opt:var/opt"
	"srv:var/srv"
	"mnt:var/mnt"
	"usr/local:../var/usrlocal"
)

# ── 1. rescue the kernel image ───────────────────────────────────────────────
# The /boot wipe below is destructive, and on some bases /boot holds the only
# copy of the kernel. bootc and tacklebox both read it from
# /usr/lib/modules/<kver>/vmlinuz and never from /boot, so a base that ships it
# only as /boot/Image loses its kernel here and produces an image that cannot
# boot and cannot be made into an ISO.
#
# Containerfile.debian and Containerfile.gentoo (twice) already copy the kernel
# across by hand just before calling this script, and Gentoo's comment names
# the hazard outright: "Both must happen BEFORE the ostree layout below, which
# deletes /boot". Containerfile.arch does not, because on x86_64 Arch's `linux`
# package owns /usr/lib/modules/<kver>/vmlinuz and there is nothing to rescue.
#
# On aarch64 the base is ghcr.io/tuna-os/archlinuxarm, whose linux-aarch64
# ships the kernel as /boot/Image alone. So marlin's arm64 images went out with
# no kernel at all, and the ISO stopped with
#
#   no kernel found under /usr/lib/modules (looked for modules.dep):
#   7.2.6-1-aarch64-ARCH
#
# which reads as a missing module index but is tacklebox's single error for a
# loop that also requires vmlinuz. Verified against the published image
# (marlin:gnome-linux-arm64, run 35236471968): modules.dep is present, and no
# vmlinuz or Image exists in any of its 65 layers.
#
# This belongs here rather than in a fourth Containerfile, for the reason the
# header of this file gives about the alias list. It is a no-op wherever the
# kernel is already in place, which is every other variant.
rescue_kernel_image() {
	local modules="${R}/usr/lib/modules"
	local dir candidate image="" target=""

	[ -d "${modules}" ] || return 0

	for dir in "${modules}"/*/; do
		if [ -f "${dir}vmlinuz" ]; then
			return 0
		fi
	done

	# Uncompressed only: the aarch64 EFI stub cannot boot /boot/Image.gz.
	for candidate in "${R}"/boot/vmlinuz-* "${R}/boot/vmlinuz" "${R}/boot/Image"; do
		if [ -f "${candidate}" ]; then
			image="${candidate}"
			break
		fi
	done

	# No kernel anywhere is not this script's to diagnose: the toolchain and
	# common images pass through here too and carry none by design.
	[ -n "${image}" ] || return 0

	for dir in "${modules}"/*/; do
		[ -d "${dir}" ] || continue
		if [ -n "${target}" ]; then
			echo "ERROR: ${modules} holds more than one kernel tree and none" >&2
			echo "       carries a vmlinuz, so there is no way to tell which one" >&2
			echo "       ${image#"${R}"} belongs to. Copy it in the Containerfile." >&2
			exit 1
		fi
		target="${dir}"
	done

	[ -n "${target}" ] || return 0

	echo "rescuing ${image#"${R}"} -> ${target#"${R}"}vmlinuz before the /boot wipe"
	cp "${image}" "${target}vmlinuz"
}

rescue_kernel_image

# ── 1b. rescue the device trees ──────────────────────────────────────────────
# Same hazard, for DTBs. Arch Linux ARM's linux-aarch64 ships every device tree
# under /boot/dtbs/<vendor>/*.dtb and nowhere else, so the /boot wipe below
# threw them all away. ostree reads them per kernel from
# /usr/lib/modules/<kver>/dtb (deployed as the entry's `fdtdir`), the location
# Fedora's kernel-core already uses and the one hardware-profile.sh takes a
# profile's DTB from. Moved, not copied: /boot is about to go anyway.
#
# A no-op where /boot/dtbs is absent or empty (x86_64, and every base whose
# kernel package already installs into the module tree).
rescue_device_trees() {
	local modules="${R}/usr/lib/modules"
	local dtbs="${R}/boot/dtbs"
	local dir target=""

	[ -d "${dtbs}" ] && [ -n "$(ls -A "${dtbs}")" ] || return 0
	[ -d "${modules}" ] || return 0

	for dir in "${modules}"/*/; do
		[ -d "${dir}" ] || continue
		if [ -n "${target}" ]; then
			echo "ERROR: ${modules} holds more than one kernel tree, so there is" >&2
			echo "       no way to tell which one /boot/dtbs belongs to." >&2
			exit 1
		fi
		target="${dir}"
	done

	[ -n "${target}" ] || return 0
	if [ -e "${target}dtb" ]; then
		echo "ERROR: both /boot/dtbs and ${target#"${R}"}dtb exist; refusing to merge them" >&2
		exit 1
	fi

	echo "moving /boot/dtbs -> ${target#"${R}"}dtb before the /boot wipe"
	mv "${dtbs}" "${target}dtb"
}

rescue_device_trees

# ── 1c. no /usr/etc ──────────────────────────────────────────────────────────
# /usr/etc is where ostree keeps the image's default /etc, and `bootc container
# lint` fails a container that ships one ("etc-usretc: Found /usr/etc"). Wolfi's
# gawk installs usr/etc/profile.d (wolffish spike, tunaOS#5345). Its content
# belongs in /etc, so merge it there, keeping whatever /etc already has.
if [ -d "${R}/usr/etc" ] && [ ! -L "${R}/usr/etc" ]; then
	echo "merging /usr/etc into /etc: bootc lint refuses /usr/etc in a container"
	mkdir -p "${R}/etc"
	cp -an "${R}/usr/etc/." "${R}/etc/"
	rm -rf "${R}/usr/etc"
fi

# ── 2. clear the aliases and /boot ───────────────────────────────────────────
# These are real directories in the base image; they become symlinks below.
for entry in "${ALIASES[@]}"; do
	rm -rf "${R}/${entry%%:*}"
done
rm -rf "${R}/boot"

# ── 2b. move apk's SBOMs out of /var ─────────────────────────────────────────
# Wolfi packages record their SBOM in /var/lib/db/sbom, which the wipe below
# takes. apk's installed database is in /usr/lib/apk and needs no move
# (tunaOS#5348). Keyed on the directory, so a no-op on every other base.
APK_SBOM="${R}/var/lib/db/sbom"
if [ -d "$APK_SBOM" ] && [ ! -L "$APK_SBOM" ]; then
	mkdir -p "${R}/usr/lib/sysimage/apk-sbom"
	cp -a "${APK_SBOM}/." "${R}/usr/lib/sysimage/apk-sbom/"
fi

# ── 3. wipe /var, but never a mount point ────────────────────────────────────
# /var can hold mount points inherited from overlayfs layers (rpm and dnf state
# on Fedora parents). rm -rf on one fails the layer, so skip anything mounted.
for d in "${R}"/var/* "${R}"/var/.[!.]*; do
	[ -d "$d" ] && ! mountpoint -q "$d" 2>/dev/null && rm -rf "$d" 2>/dev/null || true
done

# ── 4. rebuild the skeleton ──────────────────────────────────────────────────
mkdir -p "${R}/sysroot" "${R}/boot" "${R}/usr/lib/ostree" "${R}/var"

# The /var targets must EXIST at image-build time, not only in tmpfiles.d.
# Package maintainer scripts in later layers probe the aliases with
# `[ ! -d ... ] && mkdir` (Debian's base-files postinst does this to /mnt), and
# mkdir on a dangling symlink fails with EEXIST and takes the layer with it.
#
# /var/tmp specifically: tacklebox rebuilds the live-ISO initramfs against the
# published image, and dracut --tmpdir defaults to /var/tmp — an absent one
# fails the ISO build with "Invalid tmpdir '/var/tmp'".
mkdir -p "${R}/var/tmp" "${R}/var/roothome" "${R}/var/home" \
	"${R}/var/opt" "${R}/var/srv" "${R}/var/mnt" "${R}/var/usrlocal"
chmod 1777 "${R}/var/tmp"
chmod 0700 "${R}/var/roothome"
# fishermand writes `C /home/<user> 0700 <user> <user> - /etc/skel` tmpfiles
# entries for first-boot home creation. Minimal bases (Wolfi) omit /etc/skel,
# which makes systemd-tmpfiles ignore `C` with ENOENT and breaks login
# (wolffish:kde in run 48900317732: sddm-helper exited with 3).
mkdir -p "${R}/etc/skel"

# ── 5. the aliases ───────────────────────────────────────────────────────────
ln -sfnT sysroot/ostree "${R}/ostree"
for entry in "${ALIASES[@]}"; do
	link="${entry%%:*}"
	target="${entry#*:}"
	mkdir -p "$(dirname "${R}/${link}")"
	ln -sfnT "$target" "${R}/${link}"
done

# New accounts must land in /var/home, not the /home symlink's notional path.
# Only Debian and Gentoo shipped this line; the file is absent on some bases,
# so it is conditional rather than assumed.
if [[ -f "${R}/etc/default/useradd" ]]; then
	sed -i 's|^HOME=.*|HOME=/var/home|' "${R}/etc/default/useradd"
fi

# root's login shell must be in the image. wolfi-baselayout gives root
# /bin/ash (busybox), and an image without busybox let root log in and then
# closed the session at once ("ROOT LOGIN ON tty1", then "session closed",
# wolffish spike, tunaOS#5345). Point it at a shell the image has.
if [[ -f "${R}/etc/passwd" ]]; then
	root_shell="$(awk -F: '$1 == "root" { print $7 }' "${R}/etc/passwd")"
	if [[ -n "$root_shell" && ! -x "${R}${root_shell}" ]]; then
		for shell in /usr/bin/bash /bin/bash /bin/sh; do
			if [[ -x "${R}${shell}" ]]; then
				echo "root's shell ${root_shell} is not in the image; using ${shell}"
				sed -i "s|^\(root:[^:]*:[^:]*:[^:]*:[^:]*:[^:]*:\).*|\1${shell}|" "${R}/etc/passwd"
				break
			fi
		done
	fi
fi

# ── 6. tmpfiles: recreate the /var targets after a factory reset ─────────────
mkdir -p "${R}/usr/lib/tmpfiles.d"
{
	echo "d /var/opt 0755 root root -"
	echo "d /var/home 0755 root root -"
	echo "d /var/srv 0755 root root -"
	echo "d /var/mnt 0755 root root -"
	echo "d /var/usrlocal 0755 root root -"
	echo "d /var/roothome 0700 root root -"
	echo "d /var/tmp 1777 root root -"
	echo "d /run/media 0755 root root -"
} >"${R}/usr/lib/tmpfiles.d/bootc-base-dirs.conf"

# The SBOMs moved in step 2b, linked back for later layers and, through
# tmpfiles.d, for a machine whose /var starts empty.
if [ -d "${R}/usr/lib/sysimage/apk-sbom" ]; then
	sbom_target="../../../usr/lib/sysimage/apk-sbom"
	mkdir -p "${R}/var/lib/db"
	rm -rf "$APK_SBOM"
	ln -sfnT "$sbom_target" "$APK_SBOM"
	printf 'd /var/lib 0755 root root -\nd /var/lib/db 0755 root root -\nL+ /var/lib/db/sbom - - - - %s\n' \
		"$sbom_target" >"${R}/usr/lib/tmpfiles.d/apk-sbom.conf"
fi

# ── 7. prepare-root.conf ─────────────────────────────────────────────────────
# The declaration that makes the root composefs. dracut-config.sh reads this
# file to decide whether the initramfs needs the erofs driver, so this must be
# written BEFORE the initramfs is built — see the ordering note in each
# Containerfile.
printf '[composefs]\nenabled = %s\n\n[sysroot]\nreadonly = true\n' "$COMPOSEFS" \
	>"${R}/usr/lib/ostree/prepare-root.conf"

echo "--- ${R}/usr/lib/ostree/prepare-root.conf ---"
cat "${R}/usr/lib/ostree/prepare-root.conf"
printf "::endgroup::\n"
