#!/usr/bin/env bash
# asahi.sh — Apple Silicon (M1/M2) overlay: 16K-page Asahi kernel + platform
# userspace on top of a DE image. aarch64 only. Family-dispatched:
#
#   fedora (bonito)    — @asahi COPRs, same package set as Fedora Asahi Remix /
#                        the fedora-asahi-remix-atomic-desktops images. Most
#                        mature path.
#
# ASAHI_STACK=aurora swaps in the Aurora Silicon stack, on Fedora 45, Arch Linux
# ARM and Debian sid (and Fedora rawhide, 46, from the Fedora 45 packages): an
# unpublished trial (ADR 0020), run by
# .github/workflows/aurora-trial.yml.
#   EL10 family        — CentOS Hyperscale SIG packages-asahi (kernel-16k,
#                        glue, metapackages) + EPEL10 (m1n1, audio stack) +
#                        @asahi/u-boot COPR (apple_m1 uboot-images-armv8).
#                        Complete stack as of 2026-07 except tiny-dfr; kernel
#                        lags upstream (6.16 era vs 7.0). skipjack, yellowfin,
#                        albacore, redfin — centos/almalinux/rhel IDs all take
#                        this branch.
#   arch (marlin)      — community Asahi-ALARM repo on the tuna-os ALARM base
#                        (ghcr.io/tuna-os/archlinuxarm, built by
#                        build-archlinuxarm-base.yml from the official rootfs
#                        tarball — #778); EXPERIMENTAL.
#   debian (flounder)  — official Bananas-team userspace from the Debian
#                        archive (trixie+); kernel + mesa from the team's side
#                        archive. EXPERIMENTAL.
#   opensuse (sailfin) — OBS home:mrkcee full stack (kernel-asahi 7.0.13,
#                        current, m1n1/u-boot/audio incl.); EXPERIMENTAL,
#                        single-maintainer home: project.
#   gentoo (guppy)     — chadmed's asahi overlay is excellent but source-based;
#                        needs binhost infra before an image build makes sense.
#                        Explicit error with pointers.
#
# What every path must deliver (see the asahi-verify 35-point harness):
#   16K asahi kernel + Apple DTBs, m1n1 + U-Boot payloads, update-m1n1,
#   ESP vendor-firmware extraction wired into the initramfs, audio stack
#   (speakers stay disabled if any audio piece is missing).
set -xeuo pipefail

if [ "$(uname -m)" != "aarch64" ]; then
	echo "ERROR: the asahi overlay only applies to aarch64 builds" >&2
	exit 1
fi

. /etc/os-release

# Which Apple Silicon stack to install. Reject everything else here, before a
# package command: a wrong value must not fall back to the default.
ASAHI_STACK="${ASAHI_STACK:-asahi}"
case "${ASAHI_STACK}" in
asahi) ;;
aurora)
	# The bases that Aurora publishes packages for and that have a tunaOS path.
	case "${ID}:${VERSION_ID:-}" in
	# 46 is rawhide today: the Fedora 45 packages install on it.
	fedora:45 | fedora:46 | eln:* | arch:* | archarm:*) ;;
	# sid calls itself "forky/sid". Its VERSION_ID is absent on the bare base and
	# "1" on a TunaOS parent (90-image-info.sh), so do not match on it.
	debian:*) grep -qs sid /etc/debian_version || {
		echo "ERROR: ASAHI_STACK=aurora needs Debian sid, this is Debian testing or older" >&2
		exit 1
	} ;;
	*)
		echo "ERROR: ASAHI_STACK=aurora needs Fedora 45 or 46, ELN, Arch Linux ARM or Debian sid, this is ${ID} ${VERSION_ID:-unknown}" >&2
		exit 1
		;;
	esac
	;;
*)
	echo "ERROR: unknown ASAHI_STACK '${ASAHI_STACK}' (asahi, aurora)" >&2
	exit 1
	;;
esac

install_best_effort() {
	# $1 = install command prefix (e.g. "dnf -y install"), rest = packages.
	local cmd="$1"
	shift
	for pkg in "$@"; do
		$cmd "$pkg" || echo "WARNING: asahi package unavailable on ${ID}: $pkg"
	done
}

# ELN is Fedora rawhide built for the next EL, and Aurora's Fedora packages
# install on it. The Asahi COPRs have no ELN build, so only aurora goes there.
if [ "${ID}" = eln ] && [ "${ASAHI_STACK}" = aurora ]; then
	ID=fedora
fi

# EL rebuilds (AlmaLinux, RHEL) ride the CentOS Hyperscale SIG branch.
case "${ID}" in
almalinux | rhel) ID=centos ;;
esac

case "${ID}" in
fedora)
	if [ "${ASAHI_STACK}" = aurora ]; then
		printf "::group:: === Aurora Silicon (Fedora 45, trial) ===\n"
		"$(dirname "$0")/../asahi/install-aurora-stack.sh"
	else
		printf "::group:: === Asahi (Fedora) ===\n"
		# Same repo bootstrap the unofficial Asahi atomic images use: enable the
		# branding COPR for the GPG keys, then asahi-repos lays down the full set.
		dnf -y copr enable @asahi/fedora-remix-branding
		dnf -y install asahi-repos
		# Swap the stock 4K kernel for the 16K asahi build.
		# kernel-core's %preun runs kernel-install remove hooks; the
		# 10-devicetree.install plugin does `ln ... /boot/dtb` and hard-fails
		# ("No such file or directory") when /boot/dtb's parent doesn't exist
		# — true in this build (/boot is an empty tmpfs mount). Pre-create it.
		mkdir -p /boot/dtb
		dnf -y remove --noautoremove kernel kernel-core kernel-modules \
			kernel-modules-core kernel-modules-extra || true
		# --allowerasing: asahi-platform-metapackage Conflicts with kernel-core
		# (and kernel-devel, kernel-debug-core, …) — verified directly against
		# the real package's Conflicts list. Without --allowerasing, dnf will
		# not erase a conflicting already-installed package to satisfy an
		# install (that requires explicit permission); with it, if the removal
		# above didn't fully take (silently, via the `|| true` — e.g. a stock
		# kernel-core the removal step couldn't drop), this install step still
		# forces the stock kernel out here instead of installing the asahi
		# kernel *alongside* it. Belt-and-braces with the hard verification
		# below, which is the actual guarantee (tunaOS#912).
		dnf -y install --allowerasing kernel-16k kernel-16k-modules-extra \
			asahi-platform-metapackage \
			alsa-ucm-asahi tiny-dfr \
			uboot-images-armv8 \
			asahi-fwupdate dracut-asahi update-m1n1 asahi-scripts
	fi
	;;
centos)
	printf "::group:: === Asahi (CentOS Hyperscale SIG + EPEL10 + @asahi/u-boot) ===\n"
	# Full stack, three sources (verified 2026-07-23):
	#   Hyperscale packages-asahi — kernel-16k, dracut-asahi, update-m1n1,
	#     asahi-scripts/-fwupdate/-battery, linux-firmware-vendor, metapackages
	#   EPEL10 — m1n1, asahi-audio, alsa-ucm-asahi, speakersafetyd
	#   @asahi/u-boot COPR (epel-10-aarch64) — uboot-images-armv8 with the
	#     apple_m1 payload update-m1n1 hard-requires (in no EL repo yet)
	# Hyperscale filelists (2026-11-03): asahi-scripts owns
	# /usr/sbin/asahi-diagnose. Require it, rather than hiding an install
	# failure behind best-effort. tiny-dfr and the update-m1n1 hook remain
	# unavailable for EL10; tracked in tuna-os/tunaos#4259.
	KEY=/etc/pki/rpm-gpg/RPM-GPG-KEY-CentOS-SIG-HyperScale
	if [ ! -f "$KEY" ]; then
		curl -fsSL "https://www.centos.org/keys/RPM-GPG-KEY-CentOS-SIG-HyperScale" -o "$KEY"
	fi
	for repo in packages-main packages-asahi; do
		cat >"/etc/yum.repos.d/hyperscale-${repo}.repo" <<-EOF
			[hyperscale-${repo}]
			name=CentOS Hyperscale SIG - ${repo}
			baseurl=https://mirror.stream.centos.org/SIGs/10-stream/hyperscale/\$basearch/${repo}/
			enabled=1
			gpgcheck=1
			gpgkey=file://${KEY}
		EOF
	done
	# TunaOS EL10 bases enable EPEL in 10-base-packages.sh; make sure anyway
	# (m1n1 + the audio stack resolve from there).
	rpm -q epel-release >/dev/null 2>&1 || dnf -y install epel-release || true
	COPR_UBOOT="https://download.copr.fedorainfracloud.org/results/@asahi/u-boot"
	cat >/etc/yum.repos.d/asahi-u-boot-copr.repo <<-EOF
		[copr-asahi-u-boot]
		name=Copr @asahi/u-boot (apple_m1 uboot-images-armv8 for EL10)
		baseurl=${COPR_UBOOT}/epel-10-\$basearch/
		enabled=1
		gpgcheck=1
		gpgkey=${COPR_UBOOT}/pubkey.gpg
	EOF
	# See the fedora branch above: kernel-core's %preun devicetree hook
	# fails hard if /boot/dtb's parent doesn't exist yet.
	mkdir -p /boot/dtb
	dnf -y remove --noautoremove kernel kernel-core kernel-modules \
		kernel-modules-core kernel-modules-extra || true
	# metapackage-core pulls kernel-16k, dracut-asahi, update-m1n1 (-> m1n1 +
	# uboot-images-armv8), alsa-ucm-asahi, asahi-fwupdate.
	#
	# --allowerasing: fetched the real Hyperscale packages-asahi repodata
	# (repo.almalinux.org / mirror.stream.centos.org, 2026-08-08) and
	# confirmed asahi-platform-metapackage-core's rpm:conflicts list
	# includes kernel-core, kernel-devel, kernel-debug-core,
	# kernel-64k-core, and their kernel-rt-* counterparts — but NOT plain
	# kernel-modules/-core/-extra. dnf5 does not auto-erase a conflicting
	# already-installed package during `install` without this flag (would
	# instead fail outright with "problem: conflicting requests", or on
	# some solver paths just silently leave the stock kernel-core in
	# place alongside the new one — tunaOS#912, the AlmaLinux-10-stable
	# case where the earlier `remove --noautoremove ... || true` step's
	# silently-swallowed failure meant kernel-core was still installed
	# right here). Real fix belongs upstream in the earlier removal step
	# too, but that failure is opaque from outside a live build; forcing
	# the conflict to resolve here — where we know exactly what must not
	# coexist with the asahi kernel — is the actionable half. The hard
	# verification a few lines down (common to every family) is the actual
	# guarantee that two kernels can never again ship silently.
	dnf -y install --allowerasing kernel-16k kernel-16k-modules-extra \
		asahi-platform-metapackage-core asahi-scripts
	install_best_effort "dnf -y install" \
		asahi-platform-metapackage-audio \
		linux-firmware-vendor asahi-battery tiny-dfr
	;;
arch | archarm)
	if [ "${ASAHI_STACK}" = aurora ]; then
		printf "::group:: === Aurora Silicon (Arch Linux ARM, trial) ===\n"
		"$(dirname "$0")/../asahi/install-aurora-arch.sh"
	else
		printf "::group:: === Asahi (Asahi-ALARM) — EXPERIMENTAL ===\n"
		# Runs on the tuna-os ALARM base (ghcr.io/tuna-os/archlinuxarm);
		# marlin's amd64 base (docker.io/archlinux) never reaches this branch
		# (aarch64 guard above).
		cat >/etc/pacman.d/mirrorlist.asahi-alarm <<-'EOF'
			Server = https://github.com/asahi-alarm/asahi-alarm/releases/download/$arch
		EOF
		if ! grep -q '^\[asahi-alarm\]' /etc/pacman.conf; then
			sed -i -e '/\[core\]/i [asahi-alarm]\nInclude = /etc/pacman.d/mirrorlist.asahi-alarm\n' /etc/pacman.conf
		fi
		pacman-key --init
		pacman-key --populate || true
		# Bootstrap the asahi-alarm keyring, then rely on normal sig checking.
		sed -i -e '/^\[asahi-alarm\]/a SigLevel = Optional TrustAll' /etc/pacman.conf
		pacman -Sy --noconfirm asahi-alarm-keyring ||
			echo "WARNING: asahi-alarm-keyring unavailable — repo stays at SigLevel Optional"
		pacman-key --populate asahi-alarm || true
		sed -i -e '/^SigLevel = Optional TrustAll$/d' /etc/pacman.conf
		# marlin's aarch64 base (Containerfile.arch's KERNEL_PKG=linux-aarch64)
		# already has a kernel installed; linux-asahi conflicts with it (both
		# provide "linux") and --noconfirm defaults conflict-removal prompts to
		# "No", so pacman -Syu would hang/fail instead of swapping the kernel.
		# Remove it with -Rdd (no dep cascade — asahi-scripts/etc. below pull in
		# their own deps fresh) before installing linux-asahi.
		pacman -Rdd --noconfirm linux-aarch64 linux-aarch64-headers 2>/dev/null || true
		pacman -Syu --noconfirm --needed linux-asahi asahi-scripts
		install_best_effort "pacman -S --noconfirm --needed" \
			m1n1 uboot-asahi asahi-audio alsa-ucm-conf-asahi \
			speakersafetyd tiny-dfr asahi-fwextract
		# No mkinitcpio here: marlin images are dracut-based like every other
		# TunaOS variant; the common section below rebuilds the initramfs.
		pacman -Scc --noconfirm || true
	fi
	;;
debian)
	if [ "${ASAHI_STACK}" = aurora ]; then
		printf "::group:: === Aurora Silicon (Debian sid, trial) ===\n"
		apt-get update -y
		apt-get install -y --no-install-recommends curl ca-certificates
		"$(dirname "$0")/../asahi/install-aurora-debian.sh"
		apt-get clean -y && rm -rf /var/lib/apt/lists/*
	else
		printf "::group:: === Asahi (Debian Bananas) — EXPERIMENTAL ===\n"
		# Userspace (m1n1, u-boot-asahi, asahi-scripts, audio) is official in the
		# Debian archive from trixie on; kernel + (pre-forky) mesa come from the
		# Bananas team's side archive, which ships ready-made keyring + sources.
		apt-get update -y
		apt-get install -y --no-install-recommends curl ca-certificates
		BANANAS=https://bananas-archive.debian.net/bananas-archive
		# The team's own .sources file hardcodes Signed-By: /etc/apt/keyrings/...
		# (verified by fetching it) — not /usr/share/keyrings/ like most other
		# third-party repos in this codebase. Match it exactly.
		install -d /etc/apt/keyrings
		curl -fsSL "${BANANAS}/bananas-archive-keyring.gpg" \
			-o /etc/apt/keyrings/bananas-archive-keyring.gpg
		SUITE=trixie
		grep -q sid /etc/debian_version 2>/dev/null && SUITE=unstable
		curl -fsSL "${BANANAS}/bananas-${SUITE}.sources" -o /etc/apt/sources.list.d/bananas.sources
		curl -fsSL "${BANANAS}/bananas-${SUITE}.pref" -o /etc/apt/preferences.d/bananas.pref || true
		apt-get update -y
		KERNEL_PKG=$(apt-cache search --names-only 'linux-image.*asahi' | awk '{print $1}' | sort -V | tail -1)
		if [ -z "$KERNEL_PKG" ]; then
			echo "ERROR: no linux-image-*asahi package found in the Bananas archive" >&2
			exit 1
		fi
		# The base image's linux-image-generic (Containerfile.debian) already
		# pulled in a concrete non-asahi kernel (e.g. 6.12.96+deb13-arm64).
		# Debian doesn't swap kernels the way dnf does — both would coexist
		# under /usr/lib/modules, and the common verification below (which
		# picks the highest-sorting version) can pick the non-asahi one since
		# its point-release number sorts higher regardless of asahi-ness.
		# Purge it first so only the asahi kernel remains.
		apt-get purge -y --allow-remove-essential 'linux-image-*' 'linux-headers-*' 2>/dev/null || true
		apt-get -o Dpkg::Options::="--force-confold" install -y --no-install-recommends \
			"${KERNEL_PKG}"
		install_best_effort "apt-get install -y --no-install-recommends" \
			m1n1 u-boot-asahi asahi-scripts asahi-fwextract asahi-audio \
			alsa-ucm-conf-asahi speakersafetyd tiny-dfr asahi-nvram
		apt-get clean -y && rm -rf /var/lib/apt/lists/*
	fi
	;;
opensuse* | *suse*)
	printf "::group:: === Asahi (openSUSE OBS home:mrkcee) — EXPERIMENTAL ===\n"
	# OBS home:mrkcee is a real, current full-stack Asahi set for Factory ARM:
	# kernel-asahi 7.0.13 (matches Fedora Asahi), m1n1, u-boot-asahi, audio,
	# 158+ revisions, updated 2026-06. Caveat: a single-maintainer home:
	# project, not a devel project — treat as upstream-worth-adopting
	# (hardware:asahi would be the graduation path).
	# Sailfin's base wipes /var (which owns openSUSE's CA bundle) and
	# regenerates it for curl's benefit (see Containerfile.opensuse); zypper
	# hit the same gap ("unable to get local issuer certificate") on its
	# own libcurl instance against download.opensuse.org. Idempotent.
	update-ca-certificates || true
	zypper --non-interactive --gpg-auto-import-keys addrepo \
		"https://download.opensuse.org/repositories/home:/mrkcee/openSUSE_Factory_ARM/home:mrkcee.repo"
	zypper --non-interactive --gpg-auto-import-keys refresh
	zypper --non-interactive remove --no-confirm kernel-default || true
	# home:mrkcee's OBS mirror occasionally 404s individual rpms mid-sync
	# (single-maintainer project, no CDN warmup guarantee) — retry the
	# required transaction a few times before giving up; `zypper refresh`
	# re-reads the repo metadata, which is usually what clears a stale 404.
	for attempt in 1 2 3; do
		zypper --non-interactive install --no-confirm --no-recommends \
			kernel-asahi m1n1 u-boot-asahi asahi-scripts && break
		[ "$attempt" -eq 3 ] && {
			echo "ERROR: home:mrkcee install failed after 3 attempts" >&2
			exit 1
		}
		echo "WARNING: required asahi package install failed (attempt ${attempt}/3) — refreshing repo and retrying" >&2
		sleep $((attempt * 20))
		zypper --non-interactive --gpg-auto-import-keys refresh
	done
	install_best_effort "zypper --non-interactive install --no-confirm --no-recommends" \
		asahi-fwextract asahi-audio alsa-ucm-conf-asahi speakersafetyd \
		triforce-lv2 bankstown-lv2 asahi-nvram tiny-dfr
	zypper clean --all || true
	;;
gentoo)
	echo "ERROR: guppy asahi needs binhost infrastructure first" >&2
	echo "  chadmed's overlay (github.com/chadmed/asahi-overlay, maintained by" >&2
	echo "  an Asahi core dev) has everything, but it is source-based: an image" >&2
	echo "  build would compile the kernel + stack per build. Stand up an" >&2
	echo "  aarch64 binhost publishing overlay binpkgs, then add this branch." >&2
	exit 1
	;;
*)
	echo "ERROR: no asahi path for distro '${ID}'" >&2
	exit 1
	;;
esac

# ── Common verification + staging (all families are dracut-based) ────────────
{
	# Select by mtime, not by version-string sort or an "asahi"/"16k"
	# substring: neither is reliable across families.
	#   - version-string sort: package removal of the base distro kernel
	#     (e.g. zypper's `remove kernel-default`) doesn't reliably clean up
	#     its /usr/lib/modules/<kver>/ directory, and a leftover base-kernel
	#     version can out-sort the asahi one on point release alone
	#     (sailfin: leftover "7.1.3-1-default" beat "kernel-asahi-7.0.13").
	#   - "asahi"/"16k" substring: proven false on marlin — Arch's
	#     linux-asahi package's actual KERNELRELEASE is "7.0.13-1-1-ARCH",
	#     no "asahi" substring at all; a substring check on that name is
	#     not just imprecise, it's wrong, and (worse) a pipeline ending in
	#     `grep -E 'asahi|16k'` matching nothing exits 1 under
	#     pipefail/set -e and kills the whole script before any fallback
	#     runs.
	# Each family branch above already installs its named asahi kernel
	# package LAST, after removing/purging any base-distro kernel first —
	# so the asahi kernel's module directory is always the most recently
	# created, regardless of what its version string looks like.
	KVER=$(find /usr/lib/modules -maxdepth 1 -mindepth 1 -type d -printf '%T@ %f\n' |
		sort -rn | head -1 | cut -d' ' -f2-)
	if [ -z "$KVER" ]; then
		echo "ERROR: no kernel module directory found under /usr/lib/modules" >&2
		exit 1
	fi
	case "$KVER" in
	*asahi* | *16k* | *aurora*) ;;
	*)
		# Not fatal — see above, this naming convention doesn't hold for
		# every family — but worth a loud, visible warning since it was a
		# real safety net for a while.
		echo "WARNING: newest-by-mtime kernel '${KVER}' doesn't look asahi/16k-tagged by name; trusting mtime ordering anyway" >&2
		;;
	esac
	# Leftover non-selected module directories (see above) are guaranteed
	# dead weight in the final image — no vmlinuz/initramfs gets built for
	# them and bootc only ever deploys $KVER. Drop them.
	find /usr/lib/modules -maxdepth 1 -mindepth 1 -type d ! -name "$KVER" -exec rm -rf {} +
	# Hard verification, not a hope: tunaOS#912 is exactly this rm -rf line
	# *not* actually leaving only one kernel — on albacore (AlmaLinux 10
	# stable) the stock EL10 kernel-core rpm survived the earlier
	# `dnf remove ... || true` (silently, package-manager-level) and the
	# published image shipped two full /usr/lib/modules/<kver> trees, an
	# ambiguous-boot hazard on hardware with no working stock-kernel path.
	# The asahi-verify harness caught it after publish; that is one build
	# too late. Fail the build itself instead: after the cleanup above,
	# exactly one directory may remain, and it must be the one we selected.
	# A silently-wrong image is worse than a loud build failure — same
	# reasoning as every other hard gate in this file (the KVER-naming
	# WARNING above, the "no kernel image found" checks below).
	REMAINING_KVERS=$(find /usr/lib/modules -maxdepth 1 -mindepth 1 -type d -printf '%f\n')
	REMAINING_COUNT=$(printf '%s\n' "$REMAINING_KVERS" | grep -c .)
	if [ "$REMAINING_COUNT" -ne 1 ] || [ "$REMAINING_KVERS" != "$KVER" ]; then
		echo "ERROR: expected exactly 1 kernel in /usr/lib/modules (${KVER}) after cleanup, found ${REMAINING_COUNT}:" >&2
		printf '%s\n' "$REMAINING_KVERS" >&2
		echo "ERROR: this means a stock/base-distro kernel package survived removal (see the dnf remove/install above) even though its module directory should have been deleted — an ambiguous-boot image must not be published (tunaOS#912)." >&2
		exit 1
	fi
	# Stage vmlinuz where bootc expects it (Fedora/EL RPMs do this natively;
	# Debian kernels put it in /boot; Arch names it after the package).
	if [ ! -f "/usr/lib/modules/${KVER}/vmlinuz" ]; then
		# kernel-asahi's %post tries to symlink a generic /boot/Image ->
		# /boot/Image-<KVER> alias, but that fails when /boot has no real
		# backing in this container build ("ERROR: cannot create symlinks
		# /boot/Image and /boot/initrd" — non-fatal to the package install,
		# but means the generic alias never exists here). The versioned
		# file underneath (openSUSE aarch64 kernels are named "Image", not
		# "vmlinuz") is always present regardless; check for it explicitly.
		for cand in "/boot/vmlinuz-${KVER}" "/boot/Image-${KVER}" /boot/vmlinuz-linux-asahi /boot/Image; do
			[ -f "$cand" ] && cp "$cand" "/usr/lib/modules/${KVER}/vmlinuz" && break
		done
	fi
	[ -f "/usr/lib/modules/${KVER}/vmlinuz" ] || {
		echo "ERROR: no kernel image found for ${KVER}" >&2
		exit 1
	}
	# Debian-family kernels ship DTBs under /usr/lib/linux-image-<kver>/;
	# stage the Apple ones at the layout update-m1n1 harvests. openSUSE's
	# kernel-asahi package uses /boot/dtb-<kver>/apple instead, so without this
	# normalization Sailfin has a correct kernel but no DTBs for m1n1 to pass
	# into it (tunaOS#914).
	if [ ! -d "/usr/lib/modules/${KVER}/dtb/apple" ] && [ -d "/usr/lib/linux-image-${KVER}/apple" ]; then
		mkdir -p "/usr/lib/modules/${KVER}/dtb"
		cp -r "/usr/lib/linux-image-${KVER}/apple" "/usr/lib/modules/${KVER}/dtb/"
	fi
	if [ ! -d "/usr/lib/modules/${KVER}/dtb/apple" ]; then
		for DTB_SRC in \
			"/boot/dtb-${KVER}/apple" \
			"/usr/lib/modules/${KVER}/dtbs/apple" \
			"/lib/firmware/${KVER}/device-tree/apple" \
			"/boot/dtb/apple"; do
			if [ -d "$DTB_SRC" ]; then
				mkdir -p "/usr/lib/modules/${KVER}/dtb"
				cp -r "$DTB_SRC" "/usr/lib/modules/${KVER}/dtb/apple"
				break
			fi
		done
	fi
	# Aurora's Arch kernel ships the Apple device trees flat in dtbs/.
	if [ ! -d "/usr/lib/modules/${KVER}/dtb/apple" ] && [ -f "/usr/lib/modules/${KVER}/dtbs/t8103-j313.dtb" ]; then
		mkdir -p "/usr/lib/modules/${KVER}/dtb/apple"
		cp "/usr/lib/modules/${KVER}/dtbs/"*.dtb "/usr/lib/modules/${KVER}/dtb/apple/"
	fi
	# OBS's u-boot-asahi package installs the payload as /boot/u-boot-nodtb.bin,
	# while update-m1n1/asahi-bootbin-sync use the shared /usr/lib/asahi-boot
	# location. Normalize that packaging choice before installing the sync unit.
	if [ ! -f /usr/lib/asahi-boot/u-boot-nodtb.bin ] && [ -f /boot/u-boot-nodtb.bin ]; then
		mkdir -p /usr/lib/asahi-boot
		cp /boot/u-boot-nodtb.bin /usr/lib/asahi-boot/u-boot-nodtb.bin
	fi
	# Debian/Ubuntu asahi-scripts packaging may target initramfs-tools; vendor
	# the upstream dracut modules if absent (all TunaOS images build their
	# initramfs with dracut).
	ASAHI_SCRIPTS_REF=b6f72e6c03550a6dab391cd7bc1bcb854fc5bacb
	# The aurora stack has its own modules (99aurora-firmware), from its packages
	# or from install-aurora-arch.sh.
	if [ "${ASAHI_STACK}" = asahi ] && [ ! -d /usr/lib/dracut/modules.d/99asahi-firmware ]; then
		echo "vendoring asahi dracut modules from AsahiLinux/asahi-scripts@${ASAHI_SCRIPTS_REF}"
		curl -fsSL "https://github.com/AsahiLinux/asahi-scripts/archive/${ASAHI_SCRIPTS_REF}.tar.gz" | tar -xz -C /tmp
		SRC="/tmp/asahi-scripts-${ASAHI_SCRIPTS_REF}/dracut"
		mkdir -p /usr/lib/dracut/modules.d /usr/lib/dracut/dracut.conf.d
		cp -r "${SRC}/modules.d/91kernel-modules-asahi" "${SRC}/modules.d/99asahi-firmware" /usr/lib/dracut/modules.d/
		cp "${SRC}/dracut.conf.d/"*.conf /usr/lib/dracut/dracut.conf.d/ 2>/dev/null || true
		rm -rf "/tmp/asahi-scripts-${ASAHI_SCRIPTS_REF}"
	fi
	# Aurora's aurora-vendor-firmware ships its own conf for its own modules, and
	# it has no kernel-modules-asahi: this conf would break its initramfs.
	if [ "${ASAHI_STACK}" = asahi ] && ! grep -rqs "asahi-firmware" /usr/lib/dracut/dracut.conf.d/ /etc/dracut.conf.d/ 2>/dev/null; then
		printf 'add_dracutmodules+=" asahi-firmware kernel-modules-asahi "\n' \
			>/usr/lib/dracut/dracut.conf.d/10-asahi.conf
	fi
	# boot.bin lifecycle on bootc (update-m1n1 scriptlets never re-run on
	# deploys) — tunaOS#779.
	# boot.bin must have one owner. On the aurora stack that is update-aura, with
	# the units it ships (see install-aurora-stack.sh).
	if [ "${ASAHI_STACK}" = asahi ]; then
		"$(dirname "$0")/../asahi/install-bootbin-sync.sh"
	fi

	# Fedora images install with systemd-boot and composefs. This must come
	# before dracut, which reads the configuration that the script writes.
	if [ "${ID}" = fedora ]; then
		"$(dirname "$0")/../asahi/use-systemd-boot.sh" "${KVER}"
	fi

	# (Re)build the initramfs with the asahi modules in scope — package
	# postinst hooks do not reliably run dracut in container builds, and the
	# ESP vendor-firmware flow silently dies without these modules.
	#
	# tpm2-tss and pcsc get pulled in as hard dependencies of systemd's
	# measured-boot/smartcard modules, and their checks are
	# `require_binaries tpm2` / `require_binaries pcscd`. Absent those
	# binaries the WHOLE rebuild dies with "Module 'tpm2-tss' cannot be
	# installed", which is what has failed every sailfin gnome-asahi build
	# (tunaOS#878, the same reason Containerfile.opensuse and
	# Containerfile.gentoo already pass --omit "tpm2-tss pcsc"). openSUSE arm
	# ships neither binary, and Apple Silicon has no TPM2 device to unlock
	# with anyway.
	#
	# Omit by capability, not unconditionally: the RPM asahi variants DO ship
	# tpm2/pcscd, and blanket-omitting there would quietly strip TPM2
	# auto-unlock out of their initramfs (#714). That is exactly why the same
	# --omit was reverted from build_scripts/bootc/finalize.sh.
	DRACUT_ARGS=(--force --no-hostonly --reproducible --kver "${KVER}")
	DRACUT_OMIT=""
	command -v tpm2 >/dev/null 2>&1 || DRACUT_OMIT="${DRACUT_OMIT}tpm2-tss "
	command -v pcscd >/dev/null 2>&1 || DRACUT_OMIT="${DRACUT_OMIT}pcsc "
	if [ -n "${DRACUT_OMIT}" ]; then
		echo "dracut: omitting unavailable modules: ${DRACUT_OMIT% }"
		DRACUT_ARGS+=(--omit "${DRACUT_OMIT% }")
	fi
	dracut "${DRACUT_ARGS[@]}" "/usr/lib/modules/${KVER}/initramfs.img"
	# A composefs root does not mount without bootc's unit in the initramfs,
	# and that shows only at the first boot.
	if [ "${ID}" = fedora ] &&
		! lsinitrd "/usr/lib/modules/${KVER}/initramfs.img" | grep bootc-root-setup.service >/dev/null; then
		echo "ERROR: the initramfs has no bootc-root-setup.service" >&2
		exit 1
	fi
	command -v dnf >/dev/null 2>&1 && dnf clean all || true
}

printf "::endgroup::\n"
