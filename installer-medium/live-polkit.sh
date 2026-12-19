#!/usr/bin/env bash
# Give the live layer a polkit daemon when the cell image has none
# (tunaOS#5289). Containerfile.live runs this on the cell base.
#
# The live installer cannot start without polkitd. Debian and Ubuntu build
# flatpak against libmalcontent, so `flatpak run` asks accounts-daemon for the
# parental controls of the user, and accounts-daemon asks polkit. With no
# polkit daemon, flatpak stops before the app starts. Run 46703632252:
#   grouper:cosmic  medium-live-installer: error: Not allowed to query
#                   parental controls data for user 1000
#   grouper:xfce    org.freedesktop.PolicyKit1 was not provided by any
#                   .service files
# The apt XFCE and COSMIC images install their desktop with
# --no-install-recommends, which drops polkitd (flatpak only recommends it).
# The polkit rules of the live layer (build-medium.sh) also need the daemon.
# The live ISO installs it in the same way (ensure_polkit in
# live-iso/common/src/customize-live.sh).
#
# The package stays on an installed system: the installer copies the medium.
# POLKIT_ROOT is for the test suite; a build leaves it unset.
set -euo pipefail

root="${POLKIT_ROOT:-}"
service="${root}/usr/share/dbus-1/system-services/org.freedesktop.PolicyKit1.service"

if [[ -f "${service}" ]]; then
	echo "live-polkit: the image has a polkit daemon"
	exit 0
fi

echo "live-polkit: the image has no polkit daemon; installing it"
if command -v apt-get >/dev/null 2>&1; then
	# bootc images reset /var, so apt's working directories can be missing:
	# "Archives directory /var/cache/apt/archives/partial is missing"
	# (customize-live.sh, grouper:cosmic).
	mkdir -p "${root}/var/cache/apt/archives/partial" \
		"${root}/var/lib/apt/lists/partial" "${root}/var/log/apt"
	apt-get update -qq
	DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends polkitd
	apt-get clean
	rm -rf "${root}/var/lib/apt/lists/"*
elif command -v dnf5 >/dev/null 2>&1; then
	dnf5 install -y --setopt=install_weak_deps=False polkit
elif command -v dnf >/dev/null 2>&1; then
	dnf install -y --setopt=install_weak_deps=False polkit
elif command -v zypper >/dev/null 2>&1; then
	zypper --non-interactive install -y --no-recommends polkit
elif command -v pacman >/dev/null 2>&1; then
	pacman -Sy --noconfirm --needed polkit
# Wolfi (wolffish): polkit ships the PolicyKit1 D-Bus service (measured in wolfi-base).
elif command -v apk >/dev/null 2>&1; then
	apk add --no-cache polkit
else
	echo "live-polkit: error: no package manager that this script knows (apt-get, dnf5, dnf, zypper, pacman, apk)" >&2
	exit 1
fi

if [[ ! -f "${service}" ]]; then
	echo "live-polkit: error: polkit is installed, but ${service#"${root}"} is missing" >&2
	exit 1
fi
echo "live-polkit: polkit daemon installed"
