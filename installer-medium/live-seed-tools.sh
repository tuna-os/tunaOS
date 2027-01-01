#!/usr/bin/env bash
# Give the live layer of a btrfs seed medium its tools (tunaOS#4908, #6497).
#
# Usage: live-seed-tools.sh SEED BACKEND   (Containerfile.live, on the cell base)
#
# Only with SEED=1: every other medium stays the product layer. btrfs makes the
# root, adds the sprout in the initrd and moves the live system, so this runs
# before the initramfs build. On a composefs cell medium-migrate-finish also
# needs fsverity. The packages stay on the installed system: the installer
# moves the live one.
set -euo pipefail

seed="${1:-0}" backend="${2:-ostree}"
[[ "${seed}" = 1 ]] || exit 0

missing() {
	command -v btrfs >/dev/null && command -v mkfs.btrfs >/dev/null || echo btrfs
	[[ "${backend}" != composefs ]] || command -v fsverity >/dev/null || echo fsverity
}
[[ -n "$(missing)" ]] || {
	echo "live-seed-tools: the image has its tools"
	exit 0
}

pkgs=(btrfs-progs)
[[ "${backend}" != composefs ]] || pkgs+=(fsverity-utils)
if command -v apt-get >/dev/null; then
	[[ "${backend}" != composefs ]] || pkgs=(btrfs-progs fsverity)
	# bootc images reset /var (live-polkit.sh).
	mkdir -p /var/cache/apt/archives/partial /var/lib/apt/lists/partial /var/log/apt
	apt-get update -qq
	DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${pkgs[@]}"
	apt-get clean
	rm -rf /var/lib/apt/lists/*
elif command -v dnf5 >/dev/null; then
	dnf5 install -y --setopt=install_weak_deps=False "${pkgs[@]}"
elif command -v dnf >/dev/null; then
	dnf install -y --setopt=install_weak_deps=False "${pkgs[@]}"
elif command -v zypper >/dev/null; then
	pkgs[0]=btrfsprogs
	zypper --non-interactive install -y --no-recommends "${pkgs[@]}"
elif command -v pacman >/dev/null; then
	pacman -Sy --noconfirm --needed "${pkgs[@]}"
else
	echo "live-seed-tools: error: no package manager that this script knows" >&2
	exit 1
fi
left="$(missing)"
[[ -z "${left}" ]] || {
	echo "live-seed-tools: error: still missing: ${left//$'\n'/, }" >&2
	exit 1
}
echo "live-seed-tools: installed ${pkgs[*]}"
