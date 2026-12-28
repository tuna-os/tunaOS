#!/bin/bash
# build-shadow.sh OUT
#
# Builds the account tools of Ubuntu's passwd package with
# snapper/shadow/*.patch and puts them under OUT. The reason is in the patch.
# The source follows the archive, as the base's own uidmap part does: when the
# patch no longer applies, the build stops here.
set -euo pipefail
OUT="${1:?usage: build-shadow.sh OUT}"
PATCHES=/src/shadow
export DEBIAN_FRONTEND=noninteractive

sed -i 's/^Types: deb$/Types: deb deb-src/' /etc/apt/sources.list.d/*.sources
apt-get update -y
apt-get install -y --no-install-recommends build-essential ca-certificates dpkg-dev fakeroot
work="$(mktemp -d)"
cd "$work"
apt-get source shadow
src="$(find . -maxdepth 1 -type d -name 'shadow-*' | head -1)"
[ -n "$src" ]
apt-get build-dep -y "./${src}"
for p in "$PATCHES"/*.patch; do patch -d "$src" -p1 <"$p"; done
(cd "$src" && DEB_BUILD_OPTIONS="nocheck parallel=$(nproc)" dpkg-buildpackage -d -b -us -uc -P nodoc)
dpkg-deb -x passwd_*.deb "$work/passwd"
for tool in useradd usermod userdel newusers; do
	install -Dm755 "$work/passwd/usr/sbin/$tool" "$OUT/usr/sbin/$tool"
done
