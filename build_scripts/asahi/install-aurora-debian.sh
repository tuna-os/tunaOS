#!/usr/bin/env bash
# Install the Aurora Silicon kernel, Mesa and boot chain on Debian sid.
#
# Trial only (ADR 0020, #6090): overlay/asahi.sh calls this for
# ASAHI_STACK=aurora, and no published image does. The packages are the ones
# that github.com/aurora-silicon/debian-aurora publishes. Aurora builds them on
# Debian testing. They do not install on trixie: mesa-vulkan-drivers needs
# libc6 >= 2.43, and trixie has 2.41.
#
# Aurora serves a moving `testing` feed, so this pins one release: its
# repository archive, by sha256. The archive holds the signed Release file and
# the packages, and apt reads it as a file: repository.
#
# boot.bin has one owner: update-aura, with the units that it ships.
set -xeuo pipefail

AURORA_RELEASE=testing-20261231.475
ARCHIVE_SHA256=9861ba844b6dfa356367809dfa6cae15493cd5cca14c9754ed4f0f6218885a4e
KEY_SHA256=490fff30728fe14512f67bf3dec3056b9520d6e6926dfc3e1f04de62bb0e4ecb
DEBIAN_AURORA_COMMIT=7e100b3548465e2d56c0262a8dd702726c20ba70
# The Debian testing snapshot that Aurora built this release from
# (images/base.json at that commit). sid has moved on to libonnxruntime 1.32,
# and Aurora's pipewire modules still need 1.23.
TESTING_SNAPSHOT=20261228T023028Z

ARCHIVE_URL="https://github.com/aurora-silicon/debian-aurora/releases/download/${AURORA_RELEASE}/debian-aurora-repository.tar"
KEY_URL="https://raw.githubusercontent.com/aurora-silicon/debian-aurora/${DEBIAN_AURORA_COMMIT}/packages/aurora-archive-keyring/keys/aurora-debian-archive.asc"
SOURCES=/etc/apt/sources.list.d
PREFERENCES=/etc/apt/preferences.d

die() {
	echo "ERROR: $*" >&2
	exit 1
}

grep -qs sid /etc/debian_version || die "the Aurora stack needs Debian sid, this is $(cat /etc/debian_version 2>/dev/null)"

WORK="$(mktemp -d)"
# The repositories must not stay in the image, also when a step fails.
cleanup() {
	rm -rf "${WORK:?}"
	rm -f "${SOURCES}/aurora-trial.sources" "${SOURCES}/zz-aurora-trial-testing.sources" \
		"${PREFERENCES}/aurora-trial.pref"
}
trap cleanup EXIT
# apt's unprivileged download user reads the file: repository.
chmod 0755 "$WORK"

fetch() { # url, sha256, destination
	curl -fsSL --retry 3 "$1" -o "$3"
	echo "$2  $3" | sha256sum --check --quiet - || die "$1 does not match its pinned sha256"
}
fetch "$KEY_URL" "$KEY_SHA256" "${WORK}/aurora.asc"
fetch "$ARCHIVE_URL" "$ARCHIVE_SHA256" "${WORK}/repository.tar"
mkdir "${WORK}/repo"
tar -xf "${WORK}/repository.tar" -C "${WORK}/repo" --no-same-owner
rm "${WORK}/repository.tar"
chmod -R a+rX "${WORK}/repo"
chmod a+r "${WORK}/aurora.asc"

# Check-Valid-Until: a Release file is valid for seven days, and the pin is by
# content, so its age says nothing.
cat >"${SOURCES}/aurora-trial.sources" <<-SRC
	Types: deb
	URIs: file://${WORK}/repo
	Suites: aurora
	Components: main
	Signed-By: ${WORK}/aurora.asc
	Check-Valid-Until: no
SRC
# zz-: a package that sid and the snapshot both have comes from the sid mirror,
# which is listed first; snapshot.debian.org is slow.
cat >"${SOURCES}/zz-aurora-trial-testing.sources" <<-SRC
	Types: deb
	URIs: http://snapshot.debian.org/archive/debian/${TESTING_SNAPSHOT}
	Suites: forky
	Components: main
	Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg
	Check-Valid-Until: no
SRC
# Above 1000, so apt also goes down to Aurora's build of a package that the
# desktop installed: sid's pipewire 1.6.12-1+b2 is newer than Aurora's
# 1.6.12-1+b1+aurora1. From testing, only the two libraries that sid dropped.
cat >"${PREFERENCES}/aurora-trial.pref" <<-PREF
	Package: *
	Pin: release o=Aurora Silicon
	Pin-Priority: 1001

	Package: *
	Pin: release n=forky
	Pin-Priority: -1

	Package: libonnxruntime1.23 libonnxruntime-providers
	Pin: release n=forky
	Pin-Priority: 990
PREF
apt-get update -y

# The desktop's PipeWire packages must come from Aurora too: speakerguardd needs
# its `pipewire-speaker-graph`, and the parts require each other exactly.
PIPEWIRE=()
for pkg in $(dpkg-query -W -f '${Package}\n' 'pipewire*' 'libpipewire*' 'libspa-*' 'gstreamer1.0-pipewire' 2>/dev/null); do
	if apt-cache madison "$pkg" | grep -q "file:${WORK}/repo"; then PIPEWIRE+=("$pkg"); fi
done

# The Aurora kernel does not replace Debian's, so remove Debian's first.
apt-get purge -y --allow-remove-essential 'linux-image-*' 'linux-headers-*' 2>/dev/null || true

# The package hooks run update-aura, which mounts the ESP of the machine that it
# runs on. Turn it off for this transaction, so a build on a Mac cannot write
# that Mac's boot.bin.
export AURA_UPDATE_DISABLED=1

# Kernel, Mesa and boot chain only work together, so one transaction. tiny-dfr
# (the Touch Bar) comes from Debian.
# --force-overwrite: sid's Mesa has drirc files in mesa-libgallium that Aurora's
# has in libgl1-mesa-dri, and dpkg unpacks libgl1-mesa-dri first.
DEBIAN_FRONTEND=noninteractive apt-get -o Dpkg::Options::="--force-confold" \
	-o Dpkg::Options::="--force-overwrite" install -y \
	--no-install-recommends --allow-downgrades \
	linux-image-aurora aura uboot-aurora update-aura aurora-firmware \
	mesa-libgallium libgl1-mesa-dri libegl-mesa0 libglx-mesa0 libgbm1 mesa-vulkan-drivers \
	"${PIPEWIRE[@]}" tiny-dfr

for pkg in mesa-vulkan-drivers libgl1-mesa-dri linux-image-aurora; do
	version="$(dpkg-query -W -f '${Version}' "$pkg")"
	apt-cache madison "$pkg" | grep "file:${WORK}/repo" | grep -qF "$version" ||
		die "${pkg} ${version} is not Aurora's build"
done

KVER="$(dpkg-query -W -f '${Depends}' linux-image-aurora | grep -oE 'linux-image-[0-9][^ ,]*' | sed 's/^linux-image-//')"
[ -d "/usr/lib/modules/${KVER}" ] || die "no module directory for the Aurora kernel ${KVER}"
# Debian keeps the kernel config in /boot, which does not reach the image; the
# 16K page size is read from it.
cp "/boot/config-${KVER}" "/usr/lib/modules/${KVER}/config"
# asahi.sh selects the newest directory in /usr/lib/modules.
touch "/usr/lib/modules/${KVER}"
# boot.bin on bootc (ADR 0020).
"$(dirname "$0")/install-aurora-bootbin.sh"
echo "Aurora stack installed: ${AURORA_RELEASE}, kernel ${KVER}"

# The login screen waits for the Apple GPU, as on Aurora's own images.
"$(dirname "$0")/install-aurora-platform.sh"
