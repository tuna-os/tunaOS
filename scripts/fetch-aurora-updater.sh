#!/usr/bin/env bash
# Get Aurora's update-aura packages, unpacked, for tests/aurora_updater/bootbin.py.
#
# Usage: fetch-aurora-updater.sh <empty directory>
#
# It writes <directory>/fedora, <directory>/debian and <directory>/arch. Needs bsdtar and dpkg-deb.
# The Fedora RPM is one release asset. Ubuntu publishes its whole repository as
# one archive, so the .deb is read out of the stream.
set -euo pipefail

FEDORA_URL=https://github.com/aurora-silicon/fedora-aurora/releases/download/testing-f45-20261224.2/update-aura-20261124-37.fc45.aurora.noarch.rpm
FEDORA_SHA256=5f2152bd7d50b2b6974d827caff55bc39705f7e0de7061871edb14e4a4cd5c96
DEBIAN_URL=https://github.com/aurora-silicon/ubuntu-aurora/releases/download/testing-20261224.162/ubuntu-aurora-repository.tar
DEBIAN_MEMBER='*/update-aura_20261023-22_all.deb'
DEBIAN_SHA256=d4b35d0e3579c9a2b01284e51a7d35bcb88dd331b3b223086bc4bb325ffecd68
ARCH_URL=https://github.com/aurora-silicon/alarm-aurora/releases/download/testing-20261225.2/update-aura-20261023-33-any.pkg.tar.xz
ARCH_SHA256=92fecc8eeb5d3104f81e1ce0d97ae1638813abf6b336d5b6e13f7a00d34a8321

dest="${1:?usage: fetch-aurora-updater.sh <directory>}"
work="$(mktemp -d)"
trap 'rm -rf "${work:?}"' EXIT
mkdir -p "$dest/fedora" "$dest/debian" "$dest/arch"

curl -fsSL --retry 3 "$FEDORA_URL" -o "$work/update-aura.rpm"
echo "${FEDORA_SHA256}  $work/update-aura.rpm" | sha256sum --check --quiet -
bsdtar -xf "$work/update-aura.rpm" -C "$dest/fedora"

curl -fsSL --retry 3 "$DEBIAN_URL" | tar -x -C "$work" --wildcards "$DEBIAN_MEMBER"
deb="$(find "$work" -name 'update-aura_*.deb')"
echo "${DEBIAN_SHA256}  ${deb}" | sha256sum --check --quiet -
dpkg-deb -x "$deb" "$dest/debian"

curl -fsSL --retry 3 "$ARCH_URL" -o "$work/update-aura.pkg.tar.xz"
echo "${ARCH_SHA256}  $work/update-aura.pkg.tar.xz" | sha256sum --check --quiet -
bsdtar -xf "$work/update-aura.pkg.tar.xz" -C "$dest/arch"
