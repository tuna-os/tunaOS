#!/usr/bin/env bash
# install-desktop.sh — Generic desktop installer driven by YAML manifests.
#
# Reads a desktop manifest from manifests/desktops/<desktop>.yaml and
# installs packages, enables services, applies version locks, and runs
# post-install hooks. Replaces per-DE shell scripts (kde.sh, cosmic.sh, etc.)
# with a single data-driven installer.
#
# Usage:
#   /run/context/build_scripts/desktop/install-desktop.sh <desktop>
#
# Requires yq (mikefarah/yq) available at YQ env var or in PATH.

set -xeuo pipefail

_TD_DESKTOP="${1:?Usage: install-desktop.sh <desktop>}"
_TD_CTX="/run/context"

# lib.sh first: manifest resolution below needs IS_DEBIAN / PKG_MGR.
source "${_TD_CTX}/build_scripts/lib.sh"

# tunaOS#1823: the stage-2 desktop dnf writes inherit an rpmdb in a LOWER
# overlay layer; rpm mmaps it and overlayfs copy-up under an mmap'd write
# corrupts it ("database disk image is malformed"). 20-packages.sh guards
# its own stage, but every desktop stage's install-desktop.sh dnf writes
# hit the same shape on the freshly imported base. Same probe as
# 20-packages.sh — no-op off the dnf path (debian/arch/opensuse/gentoo).
if [[ "${PKG_MGR:-}" == dnf ]]; then
	rawhide_rpmdb_probe
fi

# Per-distro manifest overrides: <desktop>-debian.yaml / <desktop>-arch.yaml
# beat the generic <desktop>.yaml when they exist — package names, session
# files, and display managers differ across distros (kde-debian.yaml
# carries plasma-workspace-wayland + gdm3 is gdm3 not gdm, etc.). Before
# this resolution existed the -debian/-arch manifests were dead files and
# Debian flavors silently installed the Ubuntu package set.
_TD_MANIFEST="${_TD_CTX}/manifests/desktops/${_TD_DESKTOP}.yaml"
if [[ "${IS_DEBIAN:-false}" == true && -f "${_TD_CTX}/manifests/desktops/${_TD_DESKTOP}-debian.yaml" ]]; then
	_TD_MANIFEST="${_TD_CTX}/manifests/desktops/${_TD_DESKTOP}-debian.yaml"
elif [[ "${PKG_MGR:-}" == "pacman" && -f "${_TD_CTX}/manifests/desktops/${_TD_DESKTOP}-arch.yaml" ]]; then
	_TD_MANIFEST="${_TD_CTX}/manifests/desktops/${_TD_DESKTOP}-arch.yaml"
# Wolfi (wolffish) packages a desktop the way Arch does when its units differ
# from the generic profile: COSMIC's greeter is cosmic-greeter.service there.
elif [[ "${PKG_MGR:-}" == "apk" && -f "${_TD_CTX}/manifests/desktops/${_TD_DESKTOP}-wolfi.yaml" ]]; then
	_TD_MANIFEST="${_TD_CTX}/manifests/desktops/${_TD_DESKTOP}-wolfi.yaml"
fi

if [[ ! -f "${_TD_MANIFEST}" ]]; then
	echo "ERROR: No manifest found at ${_TD_MANIFEST}" >&2
	echo "Available desktops:"
	ls "${_TD_CTX}/manifests/desktops/"*.yaml 2>/dev/null | sed 's|.*/||;s|\.yaml||'
	exit 1
fi

# Ensure yq is available inside the container for manifest parsing.
# yq is a static binary — download once, verify it, and use it for the rest
# of the build.
YQ="${YQ:-yq}"
if ! command -v "$YQ" &>/dev/null; then
	YQ_VERSION="v4.53.3"
	case "$(uname -m)" in
	x86_64)
		YQ_ARCH="amd64"
		YQ_SHA256="fa52a4e758c63d38299163fbdd1edfb4c4963247918bf9c1c5d31d84789eded4"
		;;
	aarch64)
		YQ_ARCH="arm64"
		YQ_SHA256="578648e463a11c1b6db6010cbf41eafed6bee79466fcffa1bb446672cf7945ea"
		;;
	*)
		echo "ERROR: no pinned yq checksum for $(uname -m)" >&2
		exit 1
		;;
	esac

	# Keep the temporary file beside the destination so the final rename is
	# atomic. The directory is private until the checksum has passed.
	YQ_TMP="$(mktemp -d /usr/bin/.yq.XXXXXX)"
	trap 'rm -rf "$YQ_TMP"' EXIT
	curl -fsSL \
		"https://github.com/mikefarah/yq/releases/download/${YQ_VERSION}/yq_linux_${YQ_ARCH}" \
		-o "$YQ_TMP/yq"
	echo "${YQ_SHA256}  $YQ_TMP/yq" | sha256sum -c -
	chmod 0755 "$YQ_TMP/yq"
	mv -fT "$YQ_TMP/yq" /usr/bin/yq
	rm -rf "$YQ_TMP"
	trap - EXIT
	YQ=/usr/bin/yq
fi
printf "::group:: === install-desktop: %s ===\n" "${_TD_DESKTOP}"

# ── Determine OS section to use ──────────────────────────────────────────────
_TD_OS=""
if [[ "$PKG_MGR" == "apt" ]]; then
	_TD_OS="apt"
elif [[ "$PKG_MGR" == "pacman" ]]; then
	_TD_OS="pacman"
elif [[ "$PKG_MGR" == "apk" ]]; then
	# Wolfi (wolffish, Containerfile.wolfi). Before the zypper/emerge probes,
	# which test for a command rather than the base.
	_TD_OS="apk"
elif command -v zypper &>/dev/null; then
	_TD_OS="zypper"
elif command -v emerge &>/dev/null; then
	_TD_OS="emerge"
elif [[ "${IS_HUMMINGBIRD:-false}" == true ]]; then
	# Hummingbird gets its own section rather than borrowing fedora's.
	#
	# It IS a Fedora Rawhide rebuild — 30 of 38 core packages carry Rawhide's
	# exact version AND release, differing only in the .hum1 dist tag — so
	# routing it to el10, which lib.sh's substring test does, is a
	# misclassification. But `fedora` is equally wrong, and that is the part
	# worth stating: of the 58 packages the GNOME manifest installs on a
	# Fedora-family host, Hummingbird's 3384-package repository ships exactly
	# ONE (avahi). No cairo, no wayland, no mesa, no gtk, no pipewire; its own
	# SBOM lists 444 names, none of them desktop. It publishes a base OS and
	# no desktop, so the fedora: section would fail exactly as el10: did —
	# just further along. Measured in tuna-os/tunaos-packages#250.
	#
	# Rawhide's own binaries cannot be substituted either: glibc 2.43 vs 2.44
	# (637 Rawhide binaries need GLIBC_2.44), libxml2.so.16 vs .so.2,
	# libcrypto.so.3 vs .so.4. They have to be rebuilt against Hummingbird's
	# buildroot, which is what the hummingbird: manifest sections point at.
	_TD_OS="hummingbird"
elif [[ "${IS_ELN:-false}" == true ]]; then
	# ELN gets its own section for the same reason hummingbird does, and the
	# measurement is the argument. Of the 52 packages the fedora: list
	# installs, ELN's repos carry 42 (`dnf repoquery` against the pinned
	# eln-bootc digest, 2026-08-25) — so `fedora` is close, but the ten
	# misses are a strict `dnf install` away from failing the build:
	#
	#   NetworkManager-{openconnect,ssh,vpnc}-gnome, evince-previewer,
	#   evince-thumbnailer, gnome-backgrounds, gnome-user-share, gvfs-afc,
	#   qadwaitadecorations-qt5, totem-video-thumbnailer
	#
	# and `el10` is worse than close: that section is a GNOME 50 COPR
	# backport for a base that ships GNOME 48, while ELN's own AppStream
	# carries GNOME 51~beta. Routing ELN there would enable a c10s COPR on an
	# EL11 buildroot to install packages ELN already has, newer.
	#
	# What the eln: section supplies is therefore the fedora list minus those
	# ten names, aliased rather than restated — see the manifest.
	_TD_OS="eln"
elif [[ "$IS_FEDORA" == true ]]; then
	_TD_OS="fedora"
	# A manifest may give Rawhide its own section when a package is built
	# per Fedora release (tuna.yaml: the factory's fc44 and fc46 builds live
	# in different repositories). Manifests without one keep the fedora list.
	# The base reference is checked as well as os-release, which
	# 90-image-info.sh rebrands.
	if [[ "$($YQ -r '.packages.rawhide | type' "${_TD_MANIFEST}" 2>/dev/null)" == "!!map" ]] &&
		[[ "${BASE_IMAGE,,}" == *:rawhide* || "$(detect_fedora_ver)" == rawhide ]]; then
		_TD_OS="rawhide"
	fi
else
	_TD_OS="el10"
fi

# Check for CachyOS-specific section (Arch derivative with extra repos)
if [[ "${_TD_OS}" == "pacman" ]] && [[ -f /etc/cachyos-release ]]; then
	# If the manifest has a cachyos section, merge its repos/packages
	_TD_CACHYOS="cachyos"
fi

echo "Installing ${_TD_DESKTOP} desktop (OS section: ${_TD_OS})..."

# ── Companion packages (dnf and zypper) ──────────────────────────────────────
# A `repos` record with a `packages` list is a Tideforge index that also holds
# much more than the desktop asked for (repo/10 has 1,500 packages, with builds
# of Qt and GTK among them). Only the packages it lists come from it, after the
# desktop itself, and the repo file does not ship: repo.tunaos.org is gone and
# the index is read from GHCR during the build only (docs/adr/0019).
#
# `arch` and `release` say which images the index serves. An image it does not
# serve goes without the packages. One that cannot be installed is recorded as a
# missing package, and does not fail the desktop: these are add-on tools, and an
# index on a rolling base can be behind it for a day.
_td_companion_serves() {
	local arch="$1" release="$2" here
	here="$(uname -m)"
	# The x86_64 packages are for x86-64-v3 on EL10.
	is_x86_64_v2 && here=x86_64_v2
	[[ -z "${arch}" || "${arch}" == "${here}" ]] || return 1
	[[ -z "${release}" || "${release}" == "$(detect_fedora_ver)" ]]
}

_td_install_companions() {
	local family="$1" count i name url arch release dir pkg
	local -a pkgs
	count=$($YQ -r ".packages.${family}.repos // [] | length" "${_TD_MANIFEST}" 2>/dev/null || echo 0)
	for ((i = 0; i < count; i++)); do
		readarray -t pkgs < <($YQ -r ".packages.${family}.repos[$i].packages // [] | .[]" "${_TD_MANIFEST}")
		((${#pkgs[@]} > 0)) || continue
		name=$($YQ -r ".packages.${family}.repos[$i].name" "${_TD_MANIFEST}")
		url=$($YQ -r ".packages.${family}.repos[$i].baseurl" "${_TD_MANIFEST}")
		arch=$($YQ -r ".packages.${family}.repos[$i].arch // \"\"" "${_TD_MANIFEST}")
		release=$($YQ -r ".packages.${family}.repos[$i].release // \"\"" "${_TD_MANIFEST}")
		if ! _td_companion_serves "${arch}" "${release}"; then
			echo "Skipping ${name}: it serves ${release:-every release} ${arch:-every architecture}, not this image"
			continue
		fi
		dir=/etc/yum.repos.d
		[[ "${family}" == zypper ]] && dir=/etc/zypp/repos.d
		# Signed packages, as for every other repo.tunaos.org index above.
		# priority: below every other repo, so that nothing else comes from it.
		{
			echo "[${name}]"
			echo "name=${name}"
			echo "baseurl=$(tunaos_repo_url "${url}")"
			echo "enabled=1"
			echo "gpgcheck=1"
			# Each package is signed; see the helper for the metadata.
			echo "repo_gpgcheck=$(tunaos_repo_metadata_gpgcheck "${url}")"
			echo "gpgkey=$(tunaos_repo_url https://repo.tunaos.org/public.gpg)"
			echo "priority=200"
			if [[ "${family}" == zypper ]]; then
				echo "pkg_gpgcheck=1"
			else
				echo "includepkgs=${pkgs[*]}"
			fi
		} >"${dir}/${name}.repo"
		echo "Installing from ${name} (${url}): ${pkgs[*]}"
		if [[ "${family}" == zypper ]]; then
			rpm --import "$(tunaos_repo_url https://repo.tunaos.org/public.gpg)"
			if ! zypper --non-interactive install -y "${pkgs[@]}"; then
				for pkg in "${pkgs[@]}"; do
					zypper --non-interactive install -y "${pkg}" ||
						record_package_wishlist "install-desktop.sh:${name}" "${pkg}"
				done
			fi
		else
			install_available "${pkgs[@]}"
			# It does not report a package that dnf left out for its
			# dependencies.
			record_unsatisfied_requests "install-desktop.sh:${name}" "${pkgs[@]}"
		fi
		rm -f "${dir}/${name}.repo"
	done
}

# ── APT path ─────────────────────────────────────────────────────────────────

# ── Zypper path ────────────────────────────────────────────────────────────────
# The zypper section is either a plain package list (!!seq) or a map with
# .packages and an optional .display_manager — the same two shapes the apt
# section supports, and the shape el10/fedora already use. XFCE needs the map
# form: openSUSE's XFCE ships lightdm, while the manifest's top-level
# display_manager is gdm (correct for Fedora/EL10), so a list-shaped section
# left sailfin:xfce enabling a DM that is not installed. safe_enable no-ops on
# a missing unit and the graphical.target.wants link is guarded by the unit
# file existing, so the image booted to graphical.target with no display
# manager at all — no error, no greeter.
#
# Branch on the node kind rather than relying on `.packages.zypper.packages[]
# // .packages.zypper[]`: mikefarah yq errors on indexing a sequence with a
# string, and `//` rescues a null, not an error.
if [[ "${_TD_OS}" == "zypper" ]]; then
	if [[ "$($YQ -r '.packages.zypper | type' "${_TD_MANIFEST}" 2>/dev/null)" == "!!map" ]]; then
		readarray -t _TD_ZYPPER_PKGS < <($YQ -r '.packages.zypper.packages[]' "${_TD_MANIFEST}" 2>/dev/null || true)
	else
		readarray -t _TD_ZYPPER_PKGS < <($YQ -r '.packages.zypper[]' "${_TD_MANIFEST}" 2>/dev/null || true)
	fi
	# A zypper base that parsed no packages would build a desktop-flavored
	# image with no desktop in it and still exit 0 — the failure mode that
	# shipped sailfin. Match the pacman/apt paths and fail loudly instead.
	if ((${#_TD_ZYPPER_PKGS[@]} == 0)); then
		echo "ERROR: no zypper packages parsed from ${_TD_MANIFEST}" >&2
		echo "       This would yield an image tagged ${_TD_DESKTOP} with no desktop in it." >&2
		exit 1
	fi
	# Refresh before installing, and retry by refreshing again.
	#
	# #1011 read the 404 storm on sailfin —
	#   Preloading: libwebpmux3-1.6.0-2.3.x86_64.rpm [Error: 404 ...]
	# — as manifests pinning versions that Tumbleweed had rotated out. The
	# zypper sections pin nothing: gnome 62 packages, kde 47, xfce 37,
	# cosmic 41, niri 40, zero version constraints among them.
	#
	# The actual mechanism is stale metadata. This stage installs with the
	# repo index cached by the BASE stage, and layer caching makes that index
	# arbitrarily old — while Tumbleweed deletes superseded builds within
	# days. zypper therefore resolves an exact version the mirrors no longer
	# carry, and every mirror 404s because none of them has it. Nothing is
	# wrong with the package list; the index describing it has expired.
	#
	# So a plain retry is useless here — retrying the same stale resolution
	# 404s identically. Refreshing between attempts is what fixes it. The
	# `|| true` on refresh keeps a single unreachable mirror from failing the
	# build before the install has even been tried.
	_td_zypper_install_retry() {
		local attempt=1
		until zypper --non-interactive install -y "$@"; do
			if ((attempt >= 3)); then
				echo "ERROR: zypper install failed after ${attempt} attempts" >&2
				return 1
			fi
			echo "zypper install attempt ${attempt} failed; refreshing metadata and retrying" >&2
			zypper --non-interactive --gpg-auto-import-keys refresh --force || true
			attempt=$((attempt + 1))
			sleep $((attempt * 5))
		done
	}
	# Map-form sections may name signed repositories, as the dnf sections do
	# (tuna.yaml: the factory's opensuse-tumbleweed index for tuna-desktop).
	# Every one is signed by the tuna-os key: import it from the one URL the
	# dnf path names, then let zypper check each package (pkg_gpgcheck) the
	# same way. repo_gpgcheck stays off for the reason given on the dnf
	# path: no repomd.xml.asc is published. No priority unless the manifest
	# sets one: at zypper's default, the higher version wins, so a factory
	# build of a package openSUSE also ships cannot shadow a newer Tumbleweed
	# one.
	_TD_ZYPPER_REPO_COUNT=0
	if [[ "$($YQ -r '.packages.zypper | type' "${_TD_MANIFEST}" 2>/dev/null)" == "!!map" ]]; then
		_TD_ZYPPER_REPO_COUNT=$($YQ -r '.packages.zypper.repos | length // 0' "${_TD_MANIFEST}" 2>/dev/null || echo 0)
	fi
	if ((_TD_ZYPPER_REPO_COUNT > 0)); then
		rpm --import "$(tunaos_repo_url https://repo.tunaos.org/public.gpg)"
	fi
	for ((i = 0; i < _TD_ZYPPER_REPO_COUNT; i++)); do
		[[ "$($YQ -r ".packages.zypper.repos[$i].packages | length" "${_TD_MANIFEST}" 2>/dev/null || echo 0)" == 0 ]] || continue
		_TD_RN=$($YQ -r ".packages.zypper.repos[$i].name" "${_TD_MANIFEST}")
		_TD_RB=$($YQ -r ".packages.zypper.repos[$i].baseurl" "${_TD_MANIFEST}")
		_TD_RP=$($YQ -r ".packages.zypper.repos[$i].priority // \"\"" "${_TD_MANIFEST}")
		if [[ -z "${_TD_RN}" || "${_TD_RN}" == "null" || -z "${_TD_RB}" || "${_TD_RB}" == "null" ]]; then
			echo "ERROR: ${_TD_MANIFEST}: zypper repo ${i} needs a name and a baseurl" >&2
			exit 1
		fi
		{
			echo "[${_TD_RN}]"
			echo "name=${_TD_RN}"
			echo "baseurl=$(tunaos_repo_url "${_TD_RB}")"
			echo "enabled=1"
			echo "autorefresh=1"
			echo "gpgcheck=1"
			echo "repo_gpgcheck=0"
			echo "pkg_gpgcheck=1"
			echo "gpgkey=$(tunaos_repo_url https://repo.tunaos.org/public.gpg)"
			[[ -n "${_TD_RP}" && "${_TD_RP}" != "null" ]] && echo "priority=${_TD_RP}"
		} >"/etc/zypp/repos.d/${_TD_RN}.repo"
		echo "Added zypper repo ${_TD_RN} -> ${_TD_RB}"
	done
	zypper --non-interactive --gpg-auto-import-keys refresh || true
	_td_zypper_install_retry "${_TD_ZYPPER_PKGS[@]}"
	_td_install_companions zypper

	# Re-assert the Packman multimedia stack AFTER the desktop transaction
	# (tunaOS#1832). The base stage installs Packman's full-codec ffmpeg with
	# --allow-vendor-change, but the desktop install can pull a NEWER
	# openSUSE-vendor ffmpeg through a dependency bump — vendor stickiness
	# does not survive a version-forced upgrade — and openSUSE's build
	# compiles the h264/hevc/vc1 decoders out. Every sailfin desktop then
	# failed the codec baseline deterministically:
	#
	#   ffmpeg cannot decode h264 — a free/crippled libavcodec is installed
	#   configure --disable-decoder='h264,hevc,vc1,prores_raw,vvc'
	#
	# The dup is a no-op when Packman already owns the stack, so this is
	# idempotent, and the codec baseline in verify-desktop-experience.sh
	# remains the assertion that it worked.
	if zypper --non-interactive repos packman-essentials >/dev/null 2>&1; then
		attempt=0
		until zypper --non-interactive dup --from packman-essentials --allow-vendor-change; do
			attempt=$((attempt + 1))
			if ((attempt >= 3)); then
				echo "ERROR: could not re-assert Packman multimedia after the desktop install (tunaOS#1832)" >&2
				exit 1
			fi
			zypper --non-interactive --gpg-auto-import-keys refresh --force || true
			sleep $((attempt * 5))
		done

		# The dup is VERSION-driven, and that is not enough — but the first
		# forced-install attempt (run 32047331620 follow-up, 32052422745)
		# also taught us WHICH packages matter. The Packman codec model on
		# openSUSE keeps the distro's ffmpeg/gstreamer packages
		# openSUSE-vendored; full decoding comes from Packman's LIBRARY
		# complements. Essentials carries NO package literally named
		# `ffmpeg` (measured against the live index 2026-08-17: only
		# ffmpeg-3..8 and libavcodecNN), so forcing the openSUSE names was
		# a no-op: 'ffmpeg' not found in package names → "already
		# installed" → Nothing to do → crippled decoders survive.
		#
		# The invariant: every installed libavcodecNN (the soname the
		# ffmpeg binary actually loads decoders from) plus the
		# gstreamer *-codecs complements and vlc-codecs must be
		# Packman-vendored. Force any that are not, downgrades allowed.
		# 'ffmpeg-[0-9]' also covers the CLI: openSUSE's versioned ffmpeg-N
		# packages exist in both repos, and only Packman's build ships the
		# h264/hevc decoders — an openSUSE-vendored ffmpeg-8 is the same
		# crippled stack with a working library underneath it. (The
		# unversioned `ffmpeg` name is deliberately not installed at all —
		# see Containerfile.opensuse; if a dependency ever drags it in, the
		# availability gate below surfaces it as TUNAOS_CODEC_GAP because
		# Packman publishes no package of that name.)
		_td_pm_lost=()
		while IFS= read -r _td_pkg; do
			[[ -n "$_td_pkg" ]] || continue
			rpm -q --qf '%{VENDOR}\n' "$_td_pkg" | grep -qi packman ||
				_td_pm_lost+=("$_td_pkg")
		done < <(rpm -qa --qf '%{NAME}\n' 'libavcodec*' 'ffmpeg-[0-9]' 'ffmpeg' 2>/dev/null)
		for _td_pkg in gstreamer-plugins-bad-codecs \
			gstreamer-plugins-ugly-codecs vlc-codecs; do
			if ! rpm -q "$_td_pkg" >/dev/null 2>&1; then
				# The complement is not installed at all — that is the same
				# hole with a different spelling.
				_td_pm_lost+=("$_td_pkg")
			elif ! rpm -q --qf '%{VENDOR}\n' "$_td_pkg" | grep -qi packman; then
				_td_pm_lost+=("$_td_pkg")
			fi
		done
		# A soname generation Packman has not published cannot be forced
		# from packman-essentials. During a Tumbleweed ffmpeg major
		# transition the openSUSE build is briefly the ONLY build — run
		# 32068513822 killed all five amd64 desktops because openSUSE
		# shipped libavcodec63 (ffmpeg 9) while Packman's newest is
		# libavcodec62, so the forced install was a no-op and the assert
		# below (correctly) refused to hope. Failing the image for that
		# gap goes red on something no change in this repository can fix:
		# force what Packman offers, surface the rest with a greppable
		# marker, and let the codec baseline in
		# verify-desktop-experience.sh keep asserting that the primary
		# ffmpeg stack still decodes h264 (it links the Packman soname).
		_td_force=()
		for _td_pkg in "${_td_pm_lost[@]}"; do
			if zypper --non-interactive search --match-exact --type package \
				--repo packman-essentials "$_td_pkg" >/dev/null 2>&1; then
				_td_force+=("$_td_pkg")
			else
				echo "TUNAOS_CODEC_GAP: ${_td_pkg} is not Packman-vendored and packman-essentials publishes no build to force; its consumers decode with openSUSE's crippled build until Packman catches up (tunaOS#1832)"
			fi
		done
		if ((${#_td_force[@]} > 0)); then
			echo "Packman must own the codec libraries; forcing: ${_td_force[*]} (tunaOS#1832)"
			attempt=0
			until zypper --non-interactive install -y --oldpackage \
				--allow-vendor-change --force-resolution \
				--from packman-essentials "${_td_force[@]}"; do
				attempt=$((attempt + 1))
				if ((attempt >= 3)); then
					echo "ERROR: could not force the codec libraries back to Packman (tunaOS#1832)" >&2
					exit 1
				fi
				zypper --non-interactive --gpg-auto-import-keys refresh --force || true
				sleep $((attempt * 5))
			done
			# Assert, don't hope: a second no-op here means the force above
			# quietly failed and the codec baseline will fail later anyway —
			# fail HERE, where the zypper output is still on screen.
			for _td_pkg in "${_td_force[@]}"; do
				rpm -q --qf '%{VENDOR}\n' "$_td_pkg" | grep -qi packman || {
					echo "ERROR: ${_td_pkg} still not Packman-vendored after the forced install (tunaOS#1832)" >&2
					exit 1
				}
			done
		fi
	fi
fi

# ── Emerge path ────────────────────────────────────────────────────────────────
if [[ "${_TD_OS}" == "emerge" ]]; then
	# Like zypper/apt, emerge accepts either the historical package list or a
	# map with signed binary repositories and packages. Keep binrepo setup
	# declarative so the package transaction cannot run before its trust policy.
	_TD_EMERGE_NODE_TYPE=$($YQ -r '.packages.emerge | type' "${_TD_MANIFEST}" 2>/dev/null || printf '!!seq\n')
	if [[ "${_TD_EMERGE_NODE_TYPE}" == "!!map" ]]; then
		readarray -t _TD_EMERGE_PKGS < <($YQ -r '.packages.emerge.packages[]' "${_TD_MANIFEST}" 2>/dev/null || true)
	else
		readarray -t _TD_EMERGE_PKGS < <($YQ -r '.packages.emerge[]' "${_TD_MANIFEST}" 2>/dev/null || true)
	fi
	# Same guard as the zypper/pacman/apt paths, and for the same reason: a
	# desktop with no emerge section would otherwise install nothing and still
	# exit 0, publishing a desktop-flavored image with no desktop in it. That
	# is what shipped as flounder:niri (tunaOS#915). It is a live risk on
	# Gentoo specifically — niri and cosmic have no ebuilds in the main tree,
	# so their emerge sections are deliberately absent, and the only thing
	# stopping guppy:niri from repeating flounder:niri is that nobody has
	# declared the flavor. Fail loudly instead of relying on that.
	if ((${#_TD_EMERGE_PKGS[@]} == 0)); then
		echo "ERROR: no emerge packages parsed from ${_TD_MANIFEST}" >&2
		if [[ "${_TD_DESKTOP}" == "niri" || "${_TD_DESKTOP}" == "cosmic" ]]; then
			echo "       Gentoo has no ${_TD_DESKTOP} ebuilds in the main tree;" >&2
			echo "       do not declare guppy:${_TD_DESKTOP} until an upstream or" >&2
			echo "       explicitly maintained overlay provides and tests the packages." >&2
		fi
		echo "       This would yield an image tagged ${_TD_DESKTOP} with no desktop in it." >&2
		exit 1
	fi

	if [[ "${_TD_EMERGE_NODE_TYPE}" == "!!map" ]]; then

		_TD_EMERGE_BINREPO_COUNT=$($YQ -r '.packages.emerge.binrepos // [] | length' "${_TD_MANIFEST}")
		if ((_TD_EMERGE_BINREPO_COUNT > 0)); then
			# getuto establishes Gentoo's local trust root. Portage verifies
			# binary packages as an unprivileged user, so importing a valid key
			# is insufficient: locally sign it, update the trustdb and preserve
			# the world-readable permissions getuto applies.
			getuto
		fi
		for ((i = 0; i < _TD_EMERGE_BINREPO_COUNT; i++)); do
			_TD_EB_NAME=$($YQ -r ".packages.emerge.binrepos[$i].name" "${_TD_MANIFEST}")
			_TD_EB_URI=$($YQ -r ".packages.emerge.binrepos[$i].sync_uri" "${_TD_MANIFEST}")
			_TD_EB_KEY=$($YQ -r ".packages.emerge.binrepos[$i].key" "${_TD_MANIFEST}")
			_TD_EB_FINGERPRINT=$($YQ -r ".packages.emerge.binrepos[$i].fingerprint" "${_TD_MANIFEST}")
			_TD_EB_PRIORITY=$($YQ -r ".packages.emerge.binrepos[$i].priority" "${_TD_MANIFEST}")
			_TD_EB_VERIFY=$($YQ -r ".packages.emerge.binrepos[$i].verify_signature" "${_TD_MANIFEST}")
			[[ "${_TD_EB_NAME}" =~ ^[a-zA-Z0-9_-]+$ ]] || {
				echo "ERROR: invalid emerge binrepo name: ${_TD_EB_NAME}" >&2
				exit 1
			}
			[[ "${_TD_EB_URI}" == "https://repo.tunaos.org/"* ]] || {
				echo "ERROR: emerge binrepo ${_TD_EB_NAME} is not a TunaOS HTTPS source: ${_TD_EB_URI}" >&2
				exit 1
			}
			[[ "${_TD_EB_VERIFY}" == "true" ]] || {
				echo "ERROR: emerge binrepo ${_TD_EB_NAME} must require package signatures" >&2
				exit 1
			}
			[[ "${_TD_EB_PRIORITY}" =~ ^[1-9][0-9]*$ ]] || {
				echo "ERROR: emerge binrepo ${_TD_EB_NAME} priority must be a positive integer: ${_TD_EB_PRIORITY}" >&2
				exit 1
			}
			_TD_EB_KEY_PATH="${_TD_CTX}/${_TD_EB_KEY#/}"
			[[ -f "${_TD_EB_KEY_PATH}" ]] || {
				echo "ERROR: emerge binrepo key is missing: ${_TD_EB_KEY_PATH}" >&2
				exit 1
			}
			_TD_EB_ACTUAL_FINGERPRINT=$(gpg --homedir /etc/portage/gnupg --batch --with-colons \
				--show-keys "${_TD_EB_KEY_PATH}" | awk -F: '/^fpr:/ {print $10; exit}')
			[[ "${_TD_EB_ACTUAL_FINGERPRINT}" == "${_TD_EB_FINGERPRINT}" ]] || {
				echo "ERROR: emerge binrepo key fingerprint ${_TD_EB_ACTUAL_FINGERPRINT} does not match ${_TD_EB_FINGERPRINT}" >&2
				exit 1
			}
			gpg --homedir /etc/portage/gnupg --batch --import "${_TD_EB_KEY_PATH}"
			gpg --homedir /etc/portage/gnupg --batch --yes --no-tty \
				--passphrase-file /etc/portage/gnupg/pass --pinentry-mode loopback \
				--quick-lsign-key "${_TD_EB_FINGERPRINT}"
			gpg --homedir /etc/portage/gnupg --batch --check-trustdb
			chmod ugo+r /etc/portage/gnupg/trustdb.gpg /etc/portage/gnupg/pubring.kbx
			gpgconf --homedir /etc/portage/gnupg --kill all
			mkdir -p /etc/portage/binrepos.conf
			cat >"/etc/portage/binrepos.conf/${_TD_EB_NAME}.conf" <<EOF
[${_TD_EB_NAME}]
priority = ${_TD_EB_PRIORITY}
sync-uri = $(tunaos_repo_url "${_TD_EB_URI}")
verify-signature = true
EOF
		done
		if ((_TD_EMERGE_BINREPO_COUNT > 0)); then
			# FEATURES is incremental across make.conf lines. This makes a
			# missing or invalid detached gpkg signature a hard failure.
			echo 'FEATURES="binpkg-request-signature"' >>/etc/portage/make.conf
		fi
	fi

	# Per-desktop ~amd64 keywords (emerge_accept_keywords in the manifest).
	# guppy:gnome needs them to reach the GNOME 50 floor: ::gentoo has GNOME 50
	# only under ~amd64 (tunaOS#2450). The file is written before the binhost
	# lock below, which reads it and does not mask these packages.
	readarray -t _TD_EMERGE_KEYWORDS < <($YQ -r '.emerge_accept_keywords // [] | .[]' "${_TD_MANIFEST}" 2>/dev/null || true)
	if ((${#_TD_EMERGE_KEYWORDS[@]} > 0)); then
		mkdir -p /etc/portage/package.accept_keywords
		printf '%s ~amd64\n' "${_TD_EMERGE_KEYWORDS[@]}" \
			>"/etc/portage/package.accept_keywords/tunaos-${_TD_DESKTOP}"
	fi

	# Per-desktop USE flags (emerge_package_use in the manifest, one
	# "category/name flag..." entry each). respect-use=y on the command line,
	# whatever make.conf says: a binhost build without a flag must not satisfy
	# the atom (tunaOS#5436).
	readarray -t _TD_EMERGE_USE < <($YQ -r '.emerge_package_use // [] | .[]' "${_TD_MANIFEST}" 2>/dev/null || true)
	_TD_EMERGE_OPTS=()
	if ((${#_TD_EMERGE_USE[@]} > 0)); then
		mkdir -p /etc/portage/package.use
		printf '%s\n' "${_TD_EMERGE_USE[@]}" \
			>"/etc/portage/package.use/tunaos-${_TD_DESKTOP}"
		_TD_EMERGE_OPTS=(--binpkg-respect-use=y)
	fi

	# Binhost version lock — tuna-os/tunaOS#1802. getbinpkg is configured
	# (Containerfile.gentoo, base stage) but only substitutes a binary on an
	# exact CPV match; a bare `emerge --sync` races ahead of the binhost's own
	# rebuild cadence for fast-moving categories like kde-plasma, so nothing
	# in the anchor package's dependency chain (packages.emerge[0] — the
	# meta/-light/-4-meta package for kde/gnome/xfce) gets served as binary.
	# Best-effort and fails open; see the script header for the full story.
	_TD_EMERGE_ANCHOR="${_TD_EMERGE_PKGS[0]}"
	while [[ -n "${_TD_EMERGE_ANCHOR}" ]]; do
		case "${_TD_EMERGE_ANCHOR:0:1}" in
		'!' | '<' | '>' | '=' | '~') _TD_EMERGE_ANCHOR="${_TD_EMERGE_ANCHOR:1}" ;;
		*) break ;;
		esac
	done
	"${_TD_CTX}/build_scripts/desktop/gentoo-binhost-version-lock.sh" \
		"${_TD_EMERGE_ANCHOR%%/*}" "${_TD_EMERGE_PKGS[@]}" || true

	emerge --verbose "${_TD_EMERGE_OPTS[@]}" "${_TD_EMERGE_PKGS[@]}"

	# A package that an earlier stage installed from the binhost can lack a
	# flag and stay as it is. Rebuild it from source, as Containerfile.gentoo
	# does for systemd, and fail the build if the flags still did not take.
	for _td_use in "${_TD_EMERGE_USE[@]}"; do
		read -r _td_atom _td_flags <<<"${_td_use}"
		_td_want="${_td_atom}[${_td_flags// /,}]"
		portageq has_version / "${_td_want}" && continue
		emerge --oneshot --verbose --usepkg=n --getbinpkg=n "${_td_atom}"
		portageq has_version / "${_td_want}" || {
			echo "ERROR: ${_td_want} is not installed after a source build" >&2
			exit 1
		}
	done
fi

# Add a Launchpad PPA as a deb822 source, WITHOUT add-apt-repository.
#
# add-apt-repository cannot be used here, and the reason is a collision between
# two things this repo does deliberately:
#
#   * 90-image-info.sh rewrites VERSION_CODENAME in os-release to the variant's
#     fish codename, and keeps UBUNTU_CODENAME as the real Launchpad suite.
#   * add-apt-repository resolves the suite through python-apt's aptsources,
#     which looks the codename up in /usr/share/python-apt/templates/Ubuntu.info.
#
# So on a branded image it dies:
#
#   aptsources.distro.NoDistroTemplateException: Error: could not find a
#   distribution template for Ubuntu/Chelidonichthys lucerna
#
# That is tunaOS#1014 — gurnard:pantheon, whose desktop exists only in
# ppa:elementary-os/stable and nowhere in the Ubuntu archive, so the failure is
# total rather than cosmetic. There is no flag to tell add-apt-repository which
# suite to use; it always asks os-release.
#
# A PPA is a fully specified URL shape, so write the source ourselves from
# UBUNTU_CODENAME. build_scripts/desktop/niri.sh already does exactly this for
# the avengemedia PPAs, with the same comment about UBUNTU_CODENAME — this is
# that knowledge moved somewhere every manifest-declared PPA gets it.
#
# The signing key is fetched armored and referenced as .asc rather than
# dearmored, so no gnupg is needed in the image.
_td_add_ppa() {
	local ppa="$1"
	local spec="${ppa#ppa:}"
	local owner="${spec%%/*}"
	local name="${spec#*/}"
	# `ppa:owner` with no archive means owner's default archive, named "ppa".
	[[ "$name" == "$spec" ]] && name="ppa"

	local suite=""
	if [[ -r /etc/os-release ]]; then
		# shellcheck disable=SC1091
		suite="$(. /etc/os-release && echo "${UBUNTU_CODENAME:-}")"
	fi
	if [[ -z "$suite" ]]; then
		echo "ERROR: ${_TD_MANIFEST} declares PPA ${ppa}, but this image's os-release has no" >&2
		echo "       UBUNTU_CODENAME. VERSION_CODENAME is the TunaOS fish name and cannot" >&2
		echo "       name a Launchpad suite. Every package that exists only in that PPA" >&2
		echo "       would be silently missing." >&2
		return 1
	fi

	local fp
	fp="$(curl -fsSL --retry 3 "https://api.launchpad.net/devel/~${owner}/+archive/ubuntu/${name}" |
		grep -o '"signing_key_fingerprint": *"[^"]*"' | head -1 | cut -d'"' -f4 || true)"
	if [[ -z "$fp" ]]; then
		echo "ERROR: could not read a signing key fingerprint for ${ppa} from Launchpad." >&2
		return 1
	fi

	install -d -m 0755 /etc/apt/keyrings
	local keyring="/etc/apt/keyrings/${owner}-${name}.asc"
	curl -fsSL --retry 3 \
		"https://keyserver.ubuntu.com/pks/lookup?op=get&search=0x${fp}" -o "$keyring"
	grep -q 'BEGIN PGP PUBLIC KEY BLOCK' "$keyring" || {
		echo "ERROR: key fetched for ${ppa} (${fp}) is not an armored PGP key." >&2
		return 1
	}
	chmod 0644 "$keyring"

	cat >"/etc/apt/sources.list.d/${owner}-${name}.sources" <<EOF
Types: deb
URIs: https://ppa.launchpadcontent.net/${owner}/${name}/ubuntu
Suites: ${suite}
Components: main
Signed-By: ${keyring}
EOF
	echo "Added PPA ${ppa} for suite ${suite}"
}

if [[ "${_TD_OS}" == "apt" ]]; then
	# The apt section is either a plain package list (!!seq) or a map with
	# .packages, optional .ppa, and optional .repos (Tideforge or other
	# custom apt repos — tunaOS#964). Branch on the type explicitly:
	# mikefarah yq has NO if/then/else and indexing a seq with a string is
	# an error, so the old one-liners either always failed (PPA count: type
	# is "!!map", never "object") or errored and were swallowed by `|| true`
	# (package list) — every apt flavor shipped a desktop-less image that
	# still passed CI.
	#
	# Ubuntu 24.04 (gurnard) reads .packages.noble instead when a manifest
	# gives it one, as Rawhide reads .packages.rawhide: noble's archive lacks
	# packages the later Ubuntu and Debian bases have (tuna.yaml: ptyxis), and
	# its Tideforge index is its own. The base reference decides, not
	# os-release, which 90-image-info.sh rebrands.
	_td_base_is_noble() {
		[[ "$IS_UBUNTU" == true && ("${BASE_IMAGE,,}" == *ubuntu:noble* || "${BASE_IMAGE,,}" == *ubuntu:24.04*) ]]
	}
	_TD_APT="apt"
	if _td_base_is_noble && [[ "$($YQ -r '.packages.noble | type' "${_TD_MANIFEST}" 2>/dev/null)" == "!!map" ]]; then
		_TD_APT="noble"
	fi
	_TD_APT_TYPE=$($YQ -r ".packages.${_TD_APT} | type" "${_TD_MANIFEST}")

	# Handle custom apt repos (e.g. Tideforge — tunaOS#964).
	# Each entry: name, uri, suite, keyring_url, optional condition.
	# Added BEFORE PPAs so Tideforge priority beats third-party sources.
	# A condition names the one base the repository serves: "ubuntu" (26.04
	# resolute, grouper), "ubuntu-rolling" (stingray, Ubuntu's current interim
	# release) or "ubuntu-noble" (24.04, gurnard), or "debian-sid"/"debian-trixie"
	# (Tideforge publishes one index per suite, and lib.sh's IS_UBUNTU/IS_DEBIAN
	# cover every suite, so the suite comes from the pinned base image
	# reference). The three Ubuntu conditions are exclusive: every repository is
	# named `tideforge`, so a second match would replace the first one's source.
	_td_apt_condition_matches() {
		case "$1" in
		"") return 0 ;;
		ubuntu) [[ "$IS_UBUNTU" == true && "${BASE_IMAGE,,}" != *ubuntu:rolling* ]] && ! _td_base_is_noble ;;
		ubuntu-rolling) [[ "$IS_UBUNTU" == true && "${BASE_IMAGE,,}" == *ubuntu:rolling* ]] ;;
		ubuntu-noble) _td_base_is_noble ;;
		debian-sid) [[ "${IS_DEBIAN:-false}" == true && "${BASE_IMAGE,,}" == *debian:sid* ]] ;;
		debian-trixie) [[ "${IS_DEBIAN:-false}" == true && "${BASE_IMAGE,,}" == *debian:trixie* ]] ;;
		*)
			echo "ERROR: ${_TD_MANIFEST} uses unknown apt condition '$1'" >&2
			exit 1
			;;
		esac
	}
	_TD_APT_REPO_COUNT=0
	if [[ "${_TD_APT_TYPE}" == "!!map" ]]; then
		_TD_APT_REPO_COUNT=$($YQ -r ".packages.${_TD_APT}.repos | length // 0" "${_TD_MANIFEST}" 2>/dev/null || echo 0)
	fi
	for ((i = 0; i < _TD_APT_REPO_COUNT; i++)); do
		_TD_AR_NAME=$($YQ -r ".packages.${_TD_APT}.repos[$i].name" "${_TD_MANIFEST}")
		_TD_AR_URI=$($YQ -r ".packages.${_TD_APT}.repos[$i].uri" "${_TD_MANIFEST}")
		_TD_AR_SUITE=$($YQ -r ".packages.${_TD_APT}.repos[$i].suite" "${_TD_MANIFEST}")
		_TD_AR_KEYRING=$($YQ -r ".packages.${_TD_APT}.repos[$i].keyring_url" "${_TD_MANIFEST}")
		_TD_AR_COND=$($YQ -r ".packages.${_TD_APT}.repos[$i].condition // \"\"" "${_TD_MANIFEST}")
		# Only add the repo where its condition matches the base.
		if _td_apt_condition_matches "${_TD_AR_COND}"; then
			install -d -m 0755 /etc/apt/keyrings
			_TD_AR_KEYRING_PATH="/etc/apt/keyrings/${_TD_AR_NAME}.gpg"
			curl -fsSL --retry 3 "$(tunaos_repo_url "${_TD_AR_KEYRING}")" -o "${_TD_AR_KEYRING_PATH}"
			chmod 0644 "${_TD_AR_KEYRING_PATH}"
			cat >"/etc/apt/sources.list.d/${_TD_AR_NAME}.list" <<EOF
deb [signed-by=${_TD_AR_KEYRING_PATH}] $(tunaos_repo_url "${_TD_AR_URI}") ${_TD_AR_SUITE}
EOF
			echo "Added apt repo ${_TD_AR_NAME} -> ${_TD_AR_URI}"
			# The new repo's index has to be visible to the install below.
			apt-get update -qq
		fi
	done

	# Handle PPAs (Ubuntu only — Debian uses native repos)
	_TD_PPA_COUNT=0
	if [[ "${_TD_APT_TYPE}" == "!!map" ]]; then
		_TD_PPA_COUNT=$($YQ -r ".packages.${_TD_APT}.ppa | length" "${_TD_MANIFEST}")
	fi
	for ((i = 0; i < _TD_PPA_COUNT; i++)); do
		_TD_PPA_REPO=$($YQ -r ".packages.${_TD_APT}.ppa[$i].repo" "${_TD_MANIFEST}")
		_TD_PPA_COND=$($YQ -r ".packages.${_TD_APT}.ppa[$i].condition" "${_TD_MANIFEST}")
		# Only add PPA if condition matches (e.g. "ubuntu" only on Ubuntu)
		if [[ -z "${_TD_PPA_COND}" ]] || [[ "$IS_UBUNTU" == true && "${_TD_PPA_COND}" == "ubuntu" ]]; then
			_td_add_ppa "${_TD_PPA_REPO}"
			# The new repo's index has to be visible to the install below.
			apt-get update -qq
		fi
	done

	# Install packages (under .packages.apt[] or .packages.apt.packages[]; .packages.noble on noble)
	_TD_PKGS=()
	case "${_TD_APT_TYPE}" in
	"!!map") readarray -t _TD_PKGS < <($YQ -r ".packages.${_TD_APT}.packages // [] | .[]" "${_TD_MANIFEST}") ;;
	"!!seq") readarray -t _TD_PKGS < <($YQ -r ".packages.${_TD_APT}[]" "${_TD_MANIFEST}") ;;
	esac
	if [[ "${IS_DEBIAN:-false}" == true && "${TUNAOS_IMAGE_FLAVOR:-}" == gnome && "$_TD_DESKTOP" == gnome ]]; then
		# The host binds this contract to the original flavor and native target.
		# HWE/NVIDIA stages retain the existing adapter path until separately tested.
		# shellcheck source=build_scripts/lib/desktop-contract.sh
		source "${_TD_CTX}/build_scripts/lib/desktop-contract.sh"
		_TD_NATIVE_ARCH=$(dpkg --print-architecture)
		case "$_TD_NATIVE_ARCH" in
		amd64 | arm64) ;;
		*)
			echo "ERROR: unsupported Debian contract architecture: $_TD_NATIVE_ARCH" >&2
			exit 1
			;;
		esac
		tunaos_desktop_contract_install \
			"${_TD_CTX}/manifests/desktop-contracts/${IMAGE_NAME_VARIANT:?}/gnome/linux-${_TD_NATIVE_ARCH}.json" \
			"${_TD_CTX}/tunaos.toml" "$IMAGE_NAME_VARIANT" gnome "linux/${_TD_NATIVE_ARCH}"
	elif ((${#_TD_PKGS[@]} > 0)); then
		pkg_install "${_TD_PKGS[@]}"
	elif [[ "${_TD_APT_TYPE}" != "!!null" ]]; then
		# Fail loudly: an apt section exists but nothing parsed out of it.
		# Silence here is exactly how the desktop-less-image bug shipped.
		echo "ERROR: ${_TD_MANIFEST} has a packages.${_TD_APT} section but no packages parsed" >&2
		exit 1
	fi
	# Enable display manager after package installation, preferring apt's base-specific unit.
	# Debian-family managers may differ from the shared default (gdm3 vs
	# gdm). Respect a map-shaped apt section's explicit display manager.
	_TD_DM=""
	if [[ "${_TD_APT_TYPE}" == "!!map" ]]; then
		_TD_DM=$($YQ -r ".packages.${_TD_APT}.display_manager // \"\"" "${_TD_MANIFEST}")
	fi
	if [[ -z "${_TD_DM}" || "${_TD_DM}" == "null" ]]; then
		_TD_DM=$($YQ -r '.display_manager // ""' "${_TD_MANIFEST}")
	fi
	if [[ -n "${_TD_DM}" && "${_TD_DM}" != "null" ]]; then
		systemctl enable "${_TD_DM}" || true
	fi
	printf "::endgroup::\n"
	# Deliberately NO `exit 0` here, for the same reason the pacman branch
	# below says so. Returning early skips everything shared that follows:
	# disable_desktop_files, post_install hooks, post_install_inline, the
	# curated experiences/<desktop>/files overlay, and the installation of the
	# desktop-experience contract (tunaOS#959).
fi

# ── Pacman path (Arch Linux / CachyOS) ───────────────────────────────────────
if [[ "${_TD_OS}" == "pacman" ]]; then
	# Install CachyOS repos if applicable
	if [[ -n "${_TD_CACHYOS:-}" ]]; then
		_TD_REPO_COUNT=$($YQ -r ".packages.${_TD_CACHYOS}.repos | length // 0" "${_TD_MANIFEST}" 2>/dev/null)
		for ((i = 0; i < _TD_REPO_COUNT; i++)); do
			_TD_REPO_NAME=$($YQ -r ".packages.${_TD_CACHYOS}.repos[$i].name" "${_TD_MANIFEST}")
			_TD_REPO_URL=$($YQ -r ".packages.${_TD_CACHYOS}.repos[$i].url" "${_TD_MANIFEST}")
			if ! grep -q "\\[${_TD_REPO_NAME}\\]" /etc/pacman.conf; then
				printf '\n[%s]\nServer = %s\n' "${_TD_REPO_NAME}" "${_TD_REPO_URL}" >>/etc/pacman.conf
			fi
		done
		pacman -Sy --noconfirm
		# Install CachyOS-specific packages
		readarray -t _TD_CACHY_PKGS < <($YQ -r ".packages.${_TD_CACHYOS}.packages[]" "${_TD_MANIFEST}" 2>/dev/null || true)
		if ((${#_TD_CACHY_PKGS[@]} > 0)); then
			pacman -S --noconfirm --needed "${_TD_CACHY_PKGS[@]}"
		fi
	fi

	readarray -t _TD_PKGS < <($YQ -r ".packages.pacman[]" "${_TD_MANIFEST}" 2>/dev/null || true)
	# An empty list here is a misconfigured manifest, not "nothing to do".
	# cosmic.yaml, niri.yaml and xfce.yaml have no `pacman` section and no
	# -arch sibling, so on Arch this silently installed NOTHING and the script
	# still exited 0 — producing images tagged cosmic/niri/xfce with no
	# desktop in them at all (tunaOS#858). The VM boot Gate caught it much
	# later, after the image had already been built and pushed.
	if ((${#_TD_PKGS[@]} == 0)); then
		echo "ERROR: ${_TD_MANIFEST} has no .packages.pacman list." >&2
		echo "       Installing no packages would yield an image tagged" >&2
		echo "       '${_TD_DESKTOP}' with no desktop in it. Add a pacman" >&2
		echo "       section, or a manifests/desktops/${_TD_DESKTOP}-arch.yaml." >&2
		exit 1
	fi
	# Arch Linux ARM mirrors extra but not every package in it. These three are
	# in Arch extra and absent from the aarch64 extra/alarm/core databases
	# (checked 2026-12-04, tunaOS#5425, and ghostty on 2026-12-25); everything else in the manifests is
	# present. Name each one here so a package that goes missing for any other
	# reason still fails the build instead of being skipped.
	if [[ "$(uname -m)" == "aarch64" ]]; then
		_TD_NO_ALARM=(ghostty libratbag nvtop)
		_TD_KEPT=()
		for _td_p in "${_TD_PKGS[@]}"; do
			_td_skip=false
			for _td_x in "${_TD_NO_ALARM[@]}"; do
				[[ "$_td_p" == "$_td_x" ]] && _td_skip=true
			done
			if [[ "$_td_skip" == true ]]; then
				echo "Skipping ${_td_p}: not packaged for Arch Linux ARM (aarch64)"
			else
				_TD_KEPT+=("$_td_p")
			fi
		done
		_TD_PKGS=("${_TD_KEPT[@]}")
	fi
	# The sync db baked into the base image can be older than the mirror: Arch
	# Linux ARM drops superseded packages, so the download 404s (tunaOS#5369,
	# webkitgtk-6.0-2.54.3-1-aarch64). Retrying the same transaction cannot
	# help, so on failure refresh the db and upgrade (never a bare -Sy, which
	# is a partial upgrade) and try again.
	if ! pacman -S --noconfirm --needed "${_TD_PKGS[@]}"; then
		echo "WARNING: pacman install failed; refreshing sync db and retrying" >&2
		pacman -Syyu --noconfirm
		pacman -S --noconfirm --needed "${_TD_PKGS[@]}"
	fi

	# >>> tunaos portal
	# The portal must be the TunaOS build, even when a base layer already has
	# Arch's: name the repository and leave out --needed (tunaOS#6206).
	if [[ " ${_TD_PKGS[*]} " == *" xdg-desktop-portal-gnome "* ]]; then
		pacman -S --noconfirm tunaos/xdg-desktop-portal-gnome
		_td_want=$(LC_ALL=C pacman -Si tunaos/xdg-desktop-portal-gnome | awk '$1 == "Version" { print $3 }')
		_td_have=$(pacman -Q xdg-desktop-portal-gnome | awk '{ print $2 }')
		if [[ -z "${_td_want}" || "${_td_have}" != "${_td_want}" ]]; then
			echo "ERROR: xdg-desktop-portal-gnome is ${_td_have}, [tunaos] has ${_td_want:-none}" >&2
			exit 1
		fi
	fi
	# <<< tunaos portal

	# Enable display manager
	_TD_DM=$($YQ -r '.display_manager' "${_TD_MANIFEST}")
	if [[ -n "${_TD_DM}" ]]; then
		# Not `|| true`: a manifest naming a DM that the packages did not
		# provide means the package set is wrong. This printed "Failed to
		# enable unit: Unit greetd.service does not exist" and carried on.
		systemctl enable "${_TD_DM}"
	fi
	printf "::endgroup::\n"
	# Deliberately NO `exit 0` here. The pacman branch used to return early,
	# skipping the desktop-experience contract check below — which is exactly
	# the check that would have caught an image with no session files. Arch
	# now runs the same gate every other package manager does.
fi

# ── apk path (Wolfi) ──────────────────────────────────────────────────────────
# A plain list, like pacman. Containerfile.wolfi adds the wolfi-packages
# repository and its key before this runs. The display manager is enabled by
# the shared block below.
#
# The section is a plain list, or a map with .packages and .display_manager
# when the desktop's own display manager is not the profile's: wolffish:xfce
# runs greetd while the xfce profile names gdm (tunaOS#5352). Branch on the node
# kind, as the zypper path does.
if [[ "${_TD_OS}" == "apk" ]]; then
	if [[ "$($YQ -r '.packages.apk | type' "${_TD_MANIFEST}" 2>/dev/null)" == "!!map" ]]; then
		readarray -t _TD_PKGS < <($YQ -r '.packages.apk.packages[]' "${_TD_MANIFEST}" 2>/dev/null || true)
	else
		readarray -t _TD_PKGS < <($YQ -r '.packages.apk[]' "${_TD_MANIFEST}" 2>/dev/null || true)
	fi
	# Same guard as the pacman path (tunaOS#858): no list is a broken
	# manifest, not an image with no desktop in it.
	if ((${#_TD_PKGS[@]} == 0)); then
		echo "ERROR: ${_TD_MANIFEST} has no .packages.apk list." >&2
		exit 1
	fi
	apk add --no-cache "${_TD_PKGS[@]}"
	# Wolfi's tpm2-tss installs /usr/etc/tpm2-tss, and `bootc container lint`
	# fails an image with /usr/etc. Merge it into /etc, as
	# bootc/ostree-layout.sh does for the base stage.
	if [[ -d /usr/etc && ! -L /usr/etc ]]; then
		cp -an /usr/etc/. /etc/
		rm -rf /usr/etc
	fi
	# Wolfi's glib, gdk-pixbuf, shared-mime-info and desktop-file-utils ship
	# no apk triggers, so nothing compiled the caches: the desktop check failed
	# with "No such schema org.gnome.shell" (local wolffish:gnome build,
	# tunaOS#5350). Build them here, once, after the whole desktop transaction.
	glib-compile-schemas /usr/share/glib-2.0/schemas
	if command -v gio-querymodules >/dev/null 2>&1 && [[ -d /usr/lib/gio/modules ]]; then
		gio-querymodules /usr/lib/gio/modules
	fi
	if command -v gdk-pixbuf-query-loaders >/dev/null 2>&1; then
		gdk-pixbuf-query-loaders --update-cache
	fi
	if command -v update-mime-database >/dev/null 2>&1; then
		update-mime-database /usr/share/mime
	fi
	if command -v update-desktop-database >/dev/null 2>&1; then
		update-desktop-database /usr/share/applications
	fi
	if command -v gtk4-update-icon-cache >/dev/null 2>&1; then
		for _TD_ICONS in /usr/share/icons/*/; do
			[[ -f "${_TD_ICONS}index.theme" ]] && gtk4-update-icon-cache -q -f -t "${_TD_ICONS}"
		done
	fi
fi

# ── DNF path (el10/fedora/hummingbird/eln) ───────────────────────────────────
# These sections are maps (groups/group_options/copr/optional/versionlock). The
# list-style sections (apt/pacman/zypper/emerge) installed above and must skip
# this — indexing an array with .group_options etc. is a hard yq error.
#
# hummingbird belongs here because it is dnf-driven like the other two; what
# differs is only WHICH repository satisfies the names, which the manifest's
# hummingbird: section supplies. Leaving it out would route a dnf base down
# the list-style path and produce that same yq error.
if [[ "${_TD_OS}" == "el10" || "${_TD_OS}" == "fedora" || "${_TD_OS}" == "rawhide" || "${_TD_OS}" == "hummingbird" || "${_TD_OS}" == "eln" ]]; then

	# Plain (non-COPR) baseurl repos — e.g. the tuna-os xfce-wayland repo,
	# which lives at its own R2 path (repo.tunaos.org/xfce/...), not the main
	# $releasever tree. Must be added BEFORE groups/packages so the
	# transaction can see them. COPR repos still go through the copr block.
	# Same list-vs-map trap as the display_manager lookup below: indexing a
	# list-shaped section makes yq exit 1, and under `set -e` the assignment
	# aborts the whole install even with stderr suppressed. No dnf-path section
	# is list-shaped today, so this is latent rather than broken — guarded so
	# it stays that way if someone writes `el10:` as a plain package list.
	_TD_REPO_COUNT=0
	if [[ "$($YQ -r ".packages.${_TD_OS} | type" "${_TD_MANIFEST}" 2>/dev/null)" == "!!map" ]]; then
		_TD_REPO_COUNT=$($YQ -r ".packages.${_TD_OS}.repos | length // 0" "${_TD_MANIFEST}" 2>/dev/null || echo 0)
	fi
	for ((i = 0; i < _TD_REPO_COUNT; i++)); do
		_TD_RN=$($YQ -r ".packages.${_TD_OS}.repos[$i].name" "${_TD_MANIFEST}")
		_TD_RB=$($YQ -r ".packages.${_TD_OS}.repos[$i].baseurl" "${_TD_MANIFEST}")
		_TD_RP=$($YQ -r ".packages.${_TD_OS}.repos[$i].priority // \"\"" "${_TD_MANIFEST}")
		_TD_RU=$($YQ -r ".packages.${_TD_OS}.repos[$i].unsigned // false" "${_TD_MANIFEST}")
		[[ -z "${_TD_RN}" || "${_TD_RN}" == "null" ]] && continue
		# `arch` names the machine a repo serves. uname -m, not the image
		# variant: amd64/v2 images read the x86_64 index here.
		_TD_RA=$($YQ -r ".packages.${_TD_OS}.repos[$i].arch // \"\"" "${_TD_MANIFEST}")
		[[ -z "${_TD_RA}" || "${_TD_RA}" == "$(uname -m)" ]] || continue
		# A repo with a package list of its own is not part of this
		# transaction. _td_install_companions reads it below.
		[[ "$($YQ -r ".packages.${_TD_OS}.repos[$i].packages | length" "${_TD_MANIFEST}" 2>/dev/null || echo 0)" == 0 ]] || continue
		# `unsigned: true` is allowed for exactly one shape of repo: a
		# file:// path the Containerfile bind-mounted out of an OCI image
		# that is pinned BY DIGEST in image-versions.yaml (utah-packages,
		# /run/utah-packages). There the digest is the signature: the bytes
		# cannot differ from what was reviewed, so per-RPM gpgcheck adds
		# nothing and the RPMs carry no signature to check. Anything fetched
		# over the network at build time has no such pin and MUST stay
		# signed (tuna-os/tunaOS#1655) -- so an unsigned https:// repo is a
		# manifest error, not a config choice.
		if [[ "${_TD_RU}" == "true" && "${_TD_RB}" != file://* ]]; then
			echo "ERROR: ${_TD_MANIFEST}: repo ${_TD_RN} is 'unsigned: true' but its baseurl is not file:// (${_TD_RB}); only digest-pinned, bind-mounted content may skip gpgcheck" >&2
			exit 1
		fi
		{
			echo "[${_TD_RN}]"
			echo "name=${_TD_RN}"
			echo "baseurl=$(tunaos_repo_url "${_TD_RB}")"
			echo "enabled=1"
			if [[ "${_TD_RU}" == "true" ]]; then
				echo "gpgcheck=0"
			else
				# gpgcheck=1 verifies each RPM against the tuna-os signing key
				# (every repo.tunaos.org publish pipeline runs `rpmsign --addsign`
				# before upload — see tuna-os/tunaos-packages#394). repo_gpgcheck
				# stays 0: repomd.xml isn't detached-signed yet (no repomd.xml.asc
				# published), so turning that on would hard-fail every dnf
				# transaction against these repos, not just add a check. Matches
				# the already-working contrib/install-gnome49.sh pattern rather
				# than tuna-os/tunaOS#1655's literal ask of both =1.
				echo "gpgcheck=1"
				echo "gpgkey=$(tunaos_repo_url https://repo.tunaos.org/public.gpg)"
			fi
			echo "repo_gpgcheck=$(tunaos_repo_metadata_gpgcheck "${_TD_RB}")"
			echo "skip_if_unavailable=False"
			[[ -n "${_TD_RP}" && "${_TD_RP}" != "null" ]] && echo "priority=${_TD_RP}"
		} >"/etc/yum.repos.d/${_TD_RN}.repo"
		echo "Added repo ${_TD_RN} -> ${_TD_RB}"
	done

	# Section-level pre_install: commands the manifest wants run before any
	# group or package of this section, with the plain repos above already
	# written. gnome.yaml's el10 section uses it to move glib2/fontconfig/
	# gjs/gobject-introspection to the GNOME 50 tier's builds and install
	# gnome50-el10-compat before gnome-shell 50 is resolved -- the order
	# Bluefin LTS established for GNOME 50 on EL10. Until 2026-09-03 this key
	# existed in the manifest and was read by nothing.
	readarray -t _TD_PRE < <($YQ -r ".packages.${_TD_OS}.pre_install[]" "${_TD_MANIFEST}" 2>/dev/null || true)
	for _TD_CMD in ${_TD_PRE[@]+"${_TD_PRE[@]}"}; do
		[[ -n "${_TD_CMD}" ]] || continue
		echo "pre_install: ${_TD_CMD}"
		eval "${_TD_CMD}"
	done

	# Install groups
	_TD_GROUP_OPTS=$($YQ -r ".packages.${_TD_OS}.group_options // \"\"" "${_TD_MANIFEST}")
	_yq_array _TD_GROUPS -r ".packages.${_TD_OS}.groups[]" "${_TD_MANIFEST}"
	readarray -t _TD_GROUP_EXC < <($YQ -r ".packages.${_TD_OS}.group_exclude[]" "${_TD_MANIFEST}" 2>/dev/null || true)

	if ((${#_TD_GROUPS[@]} > 0)); then
		_TD_EXCL_ARGS=()
		for exc in "${_TD_GROUP_EXC[@]}"; do
			[[ -n "$exc" ]] && _TD_EXCL_ARGS+=("-x" "$exc")
		done
		# `dnf group install --skip-unavailable` exists only in dnf5. EL10
		# ships dnf 4.20, which rejects it as "unrecognized arguments" and
		# installs nothing -- the `|| true` below then hid that for every
		# el10 desktop since 62543074 (albacore:gnome shipped no emoji font,
		# no wifi plugin, no CUPS: tunaOS#4308). dnf4's spelling is
		# --setopt=strict=0 (verified: AlmaLinux 10 `dnf group install -y
		# --setopt=strict=0 --nobest --allowerasing Fonts ...` exits 0 and
		# installs google-noto-color-emoji-fonts).
		if [[ "$(dnf --version 2>/dev/null)" == dnf5* ]]; then
			_TD_GROUP_SKIP="--skip-unavailable"
		else
			_TD_GROUP_SKIP="--setopt=strict=0"
		fi
		# shellcheck disable=SC2086 # _TD_GROUP_OPTS may be empty or contain flags
		dnf group install -y ${_TD_GROUP_SKIP} ${_TD_GROUP_OPTS} "${_TD_EXCL_ARGS[@]}" "${_TD_GROUPS[@]}" ||
			echo "::warning title=dnf group install failed (${_TD_DESKTOP})::${_TD_GROUPS[*]} were not installed; the desktop continues without them." >&2
	fi

	# Install packages
	readarray -t _TD_PKGS < <($YQ -r ".packages.${_TD_OS}.packages[]" "${_TD_MANIFEST}" 2>/dev/null || true)
	readarray -t _TD_EXCLUDES < <($YQ -r ".packages.${_TD_OS}.exclude[]" "${_TD_MANIFEST}" 2>/dev/null || true)

	if ((${#_TD_PKGS[@]} > 0)); then
		_TD_EXCL_ARGS=()
		for exc in "${_TD_EXCLUDES[@]}"; do
			[[ -n "$exc" ]] && _TD_EXCL_ARGS+=("-x" "$exc")
		done
		# --skip-unavailable is command-scoped in dnf5: it goes AFTER
		# `install`, never between `-y` and it. Spelled the other way it
		# is not a warning, it is `Unknown argument … (It has to be
		# placed after the command.)` — and the `||` below then quietly
		# re-runs the whole set through install_available, which ignores
		# the exclude list above and forces install_weak_deps=False.
		# Build Hummingbird #66 (run 32907940350) shipped all 52 gnome
		# packages that way. tests/test_dnf_flags_land_after_the_
		# subcommand.py lints for it tree-wide.
		#
		# Tuna is admitted on Hummingbird with a complete required set
		# (tuna_rollout in tunaos.toml), so it takes the strict transaction
		# below: a missing package must fail the build, not become a
		# wishlist entry. The other Hummingbird desktops stay best-effort.
		if [[ "${IS_HUMMINGBIRD:-false}" == "true" && "${_TD_DESKTOP}" != "tuna" ]]; then
			dnf_retry -y install --skip-unavailable "${_TD_EXCL_ARGS[@]}" "${_TD_PKGS[@]}" || install_available "${_TD_PKGS[@]}"
			# Whichever branch ran, --skip-unavailable can have dropped
			# packages without saying so. install_available reports its own
			# misses; the transaction above reports nothing, so ask the rpm
			# database what actually landed.
			record_unsatisfied_requests "install-desktop.sh:${_TD_DESKTOP}" "${_TD_PKGS[@]}"
		else
			TUNAOS_DNF_CONTEXT="${_TD_DESKTOP}" dnf_retry -y install "${_TD_EXCL_ARGS[@]}" "${_TD_PKGS[@]}"
		fi
	fi

	# COPR packages (EL10 primarily). Add-on shape only: the repo is enabled,
	# disabled again at once, and the listed packages are installed from it
	# with --enablerepo so nothing else resolves from it. A COPR is not a
	# source for a desktop stack here -- GNOME on EL10 comes from the
	# tunaos-packages tier (see gnome.yaml) -- and PACKAGE-SOURCING.md lists
	# the remaining add-on entries as exceptions to retire.
	_TD_COPR_COUNT=$($YQ -r ".packages.${_TD_OS}.copr | length // 0" "${_TD_MANIFEST}" 2>/dev/null)
	for ((i = 0; i < _TD_COPR_COUNT; i++)); do
		_TD_COPR_REPO=$($YQ -r ".packages.${_TD_OS}.copr[$i].repo" "${_TD_MANIFEST}")
		readarray -t _TD_COPR_PKGS < <($YQ -r ".packages.${_TD_OS}.copr[$i].packages[]" "${_TD_MANIFEST}" 2>/dev/null || true)
		_TD_COPR_OPTS=$($YQ -r ".packages.${_TD_OS}.copr[$i].options // \"\"" "${_TD_MANIFEST}")

		# One transaction per provider name — listing them together made dnf
		# discard all of them whenever one was unmatched, which on EL10 is
		# always (#1016). See install_dnf_plugin_providers in lib.sh.
		install_dnf_plugin_providers
		if ! dnf -y copr enable "${_TD_COPR_REPO}"; then
			echo "TUNAOS_COPR_ENABLE_FAILED repo=${_TD_COPR_REPO} — packages from it will fall back to base repos" >&2
		fi
		dnf -y copr disable "${_TD_COPR_REPO}" || true
		_TD_REPO_ID="copr:copr.fedorainfracloud.org:$(echo "${_TD_COPR_REPO}" | tr '/' ':')"
		# A copr entry with no packages enables nothing for anyone: no later
		# block names the repo, and a stack must come from a tier, not a
		# COPR. Say so instead of running `dnf install` with no arguments.
		if ((${#_TD_COPR_PKGS[@]} == 0)); then
			echo "${_TD_COPR_REPO}: no packages listed -- nothing is installed from it (a desktop stack belongs in a repos: tier, not a copr)" >&2
			continue
		fi
		# shellcheck disable=SC2086
		if [[ "${IS_HUMMINGBIRD:-false}" == "true" ]]; then
			dnf -y --enablerepo="${_TD_REPO_ID}" install --skip-unavailable ${_TD_COPR_OPTS} "${_TD_COPR_PKGS[@]}" || install_available "${_TD_COPR_PKGS[@]}" || true
		else
			# Best-effort, but never silent: a failed COPR install used to
			# surface only later as a missing binary (#5691).
			_TD_COPR_LOG=$(mktemp)
			if ! dnf -y --enablerepo="${_TD_REPO_ID}" install ${_TD_COPR_OPTS} "${_TD_COPR_PKGS[@]}" 2>&1 | tee "${_TD_COPR_LOG}"; then
				echo "::warning title=dnf copr (${_TD_DESKTOP}/${_TD_COPR_REPO})::installed none of: ${_TD_COPR_PKGS[*]}" >&2
				TUNAOS_DNF_CONTEXT="${_TD_DESKTOP}/${_TD_COPR_REPO}" dnf_annotate_problem warning "${_TD_COPR_LOG}"
			fi
			rm -f "${_TD_COPR_LOG}"
		fi
	done

	_td_install_companions "${_TD_OS}"

	# Optional packages (best-effort)
	readarray -t _TD_OPTIONAL < <($YQ -r ".packages.${_TD_OS}.optional[]" "${_TD_MANIFEST}" 2>/dev/null || true)
	if ((${#_TD_OPTIONAL[@]} > 0)); then
		install_available "${_TD_OPTIONAL[@]}"
	fi

	# Optional group (e.g. fcitx5 — install all if the first one is available)
	readarray -t _TD_OPT_GROUP < <($YQ -r ".packages.${_TD_OS}.optional_group[]" "${_TD_MANIFEST}" 2>/dev/null || true)
	if ((${#_TD_OPT_GROUP[@]} > 0)); then
		_TD_FIRST="${_TD_OPT_GROUP[0]}"
		if dnf repoquery --available --qf '%{name}\n' "$_TD_FIRST" 2>/dev/null | grep -qx "$_TD_FIRST"; then
			dnf_retry -y install "${_TD_OPT_GROUP[@]}"
		else
			echo "Skipping optional group (${_TD_FIRST} not available in repos)"
		fi
	fi

	# ── Version locks ────────────────────────────────────────────────────────────
	readarray -t _TD_LOCKS < <($YQ -r '.versionlock[]' "${_TD_MANIFEST}" 2>/dev/null || true)
	if ((${#_TD_LOCKS[@]} > 0)); then
		# Ensure versionlock plugin is available
		dnf -y install python3-dnf-plugin-versionlock 2>/dev/null || true
		for lock in "${_TD_LOCKS[@]}"; do
			[[ -n "$lock" ]] && dnf versionlock add "$lock" 2>/dev/null || true
		done
	fi

	# ── Retire the build-only repos ──────────────────────────────────────────────
	# A file:// repo is a bind mount that exists for the duration of one RUN
	# (Containerfile.el10 mounts /run/utah-packages and
	# /run/gnome50-el10-packages out of digest-pinned OCI images). The .repo file
	# the loop above wrote is NOT scoped to that RUN -- 99-cleanup.sh runs in
	# base-no-de, before the desktop stages fork from it, so nothing removes it
	# and it ships. On a booted host the baseurl names a path that does not
	# exist, and the loop writes skip_if_unavailable=False, so it is not a
	# harmless stale entry: it fails every dnf transaction the user runs.
	#
	# Only the file:// ones go. The https tiers are reachable from a booted host
	# and some are deliberately left enabled (10-base-packages.sh writes
	# tunaos-hummingbird.repo the same way).
	for ((i = 0; i < _TD_REPO_COUNT; i++)); do
		_TD_RN=$($YQ -r ".packages.${_TD_OS}.repos[$i].name" "${_TD_MANIFEST}")
		_TD_RB=$($YQ -r ".packages.${_TD_OS}.repos[$i].baseurl" "${_TD_MANIFEST}")
		[[ -z "${_TD_RN}" || "${_TD_RN}" == "null" ]] && continue
		if [[ "${_TD_RB}" == file://* ]]; then
			rm -f "/etc/yum.repos.d/${_TD_RN}.repo"
			echo "Removed build-only repo ${_TD_RN} (${_TD_RB} is a bind mount, not a runtime path)"
		fi
	done

fi # end DNF path (el10/fedora)

# ── Display manager (all OSes) ───────────────────────────────────────────────
# Per-OS-section override beats the global key: the same desktop can ship a
# Wayland-native greeter (greetd) on one base and gdm on another during a
# transition. apt/pacman paths handle their own DM and exit earlier; this
# block is reached by el10/fedora/zypper/emerge.
# The per-OS section is only a map for some OSes: el10/fedora carry
# `display_manager:` alongside `packages:`, while zypper/emerge/apt/pacman are
# plain package LISTS. Indexing a list with a key makes yq exit non-zero —
#   Error: cannot index array with 'display_manager'
# — and `//` cannot rescue an error, only a null. That aborted the desktop
# install on every list-shaped base (sailfin, flounder, grouper, marlin,
# guppy), so check the node kind before reaching into it.
_TD_DM=""
if [[ "$($YQ -r ".packages.${_TD_OS} | type" "${_TD_MANIFEST}" 2>/dev/null)" == "!!map" ]]; then
	_TD_DM=$($YQ -r ".packages.${_TD_OS}.display_manager // \"\"" "${_TD_MANIFEST}" 2>/dev/null)
fi
if [[ -z "${_TD_DM}" || "${_TD_DM}" == "null" ]]; then
	_TD_DM=$($YQ -r '.display_manager // ""' "${_TD_MANIFEST}" 2>/dev/null)
fi
# Plasma 6.6 renamed SDDM to PlasmaLogin. The manifests declare the DM family
# ("sddm"), but on EL10 the image actually ships plasma-login-manager, whose
# scriptlet claims display-manager.service. Resolve the declared name to the
# unit this image really has, rather than editing every kde*.yaml -- the
# manifest states intent, the build resolves it.
#
# Getting this wrong is not a no-op. The block below FORCE-LINKS the resolved
# unit into graphical.target.wants, so leaving it as "sddm" pulls sddm.service
# into graphical.target while display-manager.service points at plasmalogin --
# two display managers racing for seat0/VT1, and the loser fails to start.
#
# _TD_DM is a BARE name here (".service" is appended at each use below), so
# this cannot call kde_dm_unit(), which returns a full unit name. Assigning
# "plasmalogin.service" would yield "plasmalogin.service.service": safe_enable
# swallows the failure, the -f test below is false so nothing is force-linked,
# and the image ships with no display manager enabled at all.
if [[ "${_TD_DM}" == "sddm" && -f /usr/lib/systemd/system/plasmalogin.service ]]; then
	echo "install-desktop: manifest declares sddm but image ships plasmalogin.service — resolving to plasmalogin"
	_TD_DM="plasmalogin"
fi
# Same shape, for COSMIC on apt. cosmic-greeter is not a rival display manager
# to greetd -- it IS greetd, wrapped:
#   ExecStart=greetd --config /etc/greetd/cosmic-greeter.toml   (vt = "1")
# and the deb declares `Provides: x-display-manager`, `Pre-Depends: greetd`.
# Its postinst then points /etc/systemd/system/display-manager.service at
# cosmic-greeter.service via debconf (the unit's own `[Install] Alias=` is
# commented out and debconf-managed), and it arrives as a cosmic-session
# dependency, so it is installed even though cosmic.yaml's apt list never names
# it.
#
# configure-desktop-runtime.sh already defers to that claim (it has to: its
# `systemctl enable` is not `|| true`, and the conflict killed the whole
# grouper:cosmic build in LUKS run 31135761136). This is the other half, and it
# is not cosmetic: leaving _TD_DM as the manifest's "greetd" force-links
# greetd.service into graphical.target.wants below, and Ubuntu's greetd.service
# carries `[Install] Alias=display-manager.service` and NO WantedBy=, so that
# link is the only thing that would ever start it. Two units then run `greetd`
# on vt1 -- both with Restart=always -- which is the two-DMs-racing-for-seat0
# failure the sibling-link cleanup below exists to prevent.
#
# Narrow on purpose, for the same reason as configure-desktop-runtime.sh: keyed
# on the alias the distro's own packaging has ALREADY set, not on
# cosmic-greeter.service merely existing. Fedora installs cosmic-greeter too,
# and its cosmic cells are green with greetd as the DM, so a package-presence
# test would repoint them; the symlink test cannot. (EL10 names cosmic-greeter
# directly via cosmic.yaml's el10 display_manager: its factory greetd ships no
# config.toml.)
if [[ "${_TD_DM}" == "greetd" ]]; then
	_TD_DM_ALIAS_NOW="$(readlink -f /etc/systemd/system/display-manager.service 2>/dev/null || true)"
	if [[ -n "${_TD_DM_ALIAS_NOW}" && -e "${_TD_DM_ALIAS_NOW}" ]] &&
		[[ "$(basename "${_TD_DM_ALIAS_NOW}")" == "cosmic-greeter.service" ]]; then
		echo "install-desktop: display-manager.service is already cosmic-greeter (greetd wrapper) — resolving greetd to cosmic-greeter"
		_TD_DM="cosmic-greeter"
	fi
fi

if [[ -n "${_TD_DM}" && "${_TD_DM}" != "null" ]]; then
	# One display manager. When the distro's packaging already points
	# display-manager.service at a different real display manager, `systemctl
	# enable` fails (safe_enable hides that), but the wants link below would
	# still pull the manifest's DM into graphical.target next to it. Build job
	# 141910005064 (bonito:xfce): manifest gdm, alias lightdm, both started on
	# the installed system and lightdm exited 1 (image-installer run
	# 46703632252, tunaOS#5257). Fail the build: the manifest names the wrong
	# display manager for this base. Fix the manifest, or resolve the name
	# above as for plasmalogin and cosmic-greeter.
	_TD_DM_HOLDER="$(tunaos_dm_alias_holder "${_TD_DM}")"
	if [[ -n "${_TD_DM_HOLDER}" ]]; then
		echo "ERROR: install-desktop: the manifest display manager is ${_TD_DM}, but display-manager.service already points at ${_TD_DM_HOLDER}.service." >&2
		echo "       Refusing to link ${_TD_DM}.service into graphical.target.wants: two display managers would start on VT 1 (tunaOS#5257)." >&2
		exit 1
	fi
	# wolffish greetd preset (tunaOS#5479): the shared wolffish preset disables
	# greetd.service for COSMIC, whose greeter runs greetd itself. xfce and niri
	# run greetd directly, so name it in a file that sorts first.
	if [[ "${_TD_OS}" == apk && "${_TD_DM}" == greetd ]]; then
		_TD_PRESET_DIR="${TUNAOS_SYSTEMD_PRESET_DIR:-/usr/lib/systemd/system-preset}"
		printf 'enable greetd.service\n' >"${_TD_PRESET_DIR}/40-tunaos-greetd.preset"
	fi
	safe_enable "${_TD_DM}.service"
	# openSUSE's gdm.service ships only `[Install] Alias=display-manager.service`
	# with no `WantedBy=graphical.target` (it relies on a distro preset +
	# openSUSE's own display-manager.service launcher, which our cross-distro
	# gdm alias replaces). So `systemctl enable gdm` creates the alias but leaves
	# graphical.target.wants empty — nothing pulls the DM at boot, and the image
	# comes up to a bare console (sailfin desktop Gate: "no graphical session").
	# Force the wants link so graphical.target starts the DM, matching the
	# WantedBy the rpm/deb DMs carry. Idempotent where enable already made it.
	if [[ -f "/usr/lib/systemd/system/${_TD_DM}.service" ]]; then
		mkdir -p /etc/systemd/system/graphical.target.wants
		ln -sf "/usr/lib/systemd/system/${_TD_DM}.service" \
			"/etc/systemd/system/graphical.target.wants/${_TD_DM}.service"
		# Exactly one DM may be pulled into graphical.target. sddm and
		# plasmalogin both ship on EL10 KDE (plasma-login-manager does not
		# Obsolete sddm), and if both are wanted they race for seat0/VT1 and
		# whichever loses reports "Failed to start". Drop the sibling's link.
		case "${_TD_DM}" in
		plasmalogin) rm -f /etc/systemd/system/graphical.target.wants/sddm.service ;;
		sddm) rm -f /etc/systemd/system/graphical.target.wants/plasmalogin.service ;;
		esac
		# ...and take over the display-manager.service alias. openSUSE's
		# displaymanager-sysconfig package ships
		# /etc/systemd/system/display-manager.service already, pointing at
		# display-manager-legacy.service (its own sysconfig-driven launcher).
		# systemd refuses to create an [Install] Alias over an existing
		# symlink, so `systemctl enable <dm>` does not merely skip the alias —
		# it FAILS outright:
		#   Failed to enable unit: File '/etc/systemd/system/display-manager.service'
		#   already exists and is a symlink to /usr/lib/systemd/system/display-manager-legacy.service
		# safe_enable swallows that (|| true). The wants-link above still
		# starts the DM, so the desktop comes up, but the alias keeps
		# resolving to the legacy launcher — and the runtime contract asserts
		# on the alias (`systemctl show -P Id display-manager.service` against
		# ^(gdm|gdm3|lightdm|greetd)\.service$). A working desktop would fail
		# its own contract. Point the alias at the DM we actually installed.
		# Idempotent and a no-op on rpm/deb bases, where enable already made
		# this exact link.
		#
		# But do NOT stomp an alias the distro has already pointed at a REAL
		# display manager. Measured on the published yellowfin:kde: Plasma 6.6
		# renamed SDDM to PlasmaLogin, plasma-login-manager's scriptlet sets
		# display-manager.service -> plasmalogin.service, and it does not
		# obsolete sddm, so BOTH units exist. kde.yaml says display_manager:
		# sddm, so an unconditional force here would repoint every EL10/Fedora
		# KDE image away from the DM the distro chose — silently changing which
		# greeter boots, and re-creating the conditions behind tunaOS#824
		# (autologin written for one DM, a different one running).
		#
		# Only claim the alias when it is absent, dangling, or held by
		# openSUSE's display-manager-legacy launcher — which is a sysconfig
		# shim, not a display manager, and is the case this exists for.
		_TD_ALIAS=/etc/systemd/system/display-manager.service
		_TD_ALIAS_TARGET="$(readlink -f "${_TD_ALIAS}" 2>/dev/null || true)"
		if [[ ! -e "${_TD_ALIAS}" ]] ||
			[[ -z "${_TD_ALIAS_TARGET}" ]] ||
			[[ ! -e "${_TD_ALIAS_TARGET}" ]] ||
			[[ "$(basename "${_TD_ALIAS_TARGET}")" == "display-manager-legacy.service" ]]; then
			ln -sf "/usr/lib/systemd/system/${_TD_DM}.service" "${_TD_ALIAS}"
		else
			echo "display-manager.service already points at $(basename "${_TD_ALIAS_TARGET}"); leaving it"
		fi
	fi
	# Server-oriented bootc bases such as AlmaLinux default to
	# multi-user.target. Enabling a display manager alone does not change the
	# boot target, so an otherwise complete desktop image would only reach a
	# console and its graphical runtime contract would never execute.
	systemctl set-default graphical.target
fi

# Wolfi (apk) ships no X server, only Xwayland, and SDDM's built-in default
# is DisplayServer=x11. configure-desktop-runtime.sh writes the Wayland greeter
# config through kde-sddm-wayland.sh, but only Containerfile.ubuntu runs it, so
# the wolffish:kde medium's SDDM ran Xorg, failed three times ("Tried to start
# Xorg before previous instance exited") and no session started
# (image-installer run 48794981702, live-boot). kde-sddm-wayland.sh does
# nothing where an X server exists.
if [[ "${_TD_OS}" == apk && "${_TD_DM}" == sddm ]]; then
	"${_TD_CTX}/build_scripts/desktop/kde-sddm-wayland.sh"
	command -v Xorg >/dev/null 2>&1 || command -v X >/dev/null 2>&1 || test -f /etc/sddm.conf.d/10-tunaos-wayland.conf
fi

# Wolfi ships no compiled locales: with glibc-locales installed, `locale -a`
# listed only C, C.utf8 and POSIX, and the installer's language page on the
# wolffish:gnome live medium was empty (image-installer run 47486712057). Build
# a UTF-8 locale for every source locale into locale-archive. Measured in
# wolfi-base on 2026-12-05: 347 locales, 198 MiB, the same scale as Fedora's
# glibc-all-langpacks. Wolfi's compiled glibc-locale-* packages were larger
# (315 MiB) and lacked hi_IN and vi_VN. The check after it fails the build on a
# short list, so an empty language page cannot ship again.
tunaos_wolfi_compile_locales() {
	local sources=/usr/share/i18n/locales count missing="" locale
	# shellcheck disable=SC2016 # $1 and ${l%%@*} expand in the inner sh.
	find "$sources" -maxdepth 1 -type f -regextype posix-extended \
		-regex '.*/[a-z]{2,3}_[A-Z]{2}(@[a-z]+)?' -printf '%f\n' |
		xargs -P "$(nproc)" -I{} sh -c '
			l="$1"; base="${l%%@*}"; mod=""
			case "$l" in *@*) mod="@${l#*@}" ;; esac
			localedef -i "$l" -c -f UTF-8 "${base}.UTF-8${mod}" ||
				echo "WARNING: localedef ${l} failed" >&2
		' _ {}
	count="$(locale -a | grep -c '\.utf8')"
	for locale in en_US.utf8 de_DE.utf8 fr_FR.utf8 es_ES.utf8 ja_JP.utf8 zh_CN.utf8 ar_EG.utf8 hi_IN.utf8; do
		locale -a | grep -qx "$locale" || missing+=" ${locale}"
	done
	echo "locales: ${count} UTF-8 locales compiled"
	if ((count < 300)) || [[ -n "$missing" ]]; then
		echo "ERROR: locale -a lists ${count} UTF-8 locales (need >= 300); missing:${missing:- none}" >&2
		echo "       The installer's language page and GNOME Initial Setup list only these." >&2
		exit 1
	fi
}

# ── Every language (all OSes but Hummingbird and Gentoo) ─────────────────────
# A desktop offers every language, as Fedora Workstation does. The installer's
# language page and GNOME Initial Setup list only the locales that libc has;
# a base with English only (or C.utf8 only) gave an English-only or empty list
# (bonito:tuna installer run 45755493549: "Could not read list of available
# locales from libc"). Installed size, measured 2026-11-26: about 225 MiB.
# Hummingbird has no glibc-all-langpacks (glibc-langpack-en stays). Gentoo
# builds locales with locale-gen from /etc/locale.gen; that is a separate
# change.
case "${_TD_OS}" in
el10 | fedora | rawhide | eln) _TD_LOCALES=(glibc-all-langpacks) ;;
apt) _TD_LOCALES=(locales-all) ;;
zypper) _TD_LOCALES=(glibc-locale) ;;
pacman) _TD_LOCALES=(glibc-locales) ;;
# Wolfi's glibc-locales holds only the locale sources (/usr/share/i18n), and
# localedef is its own package. tunaos_wolfi_compile_locales builds them below.
apk) _TD_LOCALES=(glibc-locales localedef) ;;
*) _TD_LOCALES=() ;;
esac
if ((${#_TD_LOCALES[@]} > 0)); then
	pkg_install "${_TD_LOCALES[@]}"
fi
if [[ "${_TD_OS}" == apk ]]; then
	tunaos_wolfi_compile_locales
fi

# ── No first-run account wizard ──────────────────────────────────────────────
# Plasma Setup (Fedora 44's KDE first-run wizard) creates the first account. The
# TunaOS installer already does, so plasma-setup.service autologged in as its own
# `plasma-setup` user and showed "Welcome to Plasma Desktop / Begin Setup" instead
# of the greeter: bonito-kde (iso-builder run 43940117929). tunaOS#4735 masked it
# only in configure-desktop-runtime.sh, which only Containerfile.ubuntu runs.
if [[ "${_TD_DESKTOP}" == kde* ]] && systemctl list-unit-files plasma-setup.service --no-legend 2>/dev/null | grep -q '^plasma-setup.service'; then
	systemctl mask plasma-setup.service
	echo "install-desktop: masked plasma-setup.service (the installer creates the account)"
fi

# COSMIC Initial Setup asks again, in the first session, what the installer
# asked (bonito:cosmic, run 45669552583). configure-desktop-runtime.sh has the
# reason why it cannot make the account in its place.
if [[ "${_TD_DESKTOP}" == cosmic* ]]; then
	rm -f /etc/xdg/autostart/com.system76.CosmicInitialSetup*.desktop
fi

# ── Disable desktop files ────────────────────────────────────────────────────
readarray -t _TD_DISABLE < <($YQ -r '.disable_desktop_files[]' "${_TD_MANIFEST}" 2>/dev/null || true)
for df in "${_TD_DISABLE[@]}"; do
	if [[ -n "$df" && -f "/usr/share/applications/${df}" ]]; then
		mv "/usr/share/applications/${df}" "/usr/share/applications/${df}.disabled"
	fi
done

# ── Post-install scripts ─────────────────────────────────────────────────────
readarray -t _TD_POST_SCRIPTS < <($YQ -r '.post_install[]' "${_TD_MANIFEST}" 2>/dev/null || true)
for script in "${_TD_POST_SCRIPTS[@]}"; do
	# Post-install helpers live alongside this installer in
	# build_scripts/desktop/, so manifests can reference them by bare name.
	if [[ -n "$script" && -f "${_TD_CTX}/build_scripts/desktop/${script}" ]]; then
		echo "Running post-install: ${script}"
		source "${_TD_CTX}/build_scripts/desktop/${script}"
	fi
done

# Inline post-install commands
readarray -t _TD_POST_INLINE < <($YQ -r '.post_install_inline[]' "${_TD_MANIFEST}" 2>/dev/null || true)
for cmd in "${_TD_POST_INLINE[@]}"; do
	if [[ -n "$cmd" ]]; then
		eval "$cmd"
	fi
done

# Desktop communities own their curated defaults as plain files. This keeps
# opinions reviewable and portable without creating a package for a few config
# files; any contributor can maintain experiences/<desktop>/files/.
_TD_EXPERIENCE_FILES="${_TD_CTX}/experiences/${_TD_DESKTOP}/files"
if [[ -d "${_TD_EXPERIENCE_FILES}" ]]; then
	echo "Applying curated ${_TD_DESKTOP} experience defaults"
	cp -a "${_TD_EXPERIENCE_FILES}/." /
fi

# The desktop transaction can replace selinux-policy (the GNOME 50 repo ships
# 43.1, whose subs_dist aliases /var/home onto /home while the image generates
# its home rules under HOME=/var/home). Align the aliases, then fail the build
# if any home path still resolves to default_t (tunaOS#4047). Both no-op where
# the image carries no SELinux policy.
#
# First make SELinux compile that policy from the package's modules: the EL10
# bases keep theirs in /etc/selinux (store-root), the package writes to
# /var/lib/selinux, so `semodule -B` kept the old modules (tunaOS#6079). This
# runs before the home labels because `semodule -B` regenerates them.
"${_TD_CTX}/build_scripts/selinux-policy-store.sh"
"${_TD_CTX}/build_scripts/checks/verify-selinux-policy-store.sh"
"${_TD_CTX}/build_scripts/selinux-home-labels.sh"
"${_TD_CTX}/build_scripts/checks/verify-selinux-home-labels.sh"

# A package transaction is not sufficient evidence that the requested desktop
# exists. Validate its session, compositor and display manager, then install a
# runtime contract checked by the VM promotion gate. The snosi-derived
# installed-system TAP checks (e2e-runtime-checks.sh) get their own unit, which
# runs only under the E2E harness (install-e2e-runtime-checks.sh, tunaOS#5193);
# scripts/iso-e2e.sh harvests their markers from the serial console.
# Every desktop verify-desktop-experience.sh accepts belongs here. pantheon was
# missing: configure-desktop-runtime.sh gave gurnard its unit, but marlin's
# pantheon takes this path, so marlin:pantheon booted to its greeter with no
# contract unit and the Gate waited 15 minutes for a marker nothing would
# print (run 47480398880; tests/test_every_contract_desktop_gets_its_unit.py).
if [[ "${_TD_DESKTOP}" == gnome || "${_TD_DESKTOP}" == kde || "${_TD_DESKTOP}" == niri || "${_TD_DESKTOP}" == cosmic || "${_TD_DESKTOP}" == xfce || "${_TD_DESKTOP}" == pantheon || "${_TD_DESKTOP}" == tuna ]]; then
	# Compile dconf databases now so verify-desktop-experience.sh doesn't
	# fail on uncompiled keyfiles. dconf-update.service handles this at
	# first boot and 40-services.sh runs `dconf update` in the base stage,
	# but desktop keyfiles land after that, so recompile here for the
	# build-time verify check.
	if command -v dconf &>/dev/null && compgen -G "/etc/dconf/db/*.d/*" >/dev/null 2>&1; then
		dconf update || true
	fi
	"${_TD_CTX}/build_scripts/checks/verify-desktop-experience.sh" "${_TD_DESKTOP}"
	install -Dm0755 "${_TD_CTX}/build_scripts/checks/verify-desktop-experience.sh" \
		/usr/libexec/tunaos/verify-desktop-experience

	# Branding contract — common to every desktop, plus per-desktop surfaces.
	# Run at build time here; at boot tunaos-branding-contract.service runs
	# the one runtime checker (install-branding-contract.sh, from
	# 90-image-info.sh), told which desktop this is by the drop-in below. The
	# branding scripts take the VARIANT (fish codename lookup), not the flavor.
	"${_TD_CTX}/build_scripts/checks/verify-branding.sh" "${IMAGE_NAME:-${_TD_DESKTOP}}"
	# Per-desktop artwork, when a variant has some (docs/BRANDING.md).
	"${_TD_CTX}/build_scripts/desktop/select-wallpaper.sh" "${_TD_DESKTOP}"
	case "${_TD_DESKTOP}" in
	gnome | tuna)
		# GNOME reads dconf, not /usr/share/backgrounds. marlin:gnome carried
		# every asset and showed the stock wallpaper, because no keyfile named
		# one (docs/BRANDING.md). The script writes the keyfiles AND compiles
		# them: `dconf update` above already ran, so a keyfile written here
		# would stay uncompiled until first boot.
		# Tuna also uses GDM; the post-install helper supplies only its scoped
		# accent overlay, not the compiled login-screen wordmark setting.
		TUNAOS_BRANDING_DESKTOP="${_TD_DESKTOP}" "${_TD_CTX}/build_scripts/desktop/gnome-set-branding.sh"
		TUNAOS_BRANDING_DESKTOP="${_TD_DESKTOP}" "${_TD_CTX}/build_scripts/checks/verify-branding-gnome.sh" "${IMAGE_NAME_VARIANT:-${IMAGE_NAME:-${_TD_DESKTOP}}}"
		# Initial Setup reads its own dconf profile and vendor.conf (#4408).
		"${_TD_CTX}/build_scripts/checks/verify-gnome-initial-setup.sh" "${IMAGE_NAME_VARIANT:-${IMAGE_NAME:-${_TD_DESKTOP}}}"
		install -Dm0755 "${_TD_CTX}/build_scripts/checks/verify-gnome-initial-setup.sh" \
			/usr/libexec/tunaos/verify-gnome-initial-setup
		;;
	kde)
		# Plasma's packages own /etc/xdg/kdeglobals and overwrite the copy
		# system_files laid down in the base stage, so the look-and-feel has to
		# be re-asserted here, after the install (#1008).
		"${_TD_CTX}/build_scripts/desktop/kde-set-look-and-feel.sh"
		"${_TD_CTX}/build_scripts/checks/verify-branding-kde.sh" "${IMAGE_NAME_VARIANT:-${IMAGE_NAME:-${_TD_DESKTOP}}}"
		;;
	cosmic | xfce | pantheon)
		# cosmic-bg's package ships its default background config, and
		# xfdesktop a compiled default backdrop, both naming stock art, so
		# this has to run after the install. The check stops the build when
		# the session or greeter default is not the variant wallpaper.
		"${_TD_CTX}/build_scripts/desktop/${_TD_DESKTOP}-set-branding.sh"
		"${_TD_CTX}/build_scripts/checks/verify-desktop-wallpaper.sh" "${_TD_DESKTOP}"
		install -Dm0755 "${_TD_CTX}/build_scripts/checks/verify-desktop-wallpaper.sh" \
			/usr/libexec/tunaos/verify-desktop-wallpaper
		;;
	niri)
		# The DMS greeter reads its wallpaper from its cache dir, which starts
		# empty; without one it draws DMS's mascot. The setter is a no-op where
		# greetd runs gtkgreet; the check stops the build when the greeter does
		# not resolve to the variant wallpaper and mark.
		"${_TD_CTX}/build_scripts/desktop/dms-greeter-set-branding.sh"
		"${_TD_CTX}/build_scripts/checks/verify-dms-first-login.sh"
		"${_TD_CTX}/build_scripts/checks/verify-dms-greeter.sh" "${IMAGE_NAME_VARIANT:-${IMAGE_NAME:-${_TD_DESKTOP}}}"
		install -Dm0755 "${_TD_CTX}/build_scripts/checks/verify-dms-greeter.sh" \
			/usr/libexec/tunaos/verify-dms-greeter
		"${_TD_CTX}/build_scripts/checks/verify-branding-niri.sh" "${IMAGE_NAME:-${_TD_DESKTOP}}"
		;;
	esac
	cat >/usr/lib/systemd/system/tunaos-desktop-contract.service <<EOF
[Unit]
Description=Verify TunaOS ${_TD_DESKTOP} desktop experience
# dconf-update.service compiles /etc/dconf/db/*.d keyfiles at boot. On bases
# where the compiled db is baked at build this is a no-op; on guppy:gnome the
# baked db was absent and the contract raced the compile at first boot,
# failing on "missing compiled dconf database" while dconf-update would have
# fixed it moments later (boot-gate run 32323551841). Order after it so the
# check judges the settled state — a genuinely broken dconf still fails.
After=display-manager.service dconf-update.service
Wants=dconf-update.service
# Wants=, not Requires=: a failed display manager must not skip the check
# that reports it (dm_inactive).
Wants=display-manager.service

[Service]
Type=oneshot
ExecStart=/usr/libexec/tunaos/verify-desktop-experience ${_TD_DESKTOP} --runtime
StandardOutput=journal+console
StandardError=journal+console
# 90 s stopped marlin:tuna before any marker on an emulated arm64 boot
# (run 51691671265); gnome needed 50 s there.
TimeoutStartSec=300

[Install]
WantedBy=graphical.target
EOF
	safe_enable tunaos-desktop-contract.service
	"${_TD_CTX}/build_scripts/install-branding-contract.sh" --desktop "${_TD_DESKTOP}"
	TUNAOS_BUILD_CONTEXT="${_TD_CTX}" "${_TD_CTX}/build_scripts/install-e2e-runtime-checks.sh" "${_TD_DESKTOP}"
fi

# Refresh the system font cache after every font this stage installed. The
# rebuilt EL10 fontconfig (gnome50-el10-packages) lacks stock el10's
# %transfiletriggerin on /usr/share/fonts, so installing a font RPM no
# longer runs fc-cache. With every mtime at 0 in the deployed image,
# fontconfig then trusts the stale cache and never sees the new font
# directories: emoji stayed tofu even with google-noto-color-emoji-fonts
# installed (tunaOS#4308, reported by keplersj).
if command -v fc-cache >/dev/null 2>&1; then
	HOME=/root fc-cache -fs || echo "::warning title=fc-cache failed (${_TD_DESKTOP})::font cache not refreshed" >&2
fi

# Re-assert TunaOS-owned files over the bluefin payload copied above
# (ujust shell completions, uupd notification drop-in); also done in
# 40-services.sh for base images.
"${_TD_CTX}/build_scripts/install-tunaos-overrides.sh"

"${_TD_CTX}/build_scripts/install-countme.sh"

emit_packages_manifest

# A failed hook, branding check, or package-manifest emission never leaves a
# successful package receipt. Native package presence is checked by verification.
if [[ "${_TUNA_DESKTOP_INSTALLED:-0}" == 1 ]]; then
	tunaos_desktop_contract_commit /usr/share/tunaos/desktop-package-contract.json
fi

# The dnf runs of this stage (and of install-zirconium.sh before it) wrote
# /var/log/dnf5.log again after 99-cleanup.sh removed it.
dnf_log_clean

printf "::endgroup::\n"
