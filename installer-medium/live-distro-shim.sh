#!/usr/bin/env bash
# Put the distro's own signed shim in the live layer (tunaOS#4955).
# Containerfile.live runs this on the cell base.
#
# Usage: live-distro-shim.sh [PACKAGE]
#
# `bootc install --bootloader systemd` installs systemd-boot only, and the
# Debian and openSUSE images ship no shim, so firmware with Secure Boot on has
# nothing to start. PACKAGE comes from shim_package in secure-boot/bases.toml,
# and only for a Secure Boot build of a systemd-boot cell. With no PACKAGE this
# script changes nothing.
#
# The package is downloaded from the repositories of the image (apt and zypper
# check it against the signed index) and unpacked, not installed: the shim
# packages carry dependencies or scripts that manage a GRUB install.
# secureboot.py stage-distro verifies the files before they reach the ESP.
# DISTRO_SHIM_ROOT is for the test suite; a build leaves it unset.
set -euo pipefail

package="${1:-}"
root="${DISTRO_SHIM_ROOT:-}"
# Where distro-files.sh takes the two files from.
dest="${root}/usr/lib/tunaos/secure-boot/distro/shimx64.efi.signed"
loader="${root}/usr/lib/systemd/boot/efi/systemd-bootx64.efi"

[[ -n "${package}" ]] || exit 0

fail() {
	echo "live-distro-shim: error: $*" >&2
	exit 1
}

work="$(mktemp -d)"
trap 'rm -rf -- "${work}"' EXIT
mkdir "${work}/x"

if command -v apt-get >/dev/null 2>&1; then
	# Read from shim-signed 1.51~1+deb13u1+16.1-2~deb13u1 (trixie) and
	# 1.51+16.1-2 (sid) on 2026-12-23.
	shim=usr/lib/shim/shimx64.efi.signed
	arch="$(dpkg --print-architecture)"
	[[ "${arch}" = "amd64" ]] || fail "${package}: ${arch} is not supported yet, only amd64"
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
	file="${debs[0]##*/}"
elif command -v zypper >/dev/null 2>&1; then
	# Read from shim-16.1-4.3 and systemd-boot-262.2-2.2 (Tumbleweed oss) on
	# 2026-12-30. shim.efi there is the NX build; bases.toml evidence and this
	# path use shim-opensuse.efi. It has Microsoft's 2011 and 2023 signatures.
	shim=usr/share/efi/x86_64/shim-opensuse.efi
	arch="$(rpm --eval '%{_arch}')"
	[[ "${arch}" = "x86_64" ]] || fail "${package}: ${arch} is not supported yet, only x86_64"
	# openSUSE signs systemd-boot in place, so there is no .signed file.
	[[ -f "${loader}" ]] || fail "the image has no /${loader#"${root}/"}"
	zypper --non-interactive --pkg-cache-dir "${work}/cache" download "${package}"
	mapfile -t rpms < <(find "${work}/cache" -name '*.rpm')
	[[ ${#rpms[@]} -eq 1 ]] || fail "zypper download ${package} left no single .rpm"
	# rpm2archive comes with rpm; the image need not have cpio.
	rpm2archive - <"${rpms[0]}" | tar -xzf - -C "${work}/x"
	zypper --non-interactive clean --all
	file="${rpms[0]##*/}"
	# distro-files.sh takes systemd-boot under the .signed name, as Debian ships it.
	install -m0644 "${loader}" "${loader}.signed"
else
	fail "${package}: only an apt or zypper base is supported yet"
fi

[[ -f "${work}/x/${shim}" ]] || fail "${package} has no /${shim}"
install -Dm0644 "${work}/x/${shim}" "${dest}"
echo "live-distro-shim: ${file}: ${dest##*/} is in the live layer"
