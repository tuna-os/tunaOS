#!/usr/bin/env bash
# customize-live.sh — tacklebox live_customize entrypoint for TunaOS ISOs.
#
# Runs inside a container of the flavor's bootc image before tacklebox
# squashes it (CAP_SYS_ADMIN + network; cwd = this directory). Everything
# here lands in the live squashfs ONLY — installed systems never see it.
# Pattern: projectbluefin/dakota-iso configure-live.sh.
#
# Responsibilities:
#   1. Detect the desktop from the image's session files
#   2. Source the desktop adapter (desktop-<D>.sh): autologin, no-sleep, pinning
#   3. Pre-install the desktop-matched installer Flatpak into the squash
#   4. fisherman symlink + polkit setup so the live session installs
#      without password prompts
#   5. Installer offline-stores config

set -exo pipefail

write_live_source_metadata() {
	local root="${TUNA_SESSION_ROOT:-}"
	local metadata_dir="${root}/etc/tunaos"
	mkdir -p "${metadata_dir}"
	cat >"${metadata_dir}/live-installer-info" <<INFOEOF
# Written by tunaOS customize-live.sh: the installer payload in this squash.
INSTALLER_APP=${INSTALLER_APP}
INSTALLER_REVISION=${INSTALLER_REVISION}
INSTALLER_BUNDLE_SHA256=${INSTALLER_BUNDLE_SHA256}
INFOEOF

	python3 - "${metadata_dir}/live-source.json" "${INSTALLER_APP}" "${INSTALLER_REVISION}" "${INSTALLER_BUNDLE_SHA256}" <<'PYEOF'
import json
import os
import sys

path, installer_app, installer_revision, installer_bundle_sha256 = sys.argv[1:5]
metadata = {
    "base_image": os.environ.get("TUNA_LIVE_BASE_IMAGE", "unknown"),
    "base_digest": os.environ.get("TUNA_LIVE_BASE_DIGEST", "unknown"),
    "platform": os.environ.get("TUNA_LIVE_PLATFORM", "unknown"),
    "installer_app_id": installer_app,
    "installer_revision": installer_revision,
    "installer_bundle_sha256": installer_bundle_sha256,
}
with open(path, "w") as metadata_file:
    json.dump(metadata, metadata_file, indent=2)
    metadata_file.write("\n")
PYEOF
	echo "customize-live: installer ${INSTALLER_APP}@${INSTALLER_REVISION} (bundle ${INSTALLER_BUNDLE_SHA256})"
	echo "customize-live: source metadata written to ${metadata_dir}/live-source.json"
}

installer_flatpak_arch_for_arch() {
	case "${1,,}" in
	x86_64 | amd64 | linux/amd64 | linux/amd64/v2)
		printf '%s\n' "x86_64"
		;;
	aarch64 | arm64 | linux/arm64)
		printf '%s\n' "aarch64"
		;;
	*)
		echo "customize-live: unsupported installer architecture: $1" >&2
		return 2
		;;
	esac
}

installer_asset_for_arch() {
	local _flatpak_arch
	_flatpak_arch="$(installer_flatpak_arch_for_arch "$1")" || return $?
	case "${_flatpak_arch}" in
	x86_64)
		printf '%s\n' "org.bootcinstaller.Installer.flatpak"
		;;
	aarch64)
		printf '%s\n' "org.bootcinstaller.Installer-aarch64.flatpak"
		;;
	esac
}

# Behavior probe for the architecture-specific release asset. Unlike the
# metadata-only mode below, this performs no filesystem mutation.
if [[ "${TUNA_ASSET_NAME_ONLY:-0}" == "1" ]]; then
	installer_asset_for_arch "${TUNA_INSTALLER_ARCH:-$(uname -m)}"
	exit 0
fi

# Test hook: exercise metadata output without mutating a host image or
# requiring flatpak/podman. TUNA_SESSION_ROOT must point at a disposable root.
if [[ "${TUNA_METADATA_ONLY:-0}" == "1" ]]; then
	: "${TUNA_SESSION_ROOT:?TUNA_SESSION_ROOT is required in metadata-only mode}"
	INSTALLER_APP="${TUNA_INSTALLER_APP:?TUNA_INSTALLER_APP is required in metadata-only mode}"
	INSTALLER_REVISION="${TUNA_INSTALLER_REVISION:-unknown}"
	INSTALLER_BUNDLE_SHA256="${TUNA_INSTALLER_BUNDLE_SHA256:-unknown}"
	write_live_source_metadata
	exit 0
fi
# Every live customization must target the image root supplied by tacklebox.
# An unset root would otherwise create host-side /etc markers when a caller
# invokes this script outside the container contract.
if [[ -z "${TUNA_SESSION_ROOT:-}" ]]; then
	echo "customize-live: TUNA_SESSION_ROOT is required" >&2
	exit 1
fi
# This persistent live-only marker survives /run becoming a tmpfs at boot.
mkdir -p "${TUNA_SESSION_ROOT:-}/etc/tunaos"
touch "${TUNA_SESSION_ROOT:-}/etc/tunaos/live-session"
# The installer backend's live-ISO flag: an empty sentinel alongside the
# live-session marker above, so fisherman's bootc path can tell live media
# (install the running squash's payload) from a containerized invocation
# without probing for session files.
mkdir -p "${TUNA_SESSION_ROOT:-}/etc/bootc-installer"
touch "${TUNA_SESSION_ROOT:-}/etc/bootc-installer/live-iso-mode"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# repo.tunaos.org is gone (docs/adr/0019-packages-from-ghcr.md); published
# images still name it in their repo files. When the caller runs the GHCR
# package shim and gives its address, resolve the build-time shim name to it
# (the container's /etc/hosts is not part of the image) and point the repo
# files at the shim so dnf works. The EXIT hook writes the canonical URLs
# back, so every exit path (detect-only, failure, success) ships them.
# TUNA_REPO_HOSTS_FILE is a test hook; the container's own file is /etc/hosts.
_repo_shim_restore() {
	[[ -n "${TUNA_REPO_SHIM_ADDR:-}" ]] || return 0
	tunaos_repo_restore "${TUNA_SESSION_ROOT}"
}
if [[ -n "${TUNA_REPO_SHIM_ADDR:-}" ]]; then
	# shellcheck source=/dev/null
	source "${SCRIPT_DIR}/tunaos-repo.sh"
	echo "${TUNA_REPO_SHIM_ADDR} ${TUNAOS_REPO_BUILD_HOST}" >>"${TUNA_REPO_HOSTS_FILE:-/etc/hosts}"
	export TUNAOS_REPO_SHIM_PRESENT=1
	trap _repo_shim_restore EXIT
	tunaos_repo_activate "${TUNA_SESSION_ROOT}"
fi

# ── 1. Desktop detection ──────────────────────────────────────────────────────
# TUNA_SESSION_ROOT lets the bats tests point detection at a fake root.
_SR="${TUNA_SESSION_ROOT:-}"
DESKTOP=""
if [[ -f "${_SR}/usr/share/wayland-sessions/plasma.desktop" || -f "${_SR}/usr/share/wayland-sessions/plasmawayland.desktop" ]]; then
	DESKTOP="kde"
elif [[ -f "${_SR}/usr/share/wayland-sessions/niri.desktop" ]]; then
	DESKTOP="niri"
elif [[ -f "${_SR}/usr/share/wayland-sessions/cosmic.desktop" ]]; then
	DESKTOP="cosmic"
elif compgen -G "${_SR}/usr/share/xsessions/xfce*.desktop" >/dev/null ||
	compgen -G "${_SR}/usr/share/wayland-sessions/xfce*.desktop" >/dev/null; then
	DESKTOP="xfce"
elif [[ -f "${_SR}/usr/share/wayland-sessions/pantheon-wayland.desktop" ||
	-f "${_SR}/usr/share/xsessions/pantheon.desktop" ]]; then
	# Pantheon had NO branch here, and DESKTOP defaults to "gnome" — so
	# gurnard:pantheon ran desktop-gnome.sh, which writes GDM autologin. That
	# image ships NO gdm: lightdm is the only display manager and
	# display-manager.service points at it. MEASURED on the published
	# gurnard-pantheon ISO: /etc/gdm/custom.conf is present with
	# AutomaticLogin=liveuser, lightdm has no autologin, liveuser exists, and
	# the live session never starts — a black screen on every frame of three
	# harness runs. The account was fine; nothing logged it in.
	DESKTOP="pantheon"
elif compgen -G "${_SR}/usr/share/wayland-sessions/*gnome*.desktop" >/dev/null ||
	compgen -G "${_SR}/usr/share/xsessions/*gnome*.desktop" >/dev/null ||
	compgen -G "${_SR}/usr/share/wayland-sessions/ubuntu*.desktop" >/dev/null ||
	compgen -G "${_SR}/usr/share/wayland-sessions/tuna*.desktop" >/dev/null; then
	# GNOME is a positive match, not the default (#2536). The globs are the
	# ones verify-desktop-experience.sh already requires of a GNOME image:
	# Ubuntu names its session ubuntu.desktop, and Tuna images are GDM-based
	# and ship tuna*.desktop beside the (hidden) GNOME sessions.
	DESKTOP="gnome"
else
	# An unrecognised image must not become GNOME: every adapter after this
	# point assumes the desktop is the one that was detected (the Pantheon
	# black-screen above is what a wrong default costs).
	echo "ERROR: customize-live: no known desktop session in ${_SR}/usr/share/{wayland-sessions,xsessions}:" >&2
	find "${_SR}/usr/share/wayland-sessions" "${_SR}/usr/share/xsessions" -maxdepth 1 -name '*.desktop' 2>/dev/null |
		sort >&2 || true
	echo "ERROR: add a detection branch and a desktop-<name>.sh adapter for this desktop." >&2
	exit 1
fi
echo "customize-live: detected desktop=${DESKTOP}"

case "${DESKTOP}" in
kde) INSTALLER_APP="org.tunaos.InstallerKde" ;;
niri) INSTALLER_APP="org.tunaos.InstallerNiri" ;;
cosmic) INSTALLER_APP="org.tunaos.InstallerCosmic" ;;
xfce) INSTALLER_APP="org.tunaos.InstallerXfce" ;;
# pantheon has no TunaOS-branded frontend fork either; it takes upstream
# bootc-installer, the same as gnome.
pantheon) INSTALLER_APP="org.bootcinstaller.Installer" ;;
# gnome has no TunaOS-branded frontend fork; ship upstream bootc-installer
# directly, fetched the same way projectbluefin/dakota-iso does it (see
# install-flatpaks.sh there). No installer comes from a Flatpak remote.
gnome) INSTALLER_APP="org.bootcinstaller.Installer" ;;
*)
	echo "ERROR: customize-live: no installer app mapped for desktop '${DESKTOP}'" >&2
	exit 1
	;;
esac

# Provenance captured during the pre-install below and recorded in
# /etc/tunaos/live-installer-info + /etc/tunaos/live-source.json, so the
# overlay carries its own installer receipt (the workflow mirrors the app
# id and revision into OCI labels from the same values).
INSTALLER_ARCH="$(installer_flatpak_arch_for_arch "${TUNA_INSTALLER_ARCH:-$(uname -m)}")"
INSTALLER_REVISION="${TUNA_INSTALLER_REVISION:-unknown}"
INSTALLER_BUNDLE_SHA256="unknown"

# Test hook: report detection and stop before the desktop adapter and remaining
# live-system setup. The live-media markers above are already part of the
# detection contract and are intentionally retained for this mode.
if [[ "${TUNA_DETECT_ONLY:-0}" == "1" ]]; then
	echo "DETECTED ${DESKTOP} ${INSTALLER_APP:-none}"
	exit 0
fi

# ── 1a. Project identity ─────────────────────────────────────────────────────
# The image carries the identity adapter generated from tunaos.toml
# (build_scripts/90-image-info.sh persists it); the project name, documentation
# and Flatpak remote below come from it, so this script names no project of its
# own. No fallback: an image without it was not built by this tree.
_identity_env="${_SR}/usr/share/tunaos/identity-config.env"
if [[ ! -r "${_identity_env}" ]]; then
	echo "ERROR: ${_identity_env} is missing; the image predates the identity adapter" >&2
	exit 1
fi
# shellcheck source=/dev/null
source "${_identity_env}"
: "${TUNAOS_PROJECT_NAME:?identity-config.env does not define TUNAOS_PROJECT_NAME}"

# ── 1b. Live user ────────────────────────────────────────────────────────────
# No TunaOS image ships livesys-scripts, so nothing creates the account the
# desktop adapters autologin to — bake it into the squash instead (pattern:
# projectbluefin/dakota-iso configure-live.sh). Installed systems never see
# this: live squash only.
#
# GNOME Initial Setup creates the first account on an INSTALLED system, which
# is why the GNOME images ship it. On the live session it would cover the
# installer. On Ubuntu it runs at the first login of any user ("Welcome to
# Grouper!", iso-builder run 42171064121) and, once the done stamp exists, it
# runs a second upgrade pass until gnome-initial-setup/upgrade-<release>-done
# does too (run 42193699214: the done stamp alone swapped one welcome page
# for the other). The stamp names are read from the unit so a new release
# needs no edit. /etc/skel is read when useradd creates the home, so the
# stamps have to exist first. Live squash only.
install -d /etc/skel/.config/gnome-initial-setup
echo yes >/etc/skel/.config/gnome-initial-setup-done
while read -r _stamp; do
	[[ -n "${_stamp}" ]] && : >"/etc/skel/.config/${_stamp}"
done < <(sed -n 's|^ConditionPathExists=!%E/\(gnome-initial-setup/.*-done\)$|\1|p' \
	/usr/lib/systemd/user/gnome-initial-setup-upgrade-login.service 2>/dev/null)
#
# uid 1000 is free on *most* bootc images, but not all — grouper ships a
# packaged user there, and the unconditional `--uid 1000` failed the whole
# overlay build with "useradd: UID 1000 is not unique" (exit 4). Ask for
# 1000 when it is free (desktop sessions and flatpak expect it) and let
# useradd pick otherwise; nothing here depends on the exact number.
if ! getent passwd liveuser >/dev/null; then
	# bootc images ship /home as a symlink to var/home, but /var is empty in
	# the container layer, so useradd --create-home follows the symlink to a
	# directory that does not exist and dies:
	#
	#   useradd: cannot create directory /home        (exit 12)
	#
	# That is what actually broke the marlin:kde overlay — misread as a
	# transient registry blob error three separate times, because exit 12 was
	# the only thing surfaced. readlink -f resolves a dangling symlink to its
	# intended target, so this materialises whichever base the image means.
	_home_base="$(readlink -f /home 2>/dev/null || echo /home)"
	mkdir -p "${_home_base}"

	_uid_args=()
	getent passwd 1000 >/dev/null || _uid_args=(--uid 1000)
	useradd --create-home "${_uid_args[@]}" --user-group \
		--comment "Live User" --shell /bin/bash liveuser
fi
# An already-present liveuser keeps its home: stamp it too.
_live_home="$(getent passwd liveuser | cut -d: -f6)"
if [[ -n "${_live_home}" && -d "${_live_home}" ]]; then
	install -d -o liveuser -g liveuser "${_live_home}/.config"
	cp -a --no-clobber /etc/skel/.config/. "${_live_home}/.config/"
	chown -R liveuser:liveuser "${_live_home}/.config"
fi
# grouper (Ubuntu) is a real /home that home.mount hides behind a bind of
# /var/home at boot, so a home created under /home never reaches the session:
# GDM answered "No Home Directory" and the session ran without the stamps
# above (iso-builder run 42211253293). Keep a copy where the mount points.
if [[ -n "${_live_home}" && "${_live_home}" != /var/home/* && -d "${_live_home}" ]] &&
	grep -qs '^What=/var/home$' /usr/lib/systemd/system/home.mount /etc/systemd/system/home.mount; then
	mkdir -p /var/home
	rm -rf "/var/home/${_live_home##*/}"
	cp -a "${_live_home}" /var/home/
fi
passwd --delete liveuser >/dev/null 2>&1 || true

# ── 1c. Live networking ──────────────────────────────────────────────────────
# Server-ish bases (grouper/Ubuntu) ship NetworkManager without enabling it,
# leaving the live env with no DHCP at all (bug #17). Enabling here is a
# no-op on variants that already enable it.
if systemctl list-unit-files NetworkManager.service --no-legend 2>/dev/null | grep -q NetworkManager; then
	systemctl enable NetworkManager.service || true
fi
# No connectivity check on live media. The installer works offline, and the
# check's "Limited Connectivity" notification covers the installer's Welcome
# button: bonito-kde (iso-builder run 43819011919) stopped at Welcome with
# "Get started" hidden under the Plasma notification on both legs. The
# installed system keeps the distribution's default.
live_no_connectivity_check() {
	local root="${TUNAOS_LIVE_ROOT:-}"
	mkdir -p "${root}/etc/NetworkManager/conf.d"
	printf '[connectivity]\nenabled=false\n' >"${root}/etc/NetworkManager/conf.d/90-tunaos-live-no-connectivity-check.conf"
}
live_no_connectivity_check

# ── 2. Desktop adapter (autologin, screen-lock, suspend masking) ─────────────
# shellcheck source=/dev/null
source "${SCRIPT_DIR}/desktop-${DESKTOP}.sh"

# ── 2b. containers-storage: offline payload store (tacklebox-built) ─────────
# tacklebox's BuildOfflineStore() assembles an overlay-driver
# containers-storage graphroot of the payload image into
# LiveOS/store.squashfs.img on the ISO. Mount it at
# /var/lib/superiso-store and register it as an additionalimagestore so
# fisherman (bootcViaContainer path) finds it with a `containers-storage:`
# transport ref instead of pulling the same bytes over the network.
# Pattern: projectbluefin/dakota-iso's configure-live.sh, adapted for
# tacklebox's separate-store format.
#
# Use a oneshot service rather than a .mount unit: the escape encoding
# in mount unit filenames (\\x2d for hyphens) has proven fragile across
# systemd versions. A simple ExecStart=mount is more reliable.
STORE_MOUNT="/var/lib/superiso-store"
mkdir -p "$STORE_MOUNT"
cat >/usr/lib/systemd/system/tunaos-offline-store.service <<'UNITEOF'
[Unit]
Description=Mount tacklebox offline image store
DefaultDependencies=no
Before=local-fs.target
ConditionPathExists=/run/initramfs/live/LiveOS/store.squashfs.img

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/bin/mount -o ro,nodev /run/initramfs/live/LiveOS/store.squashfs.img /var/lib/superiso-store
ExecStop=/usr/bin/umount /var/lib/superiso-store

[Install]
WantedBy=local-fs.target
UNITEOF
mkdir -p /etc/systemd/system/local-fs.target.wants
ln -sf /usr/lib/systemd/system/tunaos-offline-store.service \
	/etc/systemd/system/local-fs.target.wants/tunaos-offline-store.service

# The base image's /etc/containers/storage.conf may not exist in the
# customize container (bootc images ship uninitialized storage), and the
# driver may auto-detect as "btrfs" (EL10 default). The offline store is
# ALWAYS overlay, and additionalimagestores silently ignores stores with
# a different driver. So write the complete primary config.
#
# CORRECTION (tunaOS#881). An earlier version of this comment said "do not
# rely on a storage.conf.d drop-in here", which guarded the wrong direction
# and cost a day of LUKS cells. Writing the primary config is necessary and
# NOT sufficient: containers/storage applies storage.conf.d drop-ins AFTER
# the primary file, and `additionalimagestores` is an array that is REPLACED
# wholesale rather than merged. The base image ships
# /usr/share/containers/storage.conf.d/00-vendor.conf, which sets its own
# additionalimagestores and therefore deletes /var/lib/superiso-store from
# the effective config — while `cat /etc/containers/storage.conf` still
# shows it, which is exactly why this took five hypotheses to find.
# Symptom: `podman images -a` empty on the live root despite the squashfs
# being mounted and a valid overlay graphroot (5493 layer entries).
#
# Hence the drop-in below, and hence it lists BOTH stores: last writer wins
# on an array, so whoever writes last has to enumerate everything, or the
# vendor's own store is what disappears instead.
#
# ...but only the stores that actually exist in this rootfs. The vendor
# store is a Fedora/EL bootc convention; openSUSE (sailfin) ships no
# /usr/lib/containers/storage, and the overlay driver hard-fails on a
# listed store it cannot stat ("overlay: can't stat imageStore dir
# /usr/lib/containers/storage"), which takes down every podman invocation
# in the live root — including fisherman's `podman pull
# containers-storage:<ref>`. Enumerating existing directories only keeps
# the vendor store working where it exists and degrades to the offline
# store alone where it does not.
VENDOR_STORE="/usr/lib/containers/storage"
IMAGE_STORES=("$STORE_MOUNT")
if [[ -d "$VENDOR_STORE" ]]; then
	IMAGE_STORES+=("$VENDOR_STORE")
fi
STORE_LIST="$(printf '"%s", ' "${IMAGE_STORES[@]}")"
STORE_LIST="[${STORE_LIST%, }]"

mkdir -p /etc/containers
cat >/etc/containers/storage.conf <<CONFEOF
[storage]
driver = "overlay"
runroot = "/run/containers/storage"
graphroot = "/var/lib/containers/storage"

[storage.options]
additionalimagestores = ${STORE_LIST}

[storage.options.overlay]
mount_program = "/usr/bin/fuse-overlayfs"
CONFEOF

# Higher-precedence drop-in: /etc drop-ins are applied after /usr/share
# ones, and within a directory in lexical order, so 99- beats the vendor's
# 00-. This is the file that actually decides the effective value.
#
# Chosen over deleting /usr/share/containers/storage.conf.d/00-vendor.conf:
# removing a vendor file makes the live image silently diverge from the
# base, and a base rebuild would restore it without restoring our fix. An
# additive higher-precedence drop-in keeps the vendor's store working (it
# is listed here) and keeps the change visible in one place.
mkdir -p /etc/containers/storage.conf.d
cat >/etc/containers/storage.conf.d/99-tbox-offline-store.conf <<DROPEOF
# Written by tunaOS customize-live.sh — see tunaOS#881.
# Must outrank /usr/share/containers/storage.conf.d/00-vendor.conf, whose
# additionalimagestores REPLACES (not merges with) the primary config's and
# would otherwise drop /var/lib/superiso-store entirely.
# The vendor store is listed too when it exists: array values replace, so
# omitting it here would break the vendor's store the same way.
[storage.options]
additionalimagestores = ${STORE_LIST}
DROPEOF

# DO NOT add /var/lib/superiso-store to /etc/containers/mounts.conf.
#
# An earlier revision did, on the theory that a container gets its /etc from
# the IMAGE and therefore cannot see the store, and that mounts.conf
# "bind-mounts the store into every container podman starts". It does not.
# mounts.conf is containers/common's *subscriptions* mechanism: for a
# directory source it walks the tree, reads every file into memory, and
# writes a full copy into the container's runroot
# (/run/containers/storage/overlay-containers/<id>/userdata/<dest>) before
# bind-mounting that copy. On live media the runroot is a tmpfs, so an entry
# there duplicates the whole payload store into RAM twice over — once as the
# reader's buffers, once as tmpfs pages.
#
# That is what killed sailfin:gnome twice. Run 30730744132: `Out of memory:
# Killed process 2978 (podman) anon-rss:7147396kB` on an 8192 MiB guest, read
# as OCI-copy pressure at the time. Run 30731534696, after the guest grew to
# 10240 MiB and gained swap: `Failed to mount subscriptions, skipping entry in
# /etc/containers/mounts.conf: ... /userdata/var/lib/superiso-store/overlay/
# .../usr/lib/firmware/nvidia/.../gsp-570.144.bin.xz: no space left on
# device`, then the container failed to start at all because /run was full.
#
# It is also unnecessary: fisherman bind-mounts the store itself when a path
# needs it (appendImageStoreArgs in internal/install/bootc.go adds
# `-v /var/lib/superiso-store:/var/lib/superiso-store:ro` plus a generated
# storage.conf), and the composefs path does not need it at all — bootc reads
# the exported OCI layout at /run/fisherman/oci-cache. The storage.conf and
# drop-in above are what the *live root's* podman needs; the container's view
# is fisherman's job.

# Dev/E2E media only: the normal published-image policy keeps SSH disabled.
# tacklebox creates liveuser during boot, so install a oneshot that sets its
# temporary test password after livesys and before the SSH daemon starts.
if [[ -f "${SCRIPT_DIR}/.enable-sshd" ]]; then
	SSH_UNIT=""
	# systemctl enable refuses to operate on a "linked unit file" (a symlink
	# under /usr/lib/systemd/system/, as opposed to an Alias= in [Install]).
	# Debian/Ubuntu's openssh-server ships sshd.service as exactly that kind
	# of compat symlink to the real ssh.service unit — require a real
	# (non-symlink) file so that case falls through to ssh.service below.
	[[ -f /usr/lib/systemd/system/sshd.service && ! -L /usr/lib/systemd/system/sshd.service ]] && SSH_UNIT="sshd.service"
	[[ -z "$SSH_UNIT" && -f /usr/lib/systemd/system/ssh.service ]] && SSH_UNIT="ssh.service"
	if [[ -z "$SSH_UNIT" ]]; then
		echo "ERROR: dev ISO requested but no SSH service is installed" >&2
		exit 1
	fi
	mkdir -p /etc/ssh/sshd_config.d /usr/lib/systemd/system \
		/etc/systemd/system/tunaos-live-ready.service.d
	cat >/etc/ssh/sshd_config.d/90-tunaos-live-e2e.conf <<'EOF'
PasswordAuthentication yes
PermitEmptyPasswords no
EOF
	cat >/usr/lib/systemd/system/tunaos-live-ssh-credentials.service <<EOF
[Unit]
Description=Configure temporary TunaOS live E2E SSH credentials
After=livesys.service
Before=${SSH_UNIT}

[Service]
Type=oneshot
ExecStart=/bin/sh -euxc 'getent passwd liveuser >/dev/null || useradd --create-home --user-group --shell /bin/bash liveuser; echo liveuser:live | chpasswd'
RemainAfterExit=yes
StandardOutput=journal+console
StandardError=journal+console

[Install]
WantedBy=${SSH_UNIT}
EOF
	cat >/etc/systemd/system/tunaos-live-ready.service.d/10-ssh-credentials.conf <<'EOF'
[Unit]
Requires=tunaos-live-ssh-credentials.service
After=tunaos-live-ssh-credentials.service
EOF
	systemctl enable tunaos-live-ssh-credentials.service "$SSH_UNIT"
	# A published image carries a preset that turns SSH off (tunaOS#6031). If the
	# live boot is a first boot, this earlier file keeps the two units on.
	mkdir -p /usr/lib/systemd/system-preset
	printf 'enable %s\n' tunaos-live-ssh-credentials.service "$SSH_UNIT" \
		>/usr/lib/systemd/system-preset/00-tunaos-live-e2e.preset

	# ── Dev-ISO diagnostics dump ──────────────────────────────────────────
	#
	# Everything the harness learns about a live session today it learns from
	# serial markers and a screenshot. When the session simply never starts —
	# marlin:kde: graphical.target inactive, framebuffer stddev exactly 0, a
	# text login on ttyS0 — those say THAT it failed and nothing about why, and
	# the one artifact that would (`journalctl -u sddm`) needs a shell in the
	# guest. On marlin that shell does not exist: sshd accepts and immediately
	# closes over both TCP and vsock, and the harness attaches the serial as a
	# write-only file, so the text login cannot be answered either.
	#
	# So the guest reports on itself. This dumps the display-manager and sshd
	# journals, the failed units, the pending jobs and the autologin config
	# straight to /dev/console — which IS the serial log the harness already
	# captures and uploads as an artifact. Dev/E2E media only, and it runs
	# AFTER the readiness marker, so it can neither gate nor slow a run.
	#
	# Sections are fenced with greppable markers so a failing cell can be
	# triaged from the artifact without booting anything.
	cat >/usr/libexec/tunaos-live-debug <<'DBGEOF'
#!/usr/bin/env bash
# Dump live-session diagnostics to the console (dev/E2E ISOs only).
# Not set -e: a missing unit or command must not stop the remaining sections.
set -u

section() {
	echo "TUNAOS_LIVE_DEBUG_BEGIN $1"
	shift
	"$@" 2>&1 | sed 's/^/| /'
	echo "TUNAOS_LIVE_DEBUG_END"
}

echo "TUNAOS_LIVE_DEBUG_START uptime=$(cut -d. -f1 /proc/uptime)"

# Whichever DM this desktop installed — the unit name differs per desktop
# (sddm / plasmalogin / gdm / greetd / lightdm / cosmic-greeter), and asking
# for all of them is cheaper than detecting.
DMS=(sddm plasmalogin gdm gdm3 greetd lightdm cosmic-greeter display-manager)

section targets systemctl is-active graphical.target multi-user.target display-manager.service
section failed-units systemctl list-units --failed --no-pager --no-legend
section pending-jobs systemctl list-jobs --no-pager --no-legend
section sessions loginctl list-sessions --no-legend

for dm in "${DMS[@]}"; do
	systemctl list-unit-files "${dm}.service" --no-legend 2>/dev/null | grep -q . || continue
	section "dm-status-${dm}" systemctl status --no-pager --full "${dm}.service"
	section "dm-journal-${dm}" journalctl -b --no-pager -n 60 -u "${dm}.service"
done

# sshd: the harness's own way into the guest, and on marlin it accepts and
# then closes every connection. Both unit names, same reason as above.
for unit in sshd ssh sshd@ systemd-ssh-generator; do
	systemctl list-unit-files "${unit}*" --no-legend 2>/dev/null | grep -q . || continue
	section "ssh-journal-${unit}" journalctl -b --no-pager -n 40 -u "${unit}*"
done
section ssh-listeners ss -lntp
section ssh-config sshd -T
section ssh-hostkeys ls -l /etc/ssh/

section autologin-conf sh -c 'cat /etc/sddm.conf.d/*.conf /etc/plasmalogin.conf.d/*.conf 2>/dev/null'
section sessions-available sh -c 'ls /usr/share/wayland-sessions/ /usr/share/xsessions/ 2>/dev/null'
section drm sh -c 'ls -l /dev/dri 2>&1; journalctl -b --no-pager -n 20 -k -g "drm|virtio"'
section compositors sh -c 'pgrep -a "kwin_wayland|plasmashell|gnome-shell|cosmic-comp|niri|xfwl4|Xorg" || echo "no compositor process"'
section installer sh -c 'pgrep -a flatpak || echo "no flatpak process"'

echo "TUNAOS_LIVE_DEBUG_DONE"
DBGEOF
	chmod 0755 /usr/libexec/tunaos-live-debug

	cat >/usr/lib/systemd/system/tunaos-live-debug.service <<'DBGUNITEOF'
[Unit]
Description=Dump live-session diagnostics to the console (dev/E2E ISOs only)
# No ordering on tunaos-live-ready.service, deliberately, and this is the
# whole design. That unit is After=NetworkManager-wait-online.service (90s
# default timeout) and on a marlin:kde boot where the live session never
# starts it had not emitted its marker minutes in — so a diagnostic ordered
# behind it stays silent in exactly the failure it exists to explain. Same
# rule tunaos-live-ready.service states about itself: "it must speak loudest
# when the rest of the boot is failing."
#
# Driven by tunaos-live-debug.timer instead of any target, so nothing in the
# boot can gate it.

[Service]
Type=oneshot
ExecStart=/usr/libexec/tunaos-live-debug
# StandardOutput=tty + TTYPath, not journal+console: in headless QEMU
# (-display none) /dev/console is NOT the serial port, which is why
# tunaos-live-ready.service writes to /dev/ttyS0 directly. A console-routed
# dump would never reach the serial log the harness captures.
StandardOutput=tty
TTYPath=/dev/ttyS0
StandardError=tty
RemainAfterExit=yes
TimeoutStartSec=300
DBGUNITEOF

	cat >/usr/lib/systemd/system/tunaos-live-debug.timer <<'DBGTIMEREOF'
[Unit]
Description=Dump live-session diagnostics shortly after boot (dev/E2E ISOs only)

[Timer]
# 40s in: late enough that the display manager has tried and logged, early
# enough that the harness is still running (it gives up on paint at 120s).
OnBootSec=40s
AccuracySec=1s

[Install]
WantedBy=timers.target
DBGTIMEREOF
	systemctl enable tunaos-live-debug.timer

	# fisherman (the LUKS/TPM install backend) runs as root over a
	# non-interactive SSH command, so sudo has no TTY to prompt on. Grant
	# liveuser NOPASSWD sudo — dev/E2E media only, matching
	# projectbluefin/dakota-iso's debug=1 live-env setup (liveuser has
	# NOPASSWD sudo there too). Production images never enable sshd, so
	# liveuser never gets a login there.
	#
	# The drop-in authorises a binary that has to BE there. The Fedora and EL
	# bases ship sudo; the openSUSE, Ubuntu and Debian ones do not, and a
	# sudoers file granting rights to a missing binary is completely silent —
	# the ISO builds, the live image boots, and every `sudo` iso-e2e.sh runs in
	# the guest fails with
	#
	#   bash: line 1: sudo: command not found
	#
	# killing the run at `sudo podman load` with no clue where it came from.
	# That was defect 3 of tunaOS#953 on sailfin, fixed by naming sudo in
	# Containerfile.opensuse — and it came back on grouper because the apt
	# bases never got the same line. Assert it here instead, where the
	# assumption is actually made, so the next base to omit sudo fails the ISO
	# build rather than a 20-minute E2E cell.
	if ! command -v sudo >/dev/null 2>&1; then
		echo "ERROR: ENABLE_SSHD=1 grants liveuser NOPASSWD sudo, but this image has no sudo." >&2
		echo "       Add it to this variant's Containerfile base package list." >&2
		exit 1
	fi
	mkdir -p /etc/sudoers.d
	echo 'liveuser ALL=(ALL) NOPASSWD: ALL' >/etc/sudoers.d/90-tunaos-live-e2e
	chmod 0440 /etc/sudoers.d/90-tunaos-live-e2e

	# Same shape, one binary over. The storage.conf and drop-in written above
	# exist so that the live root's PODMAN can see the offline store, and a
	# composefs image cannot be installed without one at all: fisherman's
	# bootcDirect shortcut is unavailable there, so bootc runs inside a
	# container podman starts.
	#
	# guppy had skopeo (bootc's containers-image-proxy) and no podman, which
	# looks close enough to be missed. It is not: every store probe answered
	# `sudo: podman: command not found`, the harness read a store that holds the
	# image as empty, and the cell died 2h30m in on the SSH image transfer that
	# is its last resort. guppy:gnome, LUKS run 31134373523.
	#
	# Fatal here rather than a warning, and only on ENABLE_SSHD media, for the
	# same reason as sudo above: this is the dev/E2E ISO, the assumption is made
	# right here, and 10 seconds of ISO build is a better place to learn it than
	# hour three of a matrix cell.
	if ! command -v podman >/dev/null 2>&1; then
		echo "ERROR: this image has no podman, but the offline image store above" >&2
		echo "       is configured for one and the composefs install path runs" >&2
		echo "       bootc inside a container." >&2
		echo "       Add it to this variant's Containerfile base package list." >&2
		exit 1
	fi
fi

# ── 3. Pre-install the installer Flatpak into the live squash ────────────────
# dbus is needed for flatpak's system helper inside the build container.
if [[ -n "${INSTALLER_APP}" ]]; then
	# Minimal containers (grouper/apt in particular) have no locale beyond
	# POSIX/C, which is strictly ASCII. glib's path handling requires a
	# UTF-8-capable locale even for ASCII paths in this codepath — without
	# one, flatpak fails with "Pathname can't be converted from UTF-8 to
	# current locale." C.UTF-8 is a built-in glibc locale, no locale-gen
	# needed, present on both apt and dnf bases.
	export LANG=C.UTF-8
	export LC_ALL=C.UTF-8
	# bootc images intentionally ship an uninitialized machine-id.  Flatpak
	# starts a private D-Bus client during live-image customization, however,
	# and refuses to do so without a valid ID.  This only mutates the ephemeral
	# live squashfs; installed systems still receive their own machine-id.
	# Several bootc bases make /root a symlink into /var, whose target is not
	# mounted in tacklebox's customization container. Give D-Bus/Flatpak a
	# disposable, always-writable home instead of assuming /root exists.
	export HOME=/tmp/tuna-live-customize
	export XDG_CACHE_HOME="${HOME}/.cache"
	mkdir -p "${XDG_CACHE_HOME}" /run/dbus
	if [[ ! -s /etc/machine-id ]] || grep -qx 'uninitialized' /etc/machine-id; then
		rm -f /etc/machine-id
		# systemd-machine-id-setup (core systemd, always present) rather than
		# dbus-uuidgen — some flavors (niri, cosmic) don't pull in the dbus
		# package that ships dbus-uuidgen, but every systemd-based image has
		# systemd-machine-id-setup.
		systemd-machine-id-setup
	fi

	# Modern desktop images ship dbus-broker as the bus implementation and no
	# longer pull in the classic `dbus-daemon` binary (nor dbus-run-session — see
	# the machine-id note above). flatpak still needs a real bus for both the
	# system helper and its session connection, so make sure the binary exists
	# rather than assuming it: every cosmic flavor plus sailfin/grouper/guppy/
	# marlin died here with "dbus-daemon: command not found" (exit 127) while the
	# 20 images that happen to ship it built fine.
	ensure_dbus_daemon() {
		command -v dbus-daemon >/dev/null 2>&1 && return 0
		echo "dbus-daemon missing; installing the classic bus for the customize step"
		if command -v dnf5 >/dev/null 2>&1; then
			dnf5 install -y dbus-daemon || dnf5 install -y dbus
		elif command -v dnf >/dev/null 2>&1; then
			dnf install -y dbus-daemon || dnf install -y dbus
		elif command -v zypper >/dev/null 2>&1; then
			zypper --non-interactive install -y dbus-1-daemon || zypper --non-interactive install -y dbus-1
		elif command -v pacman >/dev/null 2>&1; then
			pacman -Sy --noconfirm --needed dbus
		elif command -v apt-get >/dev/null 2>&1; then
			apt-get update -qq && apt-get install -y --no-install-recommends dbus
		elif command -v apk >/dev/null 2>&1; then
			apk add --no-cache dbus
		fi
		command -v dbus-daemon >/dev/null 2>&1 || {
			echo "ERROR: dbus-daemon unavailable and could not be installed; flatpak preinstall would fail" >&2
			return 1
		}
	}

	# A forked bus OUTLIVES this script. If it inherits this script's stdout
	# and stderr it keeps the build's output pipe OPEN, so a failure below does
	# not end the build -- it wedges whatever is reading that pipe.
	#
	# Measured on iso-e2e run 32866334376 (hummingbird:base): ensure_flatpak
	# printed its error and exited 1 at 15:35:46, and the step then produced not
	# one further line until the 60-minute timeout killed it at 16:32:26. Three
	# and a half minutes of correct, specific diagnosis became an hour of dead
	# air, and the failure GitHub reported was "has timed out after 60 minutes"
	# rather than "flatpak not installed".
	#
	# The cost is more than a confusing message: build_artifacts_s2 allows an
	# ISO cell 90 minutes, so ANY failure below this line -- today's missing
	# flatpak, or whatever fails next once flatpak lands -- burns the cell's
	# whole budget and then misattributes itself to a timeout.
	#
	# Two changes, and the redirection is the load-bearing one. Sending the
	# daemons' output to /dev/null means they cannot hold the pipe no matter how
	# long they live. The pidfiles are hygiene on top: reap them on the way out
	# rather than leaving buses running in the layer.
	#
	# Deliberately NOT `--print-pid` through a command substitution: `$( )` waits
	# for the pipe to close, which is the very thing a forked daemon holds, so
	# capturing the pid that way hangs the script AT THE FORK -- earlier and
	# harder than the bug being fixed. That is not hypothetical; it is what the
	# first version of this did, and tests/test_a_failing_live_customize_fails_fast.py
	# caught it.
	_live_bus_pidfiles=()
	_reap_live_buses() {
		local _f _pid
		for _f in ${_live_bus_pidfiles[@]+"${_live_bus_pidfiles[@]}"}; do
			[[ -s "$_f" ]] || continue
			read -r _pid <"$_f" || continue
			[[ -n "${_pid//[!0-9]/}" ]] || continue
			kill "$_pid" 2>/dev/null || true
		done
		# This EXIT trap replaces the shim one set at the top of the script.
		_repo_shim_restore
	}
	trap _reap_live_buses EXIT

	#
	# And NOT `--pidfile=FILE` either: dbus-daemon has no such option. Its
	# only pidfile switch is `--nopidfile`; a pidfile path is config-file
	# syntax. `dbus-daemon --fork --pidfile=/x` is a usage error, exit 1,
	# with the usage text on the stderr this helper discards -- so the
	# first version of THIS fix started no bus at all, and every live
	# customize since 2026-08-25 died here (runs 32875192246, 33594824101;
	# the fake bus in tests/test_a_failing_live_customize_fails_fast.py
	# honoured the option the real binary rejects). `--print-pid=3` writes
	# the daemon's pid to fd 3, which is opened on the pidfile: a file, not
	# a pipe, so nothing waits on it and nothing holds it open.
	_start_bus() {
		local _pidfile="$1"
		shift
		_live_bus_pidfiles+=("$_pidfile")
		dbus-daemon "$@" --fork --nopidfile --print-pid=3 3>"$_pidfile" >/dev/null 2>&1
	}

	mkdir -p /var/lib/dbus
	ln -sf /etc/machine-id /var/lib/dbus/machine-id
	ensure_dbus_daemon
	_start_bus /tmp/live-system-bus.pid --system || true

	# grouper (Ubuntu/apt) and bonito-rawhide (Fedora/dnf) don't ship flatpak
	# in their base image, so the pre-install below always died with "flatpak
	# not installed" (tunaOS#1397). Same failure shape as ensure_dbus_daemon
	# above: try the flatpak package on whichever package manager is present
	# before giving up, rather than failing every live-customize run for
	# these bases outright. Portage (guppy/Gentoo) is deliberately not in this
	# list — emerge is a compile-from-source install with no timeout budget
	# here and no precedent in this file; guppy keeps failing loud below until
	# someone verifies an emerge-based install is safe to add.
	ensure_flatpak() {
		command -v flatpak >/dev/null 2>&1 && return 0
		echo "flatpak missing; installing it for the customize step"
		if command -v dnf5 >/dev/null 2>&1; then
			dnf5 install -y flatpak
		elif command -v dnf >/dev/null 2>&1; then
			dnf install -y flatpak
		elif command -v zypper >/dev/null 2>&1; then
			zypper --non-interactive install -y flatpak
		elif command -v pacman >/dev/null 2>&1; then
			pacman -Sy --noconfirm --needed flatpak
		elif command -v apt-get >/dev/null 2>&1; then
			apt-get update -qq && apt-get install -y --no-install-recommends flatpak
		fi
		command -v flatpak >/dev/null 2>&1
	}

	if ! ensure_flatpak; then
		echo "ERROR: flatpak not installed and could not be installed; cannot pre-install ${INSTALLER_APP}" >&2
		exit 1
	fi

	# polkit is a hard runtime dependency of the live installer, twice over,
	# and the apt path above drops it. Ubuntu's flatpak only *Recommends*
	# polkitd, so `--no-install-recommends flatpak` on grouper leaves a live
	# image with no polkit daemon at all. MEASURED on the grouper COSMIC pilot
	# ISO (iso-builder diag run 42689145647, tunaOS#4459), as liveuser inside
	# the running session:
	#
	#   $ flatpak run org.tunaos.InstallerCosmic
	#   error: Not allowed to query parental controls data for user 1000
	#
	# Ubuntu builds flatpak against libmalcontent, so every `flatpak run` asks
	# accounts-daemon for the user's app filter, and accounts-daemon authorizes
	# that read through polkit. With org.freedesktop.PolicyKit1 not provided by
	# any .service file the answer is PermissionDenied and flatpak refuses to
	# start the app: the autostart unit exits 1 in ~200ms and the desktop
	# comes up with no installer. grouper:gnome escaped only because
	# ubuntu-desktop-minimal pulls polkitd in on its own.
	#
	# The second reason is the escalation itself: the frontends run
	# `flatpak-spawn --host pkexec /usr/local/bin/fisherman`, and the policy
	# and rules this script writes in 4b are inert without a polkit daemon and
	# a pkexec binary. Debian/Ubuntu split those into polkitd and pkexec, and
	# openSUSE moved pkexec out of `polkit` into its own `pkexec` package
	# (boo#1202126); the rpm and pacman bases ship both in one `polkit`.
	# No sailfin package list installs it, and the sailfin GNOME installer
	# exits seconds after Confirm on both strict legs with "The installer
	# exited unexpectedly" (iso-builder runs 42794477451 and 42849970356):
	# bootc-installer's message when fisherman's log has no "fatal:" line,
	# which is what `pkexec: command not found` produces.
	#
	# TUNA_POLKIT_ROOT only exists so tests can point the service-file check
	# at a scratch tree; in the build it is unset and the check reads /.
	ensure_polkit() {
		local _svc="${TUNA_POLKIT_ROOT:-}/usr/share/dbus-1/system-services/org.freedesktop.PolicyKit1.service"
		if command -v pkexec >/dev/null 2>&1 && [[ -f "${_svc}" ]]; then
			return 0
		fi
		echo "polkit daemon or pkexec missing; installing polkit for the live installer"
		if command -v dnf5 >/dev/null 2>&1; then
			dnf5 install -y polkit
		elif command -v dnf >/dev/null 2>&1; then
			dnf install -y polkit
		elif command -v zypper >/dev/null 2>&1; then
			zypper --non-interactive install -y polkit pkexec
		elif command -v pacman >/dev/null 2>&1; then
			pacman -Sy --noconfirm --needed polkit
		elif command -v apt-get >/dev/null 2>&1; then
			# bootc image stages reset /var, so the Ubuntu bases ship without
			# apt's working directories: apt-get install stops with
			# "Archives directory /var/cache/apt/archives/partial is missing"
			# (grouper:cosmic, 2026-11-09), and after installing it exits 100
			# on "Directory '/var/log/apt/' missing". Recreate all three first,
			# and clean the downloaded .debs out of the overlay afterwards.
			mkdir -p "${TUNA_POLKIT_ROOT:-}/var/cache/apt/archives/partial" \
				"${TUNA_POLKIT_ROOT:-}/var/lib/apt/lists/partial" \
				"${TUNA_POLKIT_ROOT:-}/var/log/apt"
			apt-get update -qq &&
				apt-get install -y --no-install-recommends polkitd pkexec &&
				apt-get clean
		fi
		command -v pkexec >/dev/null 2>&1 && [[ -f "${_svc}" ]]
	}

	if ! ensure_polkit; then
		echo "ERROR: polkit unavailable and could not be installed; ${INSTALLER_APP} cannot start (flatpak parental-controls check) or escalate (pkexec)" >&2
		exit 1
	fi
	# openSUSE's CA bundle is generated under /var, while bootc image stages
	# intentionally reset /var. Rebuild it in the live customization container
	# before Flatpak contacts any HTTPS remote; this is a harmless no-op on
	# other bases and prevents curl/Flatpak certificate error 60 on Sailfin.
	if command -v update-ca-certificates >/dev/null 2>&1; then
		update-ca-certificates || echo "WARN: could not regenerate CA bundle"
	fi

	# The installer apps (the TunaOS frontends and upstream bootc-installer
	# alike) declare a GNOME/KDE/Freedesktop runtime dependency that the local
	# installer repository does not carry — only the apps. `flatpak install`
	# resolves missing runtime refs from any configured remote, so add
	# flathub here too; without it, install fails with "requires the
	# runtime org.gnome.Platform/... which was not found".
	#
	# The image already ships flathub via /etc/flatpak/remotes.d/ (see
	# build_scripts/26-packages-post.sh), so prefer that locally-baked
	# .flatpakrepo — it needs no network. Only fall back to fetching from
	# dl.flathub.org, and never hard-fail the whole ISO build if flathub is
	# unreachable at build time (e.g. IPv6-only egress on a build host):
	# runtime resolution still has the baked remotes.d.
	if [ -f /etc/flatpak/remotes.d/flathub.flatpakrepo ]; then
		flatpak remote-add --system --if-not-exists flathub \
			/etc/flatpak/remotes.d/flathub.flatpakrepo || true
	else
		flatpak remote-add --system --if-not-exists flathub \
			https://dl.flathub.org/repo/flathub.flatpakrepo ||
			echo "WARN: could not add flathub remote (network?); continuing"
	fi
	# Register FlatPark beside Flathub on live media when the image shipped its
	# pinned descriptor (tunaOS#4115), without overwriting user/existing config.
	if [ -f /etc/flatpak/remotes.d/flatpark.flatpakrepo ]; then
		flatpak remote-add --system --if-not-exists flatpark \
			/etc/flatpak/remotes.d/flatpark.flatpakrepo ||
			echo "WARN: could not add flatpark remote; continuing"
	fi

	# Flatpak also opens a session-bus connection even for a system install.
	# The headless tacklebox container has no DISPLAY, so autolaunch cannot
	# create one; provide an explicit short-lived session bus instead. Spun
	# up directly with dbus-daemon (already required above for the system
	# bus) rather than the dbus-run-session wrapper — some flavors (niri,
	# cosmic) don't pull in the package that ships dbus-run-session.
	SESSION_BUS_SOCK="${HOME}/session-bus.sock"
	_start_bus /tmp/live-session-bus.pid --session --address="unix:path=${SESSION_BUS_SOCK}"
	export DBUS_SESSION_BUS_ADDRESS="unix:path=${SESSION_BUS_SOCK}"
	if [[ "${INSTALLER_APP}" == "org.bootcinstaller.Installer" ]]; then
		# gnome: mirrors projectbluefin/dakota-iso's install-flatpaks.sh —
		# download a release bundle and import it into a throwaway local
		# ostree repo. `flatpak install --bundle` in a container build only
		# creates the installer-origin: remote ref, not the deploy/ ref
		# that `flatpak run`/`flatpak list` need; installing from a local
		# file:// remote goes through the full deploy pipeline.
		#
		# The tuna-os fork is required: installer-smoke's readiness assertion
		# depends on the tuna-installer-ready stamp added in bootc-installer#7/#8.
		# The exact release and GitHub-published asset digests are reviewed in
		# image-versions.yaml. fetch-installer-bundle.sh downloads only that
		# immutable tag and fails closed before these bytes reach Flatpak.
		INSTALLER_FLATPAK_FILE="/tmp/bootc-installer.flatpak"
		INSTALLER_VERSIONS_FILE="${SCRIPT_DIR}/image-versions.yaml"
		if [[ ! -f "$INSTALLER_VERSIONS_FILE" ]]; then
			echo "ERROR: live customization payload lacks image-versions.yaml" >&2
			exit 1
		fi
		"${SCRIPT_DIR}/fetch-installer-bundle.sh" \
			"$INSTALLER_VERSIONS_FILE" "$INSTALLER_FLATPAK_FILE" "$INSTALLER_ARCH"
		INSTALLER_LOCAL_REPO="/tmp/installer-local-repo"
		ostree init --repo="${INSTALLER_LOCAL_REPO}" --mode=archive-z2
		flatpak build-import-bundle "${INSTALLER_LOCAL_REPO}" "${INSTALLER_FLATPAK_FILE}"
		# Receipt for the overlay: the exact bytes imported, hashed before the
		# file is removed. A missing sha256sum must not fail an otherwise good
		# install; "unknown" says so honestly downstream.
		INSTALLER_BUNDLE_SHA256="$(sha256sum "${INSTALLER_FLATPAK_FILE}" 2>/dev/null | cut -d' ' -f1 || true)"
		INSTALLER_BUNDLE_SHA256="${INSTALLER_BUNDLE_SHA256:-unknown}"
		rm -f "${INSTALLER_FLATPAK_FILE}"
		flatpak remote-add --system --no-gpg-verify installer-local "file://${INSTALLER_LOCAL_REPO}"
		# On failure, say WHAT THE REMOTES ACTUALLY OFFER. The error flatpak
		# prints names only what was wanted:
		#
		#   error: The application org.bootcinstaller.Installer/x86_64/master
		#   requires the runtime org.gnome.Platform/x86_64/50 which was not found
		#
		# which reads as "flathub is missing" and is not necessarily that. The
		# flathub remote-add immediately above SUCCEEDED in the run that
		# produced this message.
		#
		# skipjack-gnome failed exactly this way in Live ISOs run 32725309736
		# while yellowfin-gnome installed the same app successfully in
		# installer-smoke run 32704425971 an hour earlier. So the runtime is
		# reachable from some bases and not others, and this message cannot
		# tell those apart. Listing the Platform branches each remote actually
		# carries is what separates "no flathub" from "flathub without //50"
		# from "the app wants a branch nobody publishes yet".
		#
		# Diagnostic only, and only on the failure path: it costs nothing when
		# the install works, and every probe is `|| true` so the diagnostic
		# cannot itself become the failure.
		if ! timeout 900 flatpak install --system --noninteractive installer-local "${INSTALLER_APP}"; then
			echo "---- installer flatpak install FAILED; what the remotes offer:"
			echo "-- configured remotes --"
			flatpak remotes --system --columns=name,url 2>&1 | sed "s/^/     /" || true
			# ASK ABOUT THE ONE REF, DO NOT LIST EVERY REMOTE.
			#
			# The first version of this probe ran a bare
			# `flatpak remote-ls --system`, which pulls the FULL index of
			# every configured remote -- flathub included. In run 32728454277
			# the job was killed during exactly that command:
			#
			#   -- org.gnome/org.kde Platform+Sdk branches visible --
			#   + flatpak remote-ls --system --columns=ref
			#   ##[error]The runner has received a shutdown signal.
			#
			# so the listing never printed and the question stayed open. I had
			# written that every probe was `|| true` and so could not become
			# the failure; `|| true` guards a non-zero exit, not a probe that
			# takes long enough to lose the runner. A diagnostic on an error
			# path has to be cheap or it replaces one unanswered failure with
			# another.
			#
			# remote-info names a single ref and answers the actual question in
			# one round trip: present means the runtime IS reachable and the
			# failure is resolution or ordering; absent means the branch is not
			# published on that remote. Bounded, and per-remote so the answer
			# says WHICH remote was asked.
			echo "-- is the required runtime on each remote? --"
			for _rt in org.gnome.Platform//50 org.gnome.Platform//49; do
				printf "     %-10s %-28s " flathub "${_rt}"
				if timeout 60 flatpak remote-info --system flathub "${_rt}" \
					>/dev/null 2>&1; then
					echo "PRESENT"
				else
					echo "absent (or remote unreachable)"
				fi
			done
			echo "-- what the app asks for --"
			timeout 60 flatpak remote-info --system installer-local "${INSTALLER_APP}" 2>&1 |
				grep -iE "runtime|sdk|branch" | sed "s/^/     /" || true

			[[ -f "${SCRIPT_DIR}/.enable-sshd" ]] &&
				echo "WARN: installer flatpak install failed; continuing (dev/e2e ISO)" ||
				exit 1
		fi
		flatpak remote-delete --system --force installer-local || true
		rm -rf "${INSTALLER_LOCAL_REPO}"

	else
		# KDE, Niri, COSMIC and XFCE: the installer is built into the medium
		# from the Flatpak OCI image tuna-os/installer publishes, fetched from
		# GHCR by the manifest digest reviewed in image-versions.yaml
		# (installer_image_digest, tunaOS#4754) and checked blob by blob. No
		# Flatpak remote is used: TunaOS uses no tuna-os remote.
		INSTALLER_LOCAL_REPO="/tmp/installer-local-repo"
		INSTALLER_OCI_DIR="/tmp/installer-oci"
		# BEGIN installer-import
		# flatpak build-import-bundle needs an existing repository. Not every
		# desktop image ships the ostree CLI, so the archive repository is
		# laid out by hand when it is missing (the layout `ostree init` writes).
		init_archive_repo() {
			if command -v ostree >/dev/null 2>&1; then
				ostree init --repo="$1" --mode=archive-z2
				return
			fi
			mkdir -p "$1"/{objects,refs/heads,refs/remotes,refs/mirrors,tmp,state,extensions}
			printf '[core]\nrepo_version=1\nmode=archive-z2\n' >"$1/config"
		}
		# Test lane only (installer-rune-xfce.yml, tunaOS#6612):
		# build-iso-tacklebox.sh stages this marker when
		# TUNAOS_INSTALLER_TEST_BUNDLE is set. Every failure is fatal, on a
		# dev ISO too: a fallback would test the shipped frontend and call it
		# the new one.
		if [[ -f "${SCRIPT_DIR}/.installer-test-bundle" ]]; then
			_test_bundle="${SCRIPT_DIR}/installer-test.flatpak"
			[[ "${INSTALLER_APP}" == org.tunaos.InstallerXfce ]] ||
				{
					echo "ERROR: the installer test bundle is XFCE only, not ${INSTALLER_APP}" >&2
					exit 1
				}
			[[ -s "${_test_bundle}" ]] ||
				{
					echo "ERROR: installer test bundle is missing or empty: ${_test_bundle}" >&2
					exit 1
				}
			init_archive_repo "${INSTALLER_LOCAL_REPO}" || exit 1
			flatpak build-import-bundle "${INSTALLER_LOCAL_REPO}" "${_test_bundle}" || exit 1
			INSTALLER_BUNDLE_SHA256="$(sha256sum "${_test_bundle}" | cut -d' ' -f1)"
			flatpak remote-add --system --no-gpg-verify installer-local "file://${INSTALLER_LOCAL_REPO}" || exit 1
			timeout 900 flatpak install --system --noninteractive -y installer-local "${INSTALLER_APP}" || exit 1
			find "${TUNA_FLATPAK_ROOT:-/var/lib/flatpak}/app/${INSTALLER_APP}" -path '*/files/bin/fisherman' | grep -q . ||
				{
					echo "ERROR: the installer test bundle has no fisherman" >&2
					exit 1
				}
			# The lane reads and presses the installer through AT-SPI.
			if command -v dnf >/dev/null 2>&1; then
				dnf install -y python3-gobject at-spi2-core || exit 1
			else
				{ apt-get update -qq && apt-get install -y --no-install-recommends python3-gi gir1.2-atspi-2.0 at-spi2-core; } || exit 1
			fi
			flatpak remote-delete --system --force installer-local || true
			rm -rf "${INSTALLER_LOCAL_REPO}"
		# timeout: a stalled fetch looks like progress in the build log,
		# because tacklebox does not surface customize output (grouper:cosmic
		# sat in [customize] for 3h52m, run 31144135208). Fatal on release
		# media; dev/E2E media (.enable-sshd) only warn, because the harness
		# installs fisherman via FISHERMAN_OVERRIDE.
		elif timeout 900 "${SCRIPT_DIR}/fetch-installer-image.sh" \
			"${SCRIPT_DIR}/image-versions.yaml" "${INSTALLER_APP}" "${INSTALLER_OCI_DIR}" "${INSTALLER_ARCH}" &&
			init_archive_repo "${INSTALLER_LOCAL_REPO}" &&
			flatpak build-import-bundle --oci "${INSTALLER_LOCAL_REPO}" "${INSTALLER_OCI_DIR}"; then
			# Receipt: the reviewed manifest digest names the imported bytes.
			INSTALLER_BUNDLE_SHA256="$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["manifests"][0]["digest"])' "${INSTALLER_OCI_DIR}/index.json")"
			rm -rf "${INSTALLER_OCI_DIR}"
			flatpak remote-add --system --no-gpg-verify installer-local "file://${INSTALLER_LOCAL_REPO}"
			timeout 900 flatpak install --system --noninteractive -y installer-local "${INSTALLER_APP}" ||
				{ [[ -f "${SCRIPT_DIR}/.enable-sshd" ]] &&
					echo "WARN: installer flatpak install failed or timed out; continuing (dev/e2e ISO)" ||
					exit 1; }
			flatpak remote-delete --system --force installer-local || true
			rm -rf "${INSTALLER_LOCAL_REPO}"
		else
			[[ -f "${SCRIPT_DIR}/.enable-sshd" ]] &&
				echo "WARN: installer image fetch or import failed; continuing (dev/e2e ISO)" ||
				exit 1
		fi
		# END installer-import
	fi

	# A container-build install (no flatpak-system-helper daemon) creates
	# the deployment directory but omits the 'active' symlink inside the
	# branch directory, leaving the app unreachable to flatpak run/list.
	# Reproduce the symlink a normal installation would create.
	# INSTALLER_ARCH follows the explicit target platform when the overlay
	# workflow sets one, and the host architecture for direct ISO builds.
	# Using x86_64 here made the aarch64 active-symlink repair a no-op.
	_app_arch_dir="/var/lib/flatpak/app/${INSTALLER_APP}/${INSTALLER_ARCH}"
	for _branch_dir in "${_app_arch_dir}"/*/; do
		_branch_dir="${_branch_dir%/}"
		[[ -d "${_branch_dir}" ]] || continue
		if [[ ! -L "${_branch_dir}/active" ]]; then
			_hash=$(find "${_branch_dir}" -maxdepth 1 -mindepth 1 -type d -printf '%f\n' | head -1)
			if [[ -n "${_hash}" ]]; then
				ln -sfn "${_hash}" "${_branch_dir}/active"
				echo "Created active symlink: ${_branch_dir}/active → ${_hash}"
			fi
		fi
	done

	# ── 4a. fisherman on the host path ────────────────────────────────────
	# The frontends escalate via `flatpak-spawn --host pkexec
	# /usr/local/bin/fisherman`; expose the flatpak-bundled binary there.
	# `|| true`: this script runs under `set -o pipefail`, so when the installer
	# app directory does not exist (the dev/E2E path above warns and continues
	# instead of installing it) find exits 1, the whole substitution fails, and
	# `set -e` kills the script before the intended warning below — the ISO build
	# then dies with a bare "exit status 1". Keep the lookup non-fatal.
	FISHERMAN_BIN=$(find "/var/lib/flatpak/app/${INSTALLER_APP}" \
		-path '*/files/bin/fisherman' -type f 2>/dev/null | head -1 || true)
	if [[ -n "${FISHERMAN_BIN}" ]]; then
		# `mkdir -p /usr/local/bin` is not safe here. On the ostree/bootc layout
		# /usr/local is a symlink to ../var/usrlocal, and /var/usrlocal does not
		# exist in the image — mkdir -p refuses to create *through* a dangling
		# symlink and dies with the confusing:
		#
		#   mkdir: cannot create directory ‘/usr/local’: File exists
		#
		# which killed the whole ISO build for sailfin:gnome in LUKS run
		# 30522159277. Not every variant has it: sailfin:base and yellowfin:base
		# ship a real /usr/local directory, so this only bites the flavors built
		# on the symlinked layout.
		#
		# readlink -m canonicalises without requiring the path to exist, so this
		# creates /var/usrlocal/bin on the symlinked layout and /usr/local/bin on
		# the plain one. The ln below then resolves through the symlink either way.
		mkdir -p "$(readlink -m /usr/local/bin)"
		ln -sf "${FISHERMAN_BIN}" /usr/local/bin/fisherman
	else
		echo "WARNING: fisherman not found inside ${INSTALLER_APP}" >&2
	fi
fi

# ── 4a2. Installer and source receipt ─────────────────────────────────────
# What section 3 actually installed, as facts rather than labels: the app id,
# deployed Flatpak commit, bundle digest, base image manifest digest, and
# target platform. The overlay workflow supplies the base fields; the ISO
# path records "unknown" because it does not consume a separately published
# overlay. File writes only: a customize container has no host graphroot.
if [[ -n "${INSTALLER_APP:-}" ]]; then
	_installed_commit="$(flatpak info --system --show-commit "${INSTALLER_APP}" 2>/dev/null || true)"
	if [[ -n "${_installed_commit}" ]]; then
		INSTALLER_REVISION="${_installed_commit}"
	fi
	write_live_source_metadata
fi

# ── 4b. Polkit: passwordless install for the live session ────────────────────
# Policy override (allow_active=yes) + JS rule for liveuser, covering both the
# custom action and generic pkexec (dakota-iso #25 belt-and-suspenders).
mkdir -p /usr/share/polkit-1/actions
cat >/usr/share/polkit-1/actions/org.tunaos.Installer.policy <<POLICYEOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE policyconfig PUBLIC
  "-//freedesktop//DTD PolicyKit Policy Configuration 1.0//EN"
  "http://www.freedesktop.org/standards/PolicyKit/1/policyconfig.dtd">
<policyconfig>
  <action id="org.tunaos.Installer.install">
    <description>Install ${TUNAOS_PROJECT_NAME} to a disk</description>
    <message>Authentication is required to install an operating system</message>
    <icon_name>drive-harddisk</icon_name>
    <defaults>
      <allow_any>no</allow_any>
      <allow_inactive>no</allow_inactive>
      <allow_active>yes</allow_active>
    </defaults>
    <annotate key="org.freedesktop.policykit.exec.path">/usr/local/bin/fisherman</annotate>
    <annotate key="org.freedesktop.policykit.exec.allow_gui">true</annotate>
  </action>
</policyconfig>
POLICYEOF

mkdir -p /etc/polkit-1/rules.d
cat >/etc/polkit-1/rules.d/99-live-installer.rules <<'RULESEOF'
polkit.addRule(function(action, subject) {
    if ((action.id === "org.freedesktop.policykit.exec" ||
         action.id === "org.tunaos.Installer.install") &&
            subject.user === "liveuser" && subject.local) {
        return polkit.Result.YES;
    }
});
RULESEOF

# ── 4b. Never let a download block the live desktop ──────────────────────────
#
# build_scripts/desktop/flatpak-preinstall.sh enables
# flatpak-preinstall.service so an INSTALLED system self-installs the curated
# app set. That unit is Type=oneshot and WantedBy=multi-user.target, so the
# target waits for it — and graphical.target waits on multi-user.target.
#
# On live media that is a desktop that never starts. MEASURED on a marlin:kde
# dev ISO, from the guest's own diagnostics at 40s uptime:
#
#   300  flatpak-preinstall.service    start running
#   163  multi-user.target             start waiting
#   295  tunaos-live-ready.service     start waiting
#   162  graphical.target              start waiting
#
# One blocker, three symptoms: a black screen, no TUNAOS_LIVE_READY marker for
# the harness, and an install experience nobody could have started from the
# screen. It is intermittent purely because it tracks how long the download
# takes — markers were observed at 9s, at 98s, and not at all.
#
# The live session has nothing to gain from it either way: it is thrown away
# at reboot, and the installer it needs is already baked into this squash
# below. Masked rather than disabled so nothing pulls it back in as a
# dependency.
systemctl mask flatpak-preinstall.service || true

# ── 5. Installer offline-stores config ────────────────────────────────────────
# Probe list the frontends read to find embedded OCI stores; missing paths
# are skipped, and the live-ISO self-install path needs no store at all.
mkdir -p /etc/tuna-installer
cat >/etc/tuna-installer/offline-stores <<'STORESEOF'
# OCI store roots probed by the TunaOS installer for offline images.
/usr/share/tuna-installer/oci-store
/var/lib/superiso-store
STORESEOF

# ── 5b. Installer recipe: backend keys, from the image rather than a guess ───
#
# /etc/bootc-installer/recipe.json is what the GUI frontends install FROM. It
# ships three keys that describe the target's on-disk layout —
#
#     "bootloader": "systemd", "composeFsBackend": true, "filesystem": "xfs"
#
# — and until now nothing ever set them per variant. build_scripts/90-image-info.sh
# is the only thing that rewrites that file and it touches branding only
# (distro_name, welcome_title, distro_logo, tour), so every one of the 13
# variants shipped that same hardcoded triple.
#
# It is wrong for the EL10 variants. yellowfin, albacore and skipjack are
# traditional ostree + bootupd + GRUB with composefs explicitly disabled
# (Containerfile.el10 pins `[composefs] enabled = no`), so the GUI was telling
# fisherman to do a composefs/systemd-boot install on three images that cannot
# take one. The headless path never hit this because scripts/iso-e2e.sh probes
# the image and builds its own recipe — which is exactly why LUKS E2E can be
# green on a cell whose GUI install has never once been proven.
#
# WHY HERE and not in 90-image-info.sh, which already owns this file: on EL10
# the prepare-root.conf pin is written AFTER 90-image-info.sh runs
# (Containerfile.el10 — 90-image-info at line 134, the pin at line 156), so a
# probe there reads whatever the upstream base happens to ship. That default
# has already drifted once (tuna-os/wootc#28). By live-ISO customize time the
# payload image is final, which makes this the first point where the answer is
# trustworthy.
#
# Same probe as scripts/lib/common.sh TUNAOS_BACKEND_PROBE_SH, and the order is
# load-bearing for the same reason documented there: bootupd payload first, so
# a SEALED image that still ships bootupd stays on the ostree path.
RECIPE_FILE="/etc/bootc-installer/recipe.json"
if [[ -f "$RECIPE_FILE" ]]; then
	# Fatal on failure, deliberately. An image we cannot classify must not get
	# a guessed recipe: 10 seconds of ISO build is a better place to learn this
	# than hour three of a matrix cell, the same rule the sudo and podman
	# assertions above follow.
	_backend_kv="$(bash "${SCRIPT_DIR}/installer-recipe-backend.sh")"
	_bootloader="$(sed -n 's/^bootloader=//p' <<<"$_backend_kv")"
	_composefs_backend="$(sed -n 's/^composeFsBackend=//p' <<<"$_backend_kv")"
	_filesystem="$(sed -n 's/^filesystem=//p' <<<"$_backend_kv")"

	python3 "${SCRIPT_DIR}/recipe_payload.py" "$RECIPE_FILE" "$_bootloader" "$_composefs_backend" "$_filesystem"

	echo "customize-live: installer recipe bootloader=${_bootloader}" \
		"composefs=${_composefs_backend} filesystem=${_filesystem}"
fi

# ── /var/tmp headroom ─────────────────────────────────────────────────────────
# The live overlay puts /var on a small RAM overlay; bootc needs real space
# in /var/tmp when staging an install (dakota-iso pattern).
cat >/usr/lib/systemd/system/var-tmp.mount <<'UNITEOF'
[Unit]
Description=Large tmpfs for /var/tmp in the live environment

[Mount]
What=tmpfs
Where=/var/tmp
Type=tmpfs
Options=size=8G,nr_inodes=1m

[Install]
WantedBy=local-fs.target
UNITEOF
systemctl enable var-tmp.mount

echo "customize-live: done (desktop=${DESKTOP}, installer=${INSTALLER_APP:-upstream})"
