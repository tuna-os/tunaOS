#!/usr/bin/env bash
# Put the distro's own signed shim in the live layer (tunaOS#4955).
# Containerfile.live runs this on the cell base.
#
# Usage: live-distro-shim.sh [PACKAGE]
#
# `bootc install --bootloader systemd` installs systemd-boot only, and the
# Debian images ship no shim, so firmware with Secure Boot on has nothing to
# start. PACKAGE comes from shim_package in secure-boot/bases.toml, and only
# for a Secure Boot build of a systemd-boot cell. With no PACKAGE this script
# changes nothing.
#
# The package is downloaded from the suite of the image (apt checks it against
# the signed index) and unpacked, not installed: shim-signed depends on
# packages, and has maintainer scripts, that manage a GRUB install.
# secureboot.py stage-distro verifies the file before it reaches the ESP.
# DISTRO_SHIM_ROOT is for the test suite; a build leaves it unset.
set -euo pipefail

package="${1:-}"
root="${DISTRO_SHIM_ROOT:-}"
# Read from shim-signed 1.51~1+deb13u1+16.1-2~deb13u1 (trixie) and 1.51+16.1-2
# (sid) on 2026-12-23.
shim=usr/lib/shim/shimx64.efi.signed

[[ -n "${package}" ]] || exit 0

fail() {
	echo "live-distro-shim: error: $*" >&2
	exit 1
}
command -v apt-get >/dev/null 2>&1 || fail "${package}: only an apt base is supported yet"
arch="$(dpkg --print-architecture)"
[[ "${arch}" = "amd64" ]] || fail "${package}: ${arch} is not supported yet, only amd64"

work="$(mktemp -d)"
trap 'rm -rf -- "${work}"' EXIT
# bootc images reset /var, so apt's working directories can be missing
# (live-polkit.sh).
mkdir -p "${root}/var/cache/apt/archives/partial" \
	"${root}/var/lib/apt/lists/partial" "${root}/var/log/apt"
apt-get update -qq
(cd "${work}" && apt-get download "${package}")
debs=("${work}"/*.deb)
[[ ${#debs[@]} -eq 1 && -f "${debs[0]}" ]] || fail "apt-get download ${package} left no single .deb"
dpkg-deb -x "${debs[0]}" "${work}/x"
apt-get clean
rm -rf "${root}/var/lib/apt/lists/"*

[[ -f "${work}/x/${shim}" ]] || fail "${package} has no /${shim}"
install -Dm0644 "${work}/x/${shim}" "${root}/usr/lib/tunaos/secure-boot/distro/${shim##*/}"
echo "live-distro-shim: ${debs[0]##*/}: ${shim##*/} is in the live layer"
