#!/usr/bin/env bash

set -xeuo pipefail

source /run/context/build_scripts/lib.sh

rpmdb_stage2_guard

case "${1:-}" in
"base")
	# ── apt (Ubuntu/Debian) Niri path ──────────────────────────────────
	if [[ "$PKG_MGR" == "apt" ]]; then
		# AvengeMedia publishes the supported Niri + DMS stack for Ubuntu
		# 25.10+ (the same upstream desktop stack Zirconium consumes). Ubuntu
		# itself provides greetd. `greetd-spawn` is an RPM-only package name;
		# its PAM file is supplied by the Zirconium context in Containerfile.ubuntu.
		# Keep the PPA key scoped to these two repositories rather than trusting
		# it globally.
		. /etc/os-release
		# TunaOS branding replaces VERSION_CODENAME with the variant's fish
		# codename. UBUNTU_CODENAME deliberately retains the actual Launchpad
		# suite (for example, resolute) and must drive PPA source entries.
		codename="${UBUNTU_CODENAME:-${VERSION_CODENAME:?Ubuntu codename is required}}"
		install -d -m 0755 /etc/apt/keyrings
		curl -fsSL \
			'https://keyserver.ubuntu.com/pks/lookup?op=get&search=0x45FECBE587307AAA3F0A4BE9FC44813D2A7788B7' |
			gpg --dearmor --yes -o /etc/apt/keyrings/avengemedia.gpg
		cat >/etc/apt/sources.list.d/avengemedia.sources <<EOF
Types: deb
URIs: https://ppa.launchpadcontent.net/avengemedia/danklinux/ubuntu
Suites: ${codename}
Components: main
Signed-By: /etc/apt/keyrings/avengemedia.gpg

Types: deb
URIs: https://ppa.launchpadcontent.net/avengemedia/dms/ubuntu
Suites: ${codename}
Components: main
Signed-By: /etc/apt/keyrings/avengemedia.gpg
EOF
		apt-get update -qq
		# orca: the desktop contract requires a screen reader on every
		# image (require_screen_reader), and this list does not come from
		# tunaos.toml (tunaOS#4928).
		pkg_install niri greetd quickshell dms dms-greeter orca

		# Ubuntu does not package chezmoi, but upstream publishes signed release
		# artifacts including native .deb files. Keep it as system content without
		# embedding a second package manager solely to obtain one binary.
		CHEZMOI_VERSION=$(grep '^  chezmoi:' /run/context/image-versions.yaml | sed 's/.*"\(.*\)".*/\1/')
		CHEZMOI_VERSION_NUM=${CHEZMOI_VERSION#v}
		case "$(dpkg --print-architecture)" in
		amd64 | arm64) CHEZMOI_ARCH=$(dpkg --print-architecture) ;;
		*)
			echo "Unsupported chezmoi architecture: $(dpkg --print-architecture)" >&2
			exit 1
			;;
		esac
		CHEZMOI_SHA256=$(sed -n "/^  chezmoi_sha256:/,/^[^ ]/p" /run/context/image-versions.yaml |
			awk -v arch="$CHEZMOI_ARCH" '$1 == arch ":" {gsub(/"/, "", $2); print $2}')
		CHEZMOI_DEB="chezmoi_${CHEZMOI_VERSION_NUM}_linux_${CHEZMOI_ARCH}.deb"
		curl --retry 3 --fail -sSL \
			-o "/tmp/${CHEZMOI_DEB}" \
			"https://github.com/twpayne/chezmoi/releases/download/${CHEZMOI_VERSION}/${CHEZMOI_DEB}"
		echo "${CHEZMOI_SHA256}  /tmp/${CHEZMOI_DEB}" | sha256sum -c -
		apt-get install -y --no-install-recommends "/tmp/${CHEZMOI_DEB}"
		rm -f "/tmp/${CHEZMOI_DEB}"
		chezmoi --version

		# Install Niri ecosystem packages (mirrors the Fedora/EL10 set where
		# Ubuntu packages exist — excludes Fedora/COPR-only packages like
		# iio-niri and valent-git.)
		if apt-cache show brightnessctl &>/dev/null 2>&1; then
			pkg_install \
				brightnessctl \
				btop \
				cava \
				ddcutil \
				fastfetch \
				fcitx5-rime \
				flatpak \
				foot \
				fzf \
				gnome-disk-utility \
				gnome-keyring \
				libpam-gnome-keyring \
				just \
				khal \
				nautilus \
				python3-nautilus \
				ssh-askpass-gnome \
				pipewire \
				playerctl \
				udiskie \
				wl-clipboard \
				wl-mirror \
				wtype \
				xdg-desktop-portal-gtk \
				xdg-desktop-portal-gnome \
				xdg-terminal-exec \
				xdg-user-dirs \
				xwayland-satellite \
				systemd-zram-generator
		fi

		# Build/install glib schemas (required for dconf/gsettings)
		if command -v glib-compile-schemas &>/dev/null; then
			glib-compile-schemas /usr/share/glib-2.0/schemas
		fi

		# Apply Niri-specific system file overrides from Zirconium
		copy_systemfiles_for niri

		exit 0
	fi
	# Containerfile.ubuntu is the only caller. The RPM bases build niri from
	# [desktops.niri] in tunaos.toml through install-desktop.sh.
	echo "ERROR: niri.sh supports apt only, not ${PKG_MGR}" >&2
	exit 1
	;;
esac
