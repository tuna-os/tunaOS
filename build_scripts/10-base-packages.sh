#!/usr/bin/env bash

set -xeuo pipefail

printf "::group:: === 10 Base Packages ===\n"

source /run/context/build_scripts/lib.sh

rpmdb_stage2_guard

# Source RHSM credentials from the BuildKit secret if it's mounted.
# /run/secrets/rhsm is provided by the `--mount=type=secret,id=rhsm`
# directive in the Containerfile (only when RHSM_* env was set when
# the Justfile invoked podman build). The file exports RHSM_USER etc.
# into our shell so the subscription-manager calls below see them; the
# secret is gone the moment this RUN completes — no image layer or
# build-history record retains the values.
# Loaded with xtrace off (lib/rhsm.sh) so the values never reach the build log.
# shellcheck source=build_scripts/lib/rhsm.sh
source /run/context/build_scripts/lib/rhsm.sh
rhsm_load_secret /run/secrets/rhsm

# ── apt (Ubuntu/Debian) path ──────────────────────────────────────────
if [[ "$PKG_MGR" == "apt" ]]; then
	# Base packages common to all desktop flavors on apt-based systems.
	# Package name mapping from RPM: gcc-c++ → g++, xhost → x11-xserver-utils,
	# systemd-oomd-defaults → systemd-oomd, tuned-ppd → power-profiles-daemon.
	pkg_install \
		buildah \
		podman \
		skopeo \
		systemd-container \
		util-linux \
		fdisk \
		flatpak \
		distrobox \
		fwupd \
		dbus-daemon \
		fuse-overlayfs \
		systemd-resolved \
		btrfs-progs \
		gcc \
		g++ \
		plymouth \
		plymouth-themes \
		xdg-desktop-portal \
		systemd-oomd \
		power-profiles-daemon \
		fzf \
		wl-clipboard \
		wayland-utils \
		grim \
		x11-xserver-utils \
		unzip \
		powertop \
		systemd-boot \
		just \
		ffmpeg \
		gstreamer1.0-plugins-base \
		gstreamer1.0-plugins-good \
		gstreamer1.0-plugins-bad \
		gstreamer1.0-plugins-ugly \
		gstreamer1.0-libav \
		libavcodec-extra \
		cracklib-runtime

	# Release-dependent extras, best-effort.
	#
	# These three are in Ubuntu resolute (grouper) but NOT in noble (gurnard):
	# fastfetch landed after 24.04, and glow/gum (charmbracelet) later still.
	# apt fails the entire transaction on one unknown name, so listing them
	# above took the whole base install down with
	#
	#   E: Unable to locate package fastfetch
	#   E: Unable to locate package glow
	#   E: Unable to locate package gum
	#
	# and gurnard could not build at all (LUKS run 31059184838) — the other 40
	# packages were fine. They are conveniences (a fetch tool and two TUI
	# helpers), not part of any contract, so a release that lacks them should
	# lose them and nothing else. apt_install_available names each one it skips
	# rather than dropping them quietly.
	apt_install_available fastfetch glow gum

	# Remove unwanted packages
	# shellcheck disable=SC2015 # intentional: A&&B||true is a guard pattern
	[[ "$IS_UBUNTU" == true ]] && pkg_remove ubuntu-advantage-tools || true

	# Install uupd and its upstream units from the pinned GitHub release.
	/run/context/build_scripts/install-uupd.sh

	printf "::endgroup::\n"
	return 0
fi
# ── dnf (RPM) path continues below ────────────────────────────────────

# Speed up every dnf transaction in this and all downstream RUN layers.
# max_parallel_downloads fetches packages concurrently — the single biggest
# win, since RPM downloads dominate build time on the EL10/Fedora variants.
# The setting persists in /etc/dnf/dnf.conf so 20-packages, install-desktop,
# etc. all inherit it, and it changes nothing about *what* is installed.
# (fastestmirror is deliberately not enabled — the codebase already disables
# it for epel-multimedia; the mirror probe can hurt more than it helps.)
if [[ -f /etc/dnf/dnf.conf ]] && ! grep -q '^max_parallel_downloads' /etc/dnf/dnf.conf; then
	echo 'max_parallel_downloads=10' >>/etc/dnf/dnf.conf
fi

# Bound how long a single download may stall. Without this a mirror that
# accepts the connection and then stops sending wedges the whole build: on
# Build Hummingbird #66 (run 32907940350) the gnome cell printed
# `[13/30] pcre2-utf32 … 00m00s` at 23:12:27 and then nothing at all until
# the 240-minute job cap cancelled it at 03:00:31 — 3h48m of silence inside
# one dnf transaction, which skipped Manifest, Sign, Promote and the ISO.
#
# minrate/timeout are what actually abort a stalled transfer: a connection
# delivering less than minrate bytes/s for timeout seconds is dropped. The
# defaults are far too permissive for a build with a job budget (1000 B/s
# indefinitely is a "healthy" transfer as far as librepo is concerned).
# retries lets librepo re-dial before dnf_retry has to re-run the whole
# transaction.
#
# These are deliberately generous — the tunaOS repositories come through one
# shim on the build host (lib/tunaos-repo.sh), not a CDN, and the point is to catch a WEDGE, not to fail a slow mirror.
if [[ -f /etc/dnf/dnf.conf ]] && ! grep -q '^minrate' /etc/dnf/dnf.conf; then
	{
		echo 'minrate=10240'
		echo 'timeout=120'
		echo 'retries=3'
	} >>/etc/dnf/dnf.conf
fi

# This thing slows down downloads A LOT for no reason
if [[ $IS_CENTOS == true ]]; then
	dnf remove -y subscription-manager
elif [[ $IS_RHEL == true ]]; then
	# Register if credentials are present (xtrace off, no argv in warnings).
	rhsm_register

	# Ensure repositories are enabled after registration
	warn_on_fail subscription-manager repos --enable "rhel-10-for-x86_64-baseos-rpms"
	warn_on_fail subscription-manager repos --enable "rhel-10-for-x86_64-appstream-rpms"
fi

dnf -y install 'dnf-command(versionlock)' || true
if dnf versionlock --help >/dev/null 2>&1; then
	dnf versionlock add kernel kernel-devel kernel-devel-matched kernel-core kernel-modules kernel-modules-core kernel-modules-extra kernel-uki-virt || true
fi

# tunaOS#2485: libselinux 3.11-1.el10 makes dbus-broker, systemd-logind and
# pam_selinux fail to open their context handles on both rolling EL10 bases.
# A skipjack:gnome boot with no other package change passed its Gate, desktop
# contract and promotion on 3.10-1 (run 35191766126); the same cell has a dead
# system bus on 3.11-1 (run 35185567440). 3.10-2 differs from that measured
# good build only by RHEL-110181's restorecon ENOENT fix and is the newest 3.10
# build retained in both rolling repositories.
#
# Keep this scoped to yellowfin and skipjack: albacore already ships working
# 3.10 userspace. This is a ceiling, not a permanent fork. Remove it after a
# 3.11+ package passes the same enforcing boot and desktop contracts.
if [[ "$IMAGE_NAME" == "yellowfin" || "$IMAGE_NAME" == "skipjack" ]]; then
	LIBSELINUX_PIN="$(awk '$1 == "el10_rolling_libselinux:" { gsub(/"/, "", $2); print $2 }' /run/context/image-versions.yaml)"
	if [[ -z "$LIBSELINUX_PIN" ]]; then
		echo "ERROR: packages.el10_rolling_libselinux is not pinned in image-versions.yaml" >&2
		exit 1
	fi
	if ! dnf versionlock --help >/dev/null 2>&1; then
		echo "ERROR: dnf versionlock is required to hold the libselinux ceiling" >&2
		exit 1
	fi

	libselinux_packages=(libselinux libselinux-utils python3-libselinux)
	libselinux_nevrs=()
	for package in "${libselinux_packages[@]}"; do
		libselinux_nevrs+=("${package}-${LIBSELINUX_PIN}")
	done
	# dnf downgrades only what is installed. python3-libselinux is absent from
	# the yellowfin and skipjack bases ("available, but not installed"), so it
	# is skipped here, and a later stage may install it.
	dnf -y downgrade "${libselinux_nevrs[@]}"
	# Lock the exact NEVRs, not the names. A name locks the installed version,
	# and for a package that is not installed it locks EVERY available version
	# (3.9 through 3.11), which holds nothing. The NEVR form makes a later
	# install of python3-libselinux resolve to the pin as well.
	dnf versionlock add "${libselinux_nevrs[@]}"

	# libselinux itself must be installed and pinned. The other two are
	# checked only when present: `rpm -q` exits 1 for a package that is not
	# installed, which under `set -e` failed every yellowfin and skipjack
	# build (run 36054709367).
	for package in "${libselinux_packages[@]}"; do
		if [[ "$package" != libselinux ]] && ! rpm -q --quiet "$package"; then
			echo "libselinux ceiling: $package is not installed; the versionlock holds it at $LIBSELINUX_PIN"
			continue
		fi
		installed="$(rpm -q --queryformat '%{VERSION}-%{RELEASE}' "$package")"
		if [[ "$installed" != "$LIBSELINUX_PIN" ]]; then
			echo "ERROR: $package resolved to $installed, expected $LIBSELINUX_PIN" >&2
			exit 1
		fi
	done
fi

# tunaOS#6085: centos-bootc:stream10 had no new image for 40 days, and Skipjack
# shipped its packages. Update them here. The libselinux ceiling must hold, and
# so must the packages below. The compose made parts of the image from them, and
# nothing here makes those again, so a newer version would only change the rpm
# database (PR #6155):
#   - kernel*: the versionlock above can fail without an error.
#   - grub2*, shim*: installs and bootupd use the payload in
#     /usr/lib/bootupd/updates, and the new files in /boot/efi do not stay.
#
# selinux-policy* is upgraded with the rest (tunaOS#6079), so that Skipjack
# ships the current policy. The package writes to /var/lib/selinux and the base
# compiles from /etc/selinux, so selinux-policy-store.sh moves the new modules
# there and its check follows.
#
# --nobest: newer libsemanage and policycoreutils need libselinux 3.11, which the
# ceiling above blocks, and best=True in the base's dnf.conf made that fail the
# build (PR #6155). Measured on the pinned base on 2026-12-24: dnf then skips
# those packages and their Python bindings, five in all, and upgrades 113.
#
# The base is composed by rpm-ostree, and the upgrade writes the packaged copy
# over its edits of package files. lib/base-edits.sh puts them back. The home
# label check runs here too: the base flavor has no later one.
if [[ "$IMAGE_NAME" == "skipjack" ]]; then
	held=('kernel*' 'grub2*' 'shim*')
	held_before="$(rpm -qa "${held[@]}" | sort)"
	# shellcheck source=build_scripts/lib/base-edits.sh
	source /run/context/build_scripts/lib/base-edits.sh
	base_edits="$(mktemp -d)"
	base_edits_save "$base_edits"
	dnf_retry -y upgrade --nobest "${held[@]/#/--exclude=}"
	base_edits_restore "$base_edits"
	rm -rf "$base_edits"
	/run/context/build_scripts/selinux-policy-store.sh
	/run/context/build_scripts/checks/verify-selinux-policy-store.sh
	/run/context/build_scripts/selinux-home-labels.sh
	/run/context/build_scripts/checks/verify-selinux-home-labels.sh
	held_after="$(rpm -qa "${held[@]}" | sort)"
	if [[ "$held_after" != "$held_before" ]]; then
		printf 'ERROR: the upgrade changed a held package\nbefore:\n%s\nafter:\n%s\n' \
			"$held_before" "$held_after" >&2
		exit 1
	fi
	installed="$(rpm -q --queryformat '%{VERSION}-%{RELEASE}' libselinux)"
	if [[ "$installed" != "$LIBSELINUX_PIN" ]]; then
		echo "ERROR: the upgrade changed libselinux to $installed, expected $LIBSELINUX_PIN" >&2
		exit 1
	fi
fi

if [[ $IS_HUMMINGBIRD == true ]]; then
	echo "Hummingbird base detected; using --skip-unavailable for base packages..."
	# xfsprogs: `bootc install` execs mkfs.xfs from INSIDE the image being
	# installed, and tunaOS's qcow2/disk recipes format the root as xfs.
	# The upstream hummingbird bootc-os base is btrfs-oriented (hence
	# btrfs-progs here) and ships no xfsprogs, so the first hummingbird
	# cosmic Gate ever to reach disk install died at
	#   > mkfs.xfs ... /dev/loop0p3
	#   error: Installing to disk: Creating rootfs: No such file or directory
	# (run 32139187211, 2026-08-18).
	#
	# Listing it here was not enough: the repos the upstream base image
	# ships resolve against public-hummingbird, which answered
	#   No match for argument: xfsprogs
	# and --skip-unavailable + `|| true` swallowed that miss silently, so
	# run 32144269992 died at the identical mkfs.xfs line WITH the fix
	# "in place". The package exists in tunaOS's PUBLISHED hummingbird
	# snapshot (verified against the live 20251124-x86_64 primary.xml) —
	# the same repo the desktop manifests already enable at stage 2 —
	# so enable it for the base stage too. Left in the image: installed
	# systems want the tunaOS repo for updates anyway.
	# tunaos_repo_filter (lib/tunaos-repo.sh): the build reads this repository
	# from GHCR through the build host's shim; Containerfile.final writes the
	# canonical URLs back.
	tunaos_repo_filter >/etc/yum.repos.d/tunaos-hummingbird.repo <<'REPO'
[tunaos-hummingbird]
name=TunaOS Hummingbird published packages
baseurl=https://repo.tunaos.org/hummingbird/20251124-$basearch/
enabled=1
# Signed like every manifest-driven repo.tunaos.org consumer
# (install-desktop.sh's repo writer, tuna-os/tunaOS#1655): every publish
# pipeline runs `rpmsign --addsign` before upload (tunaos-packages#394).
# This heredoc is the FIRST writer of this file in the image -- 20-packages.sh
# and every dnf transaction below run against it before install-desktop.sh's
# gnome/cosmic stage can overwrite it with the same signed config, and the
# base/base-hwe/base-nvidia flavors have no desktop stage to overwrite it at
# all. Measured tuna-os/tunaOS#3664: this shipped gpgcheck=0 with no signing
# key, so buildah/podman/skopeo/flatpak and friends below installed over the
# network with no authenticity check, on every Hummingbird image. repo_gpgcheck
# stays 0: repomd.xml isn't detached-signed (no repomd.xml.asc published), the
# same tradeoff install-desktop.sh documents for this exact repo.
gpgcheck=1
gpgkey=https://repo.tunaos.org/public.gpg
repo_gpgcheck=0
priority=5
REPO
	# shellcheck disable=SC2016 # dnf expands $basearch, not the shell
	sed -i "s/^repo_gpgcheck=.*/repo_gpgcheck=$(tunaos_repo_metadata_gpgcheck 'https://repo.tunaos.org/hummingbird/20251124-$basearch/')/" \
		/etc/yum.repos.d/tunaos-hummingbird.repo
	# --skip-broken as well as --skip-unavailable: the two are different
	# misses and only one of them was covered. On 2026-09-03 (run
	# 33699113444, both arches) tunaos-hummingbird began serving
	# flatpak-1.17.3-1.bfin1, built against fuse3 3.18 (libfuse3.so.4),
	# while the pinned base still ships fuse3-libs 3.16.2 (libfuse3.so.3)
	# and a grub2-tools-minimal that requires the old soname, which neither
	# repo has rebuilt. flatpak was therefore not unavailable but BROKEN --
	# and dnf's answer to one broken request is to refuse the whole
	# transaction, so xfsprogs (present, resolvable, mandatory) was never
	# installed and the base build died at the guard below with a message
	# about xfsprogs. --skip-broken drops the request that cannot resolve
	# and installs the rest; the two rpm -q guards below still decide what
	# was mandatory, so a skipped xfsprogs cannot slip through either way.
	dnf -y install --skip-unavailable --skip-broken \
		buildah \
		podman \
		skopeo \
		systemd-container \
		btrfs-progs \
		xfsprogs \
		cryptsetup \
		flatpak \
		plymouth \
		plymouth-scripts \
		plymouth-plugin-script \
		gcc \
		gcc-c++ \
		just || true
	# The disk-install tooling is NOT optional and may not be silently
	# skipped again: an image bootc cannot install is the #858 shape on
	# the install axis. Fail here, with the repo listing in the log,
	# rather than at mkfs.xfs inside the Gate two stages later.
	if ! rpm -q xfsprogs >/dev/null 2>&1; then
		echo "ERROR: xfsprogs did not install — no enabled repo carries it;" >&2
		echo "       bootc install to-disk cannot format the root without it." >&2
		dnf repolist >&2 || true
		exit 1
	fi
	# fisherman's encrypted install runs cryptsetup on the live host
	# (validation.RequiredTools) and the installed initramfs unlocks with it.
	# The LUKS leg of hummingbird:gnome failed fisherman's preflight with
	# "missing required host tool" (iso-builder run 45709634234) while the
	# plain leg installed, and cryptsetup is the one tool encryption adds.
	if ! rpm -q cryptsetup >/dev/null 2>&1; then
		echo "ERROR: cryptsetup did not install — no enabled repo carries it;" >&2
		echo "       encrypted installs and LUKS unlock need it." >&2
		dnf repolist >&2 || true
		exit 1
	fi

	# flatpak is not optional either, for a reason that only bites three
	# steps downstream. live-iso/common/src/customize-live.sh pre-installs
	# the installer app and exits 1 if flatpak cannot be made present:
	#
	#   ERROR: flatpak not installed and could not be installed;
	#          cannot pre-install ${INSTALLER_APP}
	#
	# and that same script is what scripts/build-iso-tacklebox.sh passes as
	# the ISO recipe's live_customize step. So a hummingbird image without
	# flatpak cannot produce a live overlay, cannot build an ISO, and has no
	# installer to launch if one were built -- gnome ships upstream
	# bootc-installer as org.bootcinstaller.Installer, a Flatpak.
	#
	# Its ensure_flatpak() fallback installs the package on bases that merely
	# omit it from the image (guppy, grouper, bonito-rawhide). That cannot
	# help hummingbird: measured 2026-08-25, flatpak is absent from BOTH
	# public-hummingbird (3509 binary names) and our rebuild snapshot (7986).
	# It is layer-07 of build-order-hummingbird-desktops.yml, 131 packages
	# into the 164 still unbuilt.
	#
	# Listed above so the image picks it up the moment that wave publishes,
	# and warned about rather than fatal because it genuinely is not
	# available yet -- a hard failure here would break every hummingbird base
	# build today. Make it fatal, like xfsprogs above, once layer-07 is
	# served. What must NOT happen is the xfsprogs shape: --skip-unavailable
	# swallowing the miss silently and the failure surfacing two stages later
	# as something else. tuna-os/tunaOS#1397 tracks this.
	if ! rpm -q flatpak >/dev/null 2>&1; then
		echo "WARNING: flatpak did not install — no enabled repo carries it yet." >&2
		echo "         This image cannot build a live overlay or an ISO, and has" >&2
		echo "         no installer app; see tuna-os/tunaOS#1397." >&2
	fi

	# plymouth draws the LUKS passphrase prompt. Without it the encrypted
	# install asks on the text console, and the strict ISO check rejects that:
	# hummingbird:gnome's LUKS leg installed and unlocked but failed with
	# "asked for the passphrase on the text console, not the branded Plymouth
	# prompt" (iso-builder run 45799958429; the installed branding check read
	# "plymouth is not installed; ... want theme bird"). 26-packages-post.sh
	# builds the initramfs in this base stage, before any desktop installs
	# packages, so plymouth has to land here. tunaos-hummingbird's x86_64
	# snapshot resolves it: tunaos-packages' installability baseline
	# (measured 2026-11-14) has the tuna desktop, which installs plymouth,
	# resolvable there. Warned about, not fatal: aarch64 still lacks it, and
	# verify-plymouth-initramfs.sh exempts a hummingbird image with no
	# plymouth or no script plugin.
	if ! rpm -q plymouth plymouth-plugin-script >/dev/null 2>&1; then
		echo "WARNING: plymouth or its script plugin did not install; an encrypted" >&2
		echo "         install will ask for its passphrase on the text console." >&2
	fi
elif [[ ${IS_ELN:-false} == true ]]; then
	# ── Fedora ELN ───────────────────────────────────────────────────────
	# ELN takes neither of the branches around it, and both would fail
	# rather than degrade. Everything below is measured against the pinned
	# eln-bootc digest with `dnf repoquery`, 2026-08-25.
	#
	# Not the EL branch: `dnf install -y epel-release` has nothing to
	# resolve — EPEL builds for RHEL 8/9/10, and there is no epel-11 to
	# match ELN's VERSION_ID=11. `crb enable` is also a no-op here: ELN
	# ships eln-crb enabled by default in
	# /usr/share/dnf5/repos.d/fedora-eln.repo, which is why the repo
	# file lives in /usr/share and /etc/yum.repos.d is empty on this base.
	#
	# Not the Fedora branch: it installs
	# rpmfusion-{free,nonfree}-release-${FEDORA_VER} by URL, and RPM Fusion
	# publishes no ELN branch. `dnf repoquery` finds no ffmpeg and no
	# gstreamer1-plugins-ugly in ELN — the patent-encumbered set has no
	# source on this base at all.
	#
	# So the codec baseline here is ffmpeg-free (8.1.2, eln-appstream) plus
	# the free GStreamer plugins, and that is stated rather than papered
	# over: H.264/H.265 playback is NOT equivalent to Bonito's or
	# Yellowfin's. A preview lane exists to surface EL11 API/ABI and desktop
	# breakage early; it is not a media-complete edition, and it must not be
	# promoted as one until an ELN-branch codec source exists.
	dnf -y install \
		ffmpeg-free \
		gstreamer1-plugins-good \
		gstreamer1-plugins-base \
		gstreamer1-plugins-bad-free \
		gstreamer1-plugin-libav \
		lame

	# Base set, strict. Every name here was verified present in
	# eln-{baseos,appstream,crb,extras} on 2026-08-25; a miss is a real ELN
	# regression worth failing the build on, which is the whole point of an
	# early-warning lane. The names the EL/Fedora lists carry that ELN does
	# NOT ship are deliberately absent rather than silently skipped:
	#
	#   systemd-oomd  — `dnf repoquery --whatprovides systemd-oomd` returns
	#                   nothing (EL drops the subpackage); systemd-oomd-defaults
	#                   likewise. oomd tuning is not available on this base.
	#   just          — EPEL-only on the EL family, absent from ELN.
	#   tailscale     — pkgs.tailscale.com/stable/centos/11/tailscale.repo
	#                   is a 404 (measured); 20-packages.sh's own guard
	#                   already declines to fetch it.
	#   fastfetch     — retired from ELN between 2026-09-11 23:24 and
	#                   2026-09-12 08:53 UTC. The lane caught it exactly as
	#                   designed: run 34657968072 installed
	#                   fastfetch-0:2.68.1-1.eln159 and run 34684438275, on
	#                   the same eln159 build tags, got
	#
	#                       No match for argument: fastfetch
	#
	#                   which killed base on both arches and took all four
	#                   wahoo cells with it. Queried against the live repos
	#                   the same day (dl.fedoraproject.org/pub/eln/1,
	#                   AppStream+BaseOS+CRB+Extras, 12996 packages): absent,
	#                   while glow, gum and distrobox — its neighbours in
	#                   this very transaction — all still resolve, which is
	#                   what rules out a broken compose. Move it back up the
	#                   moment ELN ships it again.
	#
	# glow, gum, tuned-ppd, system-reinstall-bootc, fpaste and the libcamera
	# set are EPEL packages on the EL10 family but are IN ELN (eln-appstream
	# / eln-extras), so they are listed strictly below rather than dropped by
	# analogy with EPEL.
	#
	# Listing any of them with --skip-unavailable is how #1555 shipped
	# images that silently lacked tailscale for ten nightlies. When ELN
	# grows them, move them up into this transaction.
	#
	# fwupd-plugin-uefi-capsule-data: the pinned eln-bootc carries
	# 2.1.10-1.eln159, which requires fwupd = 2.1.10-1.eln159. eln-baseos
	# ships fwupd 2.1.10-1.eln160 and no capsule-data subpackage (repoquery,
	# 2026-12-01), so `dnf install fwupd` below cannot resolve: "cannot
	# install both fwupd-2.1.10-1.eln160 ... and fwupd-2.1.10-1.eln159"
	# (wahoo:tuna, jobs 141641404531 and 142859065939). Remove the
	# subpackage only while no repository carries it.
	if rpm -q fwupd-plugin-uefi-capsule-data >/dev/null 2>&1 &&
		[[ -z "$(dnf -q repoquery --available fwupd-plugin-uefi-capsule-data 2>/dev/null)" ]]; then
		dnf -y remove fwupd-plugin-uefi-capsule-data
	fi
	dnf -y install \
		buildah \
		podman \
		skopeo \
		systemd-container \
		flatpak \
		distrobox \
		fwupd \
		dbus-daemon \
		fuse-overlayfs \
		systemd-resolved \
		btrfs-progs \
		xfsprogs \
		gcc \
		gcc-c++ \
		plymouth \
		plymouth-system-theme \
		plymouth-plugin-script \
		xdg-desktop-portal \
		libcamera-v4l2 \
		libcamera-gstreamer \
		libcamera-tools \
		system-reinstall-bootc \
		powertop \
		tuned-ppd \
		fzf \
		glow \
		gum \
		fpaste \
		wl-clipboard \
		xhost \
		unzip

	# bootc install to-disk execs mkfs.xfs from inside the image; the same
	# assertion hummingbird earned the hard way (run 32139187211) applies to
	# any base whose xfsprogs is not guaranteed. Assert rather than trust.
	if ! rpm -q xfsprogs >/dev/null 2>&1; then
		echo "ERROR: xfsprogs did not install — bootc install to-disk cannot" >&2
		echo "       format the root without it." >&2
		dnf repolist >&2 || true
		exit 1
	fi
elif [[ $IS_FEDORA == true ]]; then
	# detect_fedora_ver (lib.sh) yields "rawhide" on Rawhide images — from
	# os-release, because `rpm -E %fedora` expands to the numeric NEXT
	# release there and would leave the tolerance gate below permanently
	# cold (run 32002010101).
	FEDORA_VER="$(detect_fedora_ver)"
	# Install config-manager, RPM Fusion, multimedia, and common packages
	# in as few transactions as possible (each dnf invocation incurs ~10-20s
	# metadata resolution overhead).
	dnf -y install 'dnf5-command(config-manager)' || true
	if [[ "${FEDORA_VER}" == "rawhide" ]]; then
		# RPM Fusion no longer publishes rpmfusion-*-release-rawhide.noarch.rpm
		# at the top of free/fedora/ (403 from download1, 404 from the mirrors;
		# Build Bonito-rawhide run 42873889865, tunaOS#4499). Its rawhide
		# repo carries rpmfusion-*-release (46-0.4 on 2026-11-11), which
		# ships rpmfusion-*-rawhide.repo. Install it from that repo through a
		# transient repo. gpgcheck=0 matches the by-URL install below: the
		# key comes with the package.
		dnf -y install \
			--repofrompath="rpmfusion-free-release-bootstrap,https://download1.rpmfusion.org/free/fedora/development/rawhide/Everything/\$basearch/os/" \
			--repofrompath="rpmfusion-nonfree-release-bootstrap,https://download1.rpmfusion.org/nonfree/fedora/development/rawhide/Everything/\$basearch/os/" \
			--setopt=rpmfusion-free-release-bootstrap.gpgcheck=0 \
			--setopt=rpmfusion-nonfree-release-bootstrap.gpgcheck=0 \
			rpmfusion-free-release rpmfusion-nonfree-release || true
	else
		dnf -y install \
			"https://download1.rpmfusion.org/free/fedora/rpmfusion-free-release-${FEDORA_VER}.noarch.rpm" \
			"https://download1.rpmfusion.org/nonfree/fedora/rpmfusion-nonfree-release-${FEDORA_VER}.noarch.rpm" || true
	fi

	# RPM Fusion multimedia set — its own transaction, tolerant ONLY on
	# Rawhide (tunaOS#1810). gstreamer1-plugin-libav is Fedora's own package
	# (measured in the F44 repodata); with RPM Fusion's full ffmpeg installed
	# alongside it, its libgstlibav.so resolves the full libavcodec sonames —
	# that pairing is what gives GStreamer apps H.264/H.265 decode.
	# gstreamer1-plugins-ugly is the RPM Fusion build. The build contract
	# asserts the result (verify-desktop-experience.sh codec baseline).
	# Note: On Rawhide (Fedora 46+), exclude openh264* until fedora-cisco-openh264
	# updates its openh264 RPMs signed with the F46 key (currently fc45 signed with F45 key).
	# Remove this exclude once openh264-*.fc46 appears in fedora-cisco-openh264.
	dnf_opts=()
	if [[ "${FEDORA_VER}" == "rawhide" ]]; then
		dnf_opts+=(--exclude='openh264*')
	fi
	# install_rawhide_tolerant (build_scripts/lib.sh) behaves exactly like a
	# plain `dnf -y install` on every pinned Fedora release — including this
	# one, bonito — and only degrades to a --skip-broken retry + loud
	# wishlist record when FEDORA_VER=rawhide AND the strict transaction
	# fails (e.g. rpmfusion-free-rawhide's ffmpeg-libs needing a liboapv
	# SONAME Fedora rawhide no longer ships). Kept as its own transaction,
	# separate from the required base packages below, so a rawhide codec
	# skew can never tolerate away buildah/podman/etc — those still fail the
	# build strictly on every release, rawhide included.
	install_rawhide_tolerant "${dnf_opts[@]}" \
		gstreamer1-plugins-good \
		gstreamer1-plugins-ugly \
		gstreamer1-plugin-libav \
		gstreamer1-plugins-bad-free \
		lame \
		ffmpeg

	# Common desktop + container-tooling packages — always a strict
	# transaction; a failure here fails the build on every Fedora release,
	# rawhide included. Never routed through install_rawhide_tolerant: none
	# of these are expected to be affected by the rpmfusion/rawhide skew,
	# and none of them should ever become silently optional.
	dnf -y install \
		buildah \
		podman \
		skopeo \
		systemd-container \
		flatpak \
		distrobox \
		fastfetch \
		fpaste \
		fwupd \
		systemd-resolved \
		btrfs-progs \
		gcc \
		gcc-c++ \
		plymouth \
		plymouth-system-theme \
		plymouth-plugin-script \
		xdg-desktop-portal \
		systemd-oomd-defaults \
		unzip
else
	# tunaOS#6079: the AlmaLinux bases (albacore, and yellowfin on Kitten) are
	# composed by rpm-ostree like the CentOS one, and the transactions below can
	# upgrade systemd: systemd-resolved, systemd-container and systemd-oomd need
	# the version of systemd that the repository has now. On yellowfin:gnome the
	# package then wrote its own install.conf (no layout=ostree), its tmpfiles
	# rule for /root, and enabled systemd-firstboot.service again. lib/base-edits.sh
	# notes those edits here and makes them again after the last transaction.
	if [[ $IS_ALMALINUX == true || ${IS_ALMALINUXKITTEN:-false} == true ]]; then
		# shellcheck source=build_scripts/lib/base-edits.sh
		source /run/context/build_scripts/lib/base-edits.sh
		alma_edits="$(mktemp -d)"
		base_edits_save "$alma_edits" systemd-firstboot.service
	fi

	# Enable the EPEL repos for RHEL and AlmaLinux
	# RHEL requires URL-based EPEL install since epel-release is not in default repos
	if [[ $IS_RHEL == true ]]; then
		dnf install -y "https://dl.fedoraproject.org/pub/epel/epel-release-latest-${MAJOR_VERSION_NUMBER}.noarch.rpm"
		subscription-manager repos --enable "codeready-builder-for-rhel-${MAJOR_VERSION_NUMBER}-$(uname -m)-rpms"
	else
		# Install config-manager before enabling repos — crb enable / dnf config-manager
		# require the dnf-command(config-manager) package on EL10.
		# (Fedora uses dnf5-command(config-manager); EL10 uses the legacy name.)
		dnf install -y epel-release 'dnf-command(config-manager)'
		/usr/bin/crb enable
		dnf config-manager --set-enabled crb
	fi
	dnf config-manager --set-enabled epel

	# Multimedia codecs — negativo17 epel-multimedia (same as upstream
	# bluefin-lts), on BOTH x86_64 legs.
	#
	# The v2 leg used to get `ffmpeg-free` and nothing else patent-encumbered
	# ("no epel-multimedia for x86_64_v2"), which shipped flagship images
	# that could not decode H.264/H.265 at all. The actual obstacle was only
	# the repo file's $basearch: negativo17 publishes no x86_64_v2 tree
	# (measured: .../epel-10/x86_64_v2/repodata/repomd.xml is 404 while the
	# x86_64 path is 200), so on a v2 image the baseurl resolved to a 404 and
	# skip_if_unavailable made the whole repo vanish. The v2 leg has always
	# installed plain-x86_64 payloads regardless — ffmpeg-free exists only as
	# EPEL's x86_64 build — so pin the basearch and install the same full set
	# everywhere. If the depsolver ever disagrees on v2, the build fails
	# loudly, which beats silently shipping a no-H.264 image.
	#
	# Written with curl+sed rather than `dnf config-manager` so the repo
	# state is identical text on every EL10 base and there is no dnf4/dnf5
	# syntax split to carry.
	# --retry alone skips connection failures (curl exit 7), which is what an
	# outage at negativo17.org looks like; --retry-all-errors covers them.
	#
	# When the site stays down, RPM Fusion supplies the codecs (tunaOS#6060:
	# negativo17.org refused every connection and no EL10 image could build).
	# Its repository has mirrors. The key is committed, so the packages stay
	# verified without a key download. Only the source changes: the install
	# below is strict and the decoder check after it covers both sources.
	multimedia_repo=epel-multimedia
	if curl --retry 5 --retry-delay 5 --retry-all-errors --connect-timeout 20 --max-time 60 -fsSL https://negativo17.org/repos/epel-multimedia.repo \
		-o /etc/yum.repos.d/epel-multimedia.repo; then
		multimedia_packages=(ffmpeg libavcodec)
	else
		echo "::warning title=EL10 codecs from RPM Fusion::negativo17.org does not answer; ffmpeg comes from RPM Fusion for this build (tunaOS#6060)"
		rm -f /etc/yum.repos.d/epel-multimedia.repo
		multimedia_repo=rpmfusion-free-updates
		multimedia_packages=(ffmpeg ffmpeg-libs gstreamer1-plugins-bad-freeworld)
		install -Dm0644 /run/context/build_scripts/keys/RPM-GPG-KEY-rpmfusion-free-el-10 \
			/etc/pki/rpm-gpg/RPM-GPG-KEY-rpmfusion-free-el-10
		cat >/etc/yum.repos.d/rpmfusion-free-updates.repo <<'EOF'
[rpmfusion-free-updates]
name=RPM Fusion for EL 10 - Free - Updates
metalink=https://mirrors.rpmfusion.org/metalink?repo=free-el-updates-released-10&arch=$basearch
enabled=1
gpgcheck=1
gpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-rpmfusion-free-el-10
EOF
	fi
	multimedia_repo_file="/etc/yum.repos.d/${multimedia_repo}.repo"
	# Disabled at rest; enabled per-transaction below (previous behavior).
	sed -i 's/^enabled=1/enabled=0/' "$multimedia_repo_file"
	# Disable fastestmirror for this repo to avoid corrupted mirrors
	sed -i "/^\[${multimedia_repo}\]\$/a fastestmirror=0" "$multimedia_repo_file"
	if is_x86_64_v2; then
		# $basearch is a dnf repo variable, not a shell one
		# shellcheck disable=SC2016
		sed -i -e 's|/\$basearch/|/x86_64/|' -e 's|arch=\$basearch|arch=x86_64|' "$multimedia_repo_file"
	fi

	# gstreamer1-plugins-ugly and gstreamer1-plugin-libav are the two that
	# make GStreamer applications (totem, thumbnailers, anything WebKit)
	# actually decode H.264/H.265 — libgstlibav.so routes through the full
	# negativo17 libavcodec installed here. Both names measured present in
	# the epel-10 repodata. The build contract asserts the result
	# (verify-desktop-experience.sh codec baseline).
	dnf_retry -y install --enablerepo="$multimedia_repo" \
		"${multimedia_packages[@]}" \
		@multimedia \
		gstreamer1-plugins-bad-free \
		gstreamer1-plugins-bad-free-libs \
		gstreamer1-plugins-good \
		gstreamer1-plugins-base \
		gstreamer1-plugins-ugly \
		gstreamer1-plugin-libav \
		lame \
		lame-libs \
		libjxl \
		ffmpegthumbnailer

	# EPEL's ffmpeg-free is a free build without these two decoders. Stop
	# here, not in the desktop stage. No pipe into `grep -q`: it closes early
	# and pipefail reports a failure.
	decoders="$(ffmpeg -hide_banner -decoders)"
	for codec in h264 hevc; do
		if ! grep -q " ${codec} " <<<"$decoders"; then
			echo "ERROR: ffmpeg from ${multimedia_repo} cannot decode ${codec}" >&2
			exit 1
		fi
	done

	if [[ $IS_ALMALINUX == true ]] && [ "$MAJOR_VERSION_NUMBER" -ge 9 ]; then
		dnf swap -y coreutils-single coreutils
	fi

	# Common desktop packages (shared between GNOME and KDE) — single
	# transaction. Pulls from EPEL (gum, distrobox, fastfetch, glow) so
	# wrapped in dnf_retry to absorb mirror flakes.
	# gcc + gcc-c++ required by Homebrew formulae that build from source.
	dnf_retry -y install \
		buildah \
		btrfs-progs \
		distrobox \
		fastfetch \
		flatpak \
		fpaste \
		fwupd \
		dbus-daemon \
		fuse-overlayfs \
		systemd-resolved \
		systemd-container \
		systemd-oomd \
		gcc \
		gcc-c++ \
		plymouth \
		plymouth-system-theme \
		plymouth-plugin-script \
		libcamera-v4l2 \
		libcamera-gstreamer \
		libcamera-tools \
		system-reinstall-bootc \
		powertop \
		tuned-ppd \
		fzf \
		glow \
		wl-clipboard \
		gum \
		xhost \
		unzip

	if [[ -n "${alma_edits:-}" ]]; then
		base_edits_restore "$alma_edits"
		rm -rf "$alma_edits"
		# tunaOS#6079: these transactions can replace selinux-policy, and the
		# base flavor has no later step that moves its modules into the store.
		/run/context/build_scripts/selinux-policy-store.sh
		/run/context/build_scripts/checks/verify-selinux-policy-store.sh
		# The home label check runs here too: the base flavor has no later one.
		/run/context/build_scripts/selinux-home-labels.sh
		/run/context/build_scripts/checks/verify-selinux-home-labels.sh
	fi
fi

dnf -y remove console-login-helper-messages setroubleshoot || true

# Install uupd and its upstream units from the pinned GitHub release.
/run/context/build_scripts/install-uupd.sh
printf "::endgroup::\n"
