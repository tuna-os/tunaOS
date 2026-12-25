#!/usr/bin/env bash
# Install the Aurora Silicon kernel, Mesa and boot chain on Ubuntu 26.04.
#
# ubuntu-kernel.sh calls this for ENABLE_ASAHI=1 (ADR 0020, #6090).
#
# Aurora serves only a moving `testing` feed, so this pins one release. Its
# asset is the whole apt repository: InRelease signs the Packages index, and
# the index gives the sha256 of every .deb. The two pins move together.
#
# The release's Release file expires seven days after Aurora signed it, and only
# the served feed refreshes the date. The sha256 pin fixes the content, so apt
# is told not to check the date.
#
# boot.bin has one owner: update-aura, with aurora-stage2-commit.service and its
# guard timer. In an image build update-aura has no device tree and writes no
# boot.bin. install-aurora-bootbin.sh makes it follow a bootc upgrade or
# rollback; no Mac has shown that yet.
set -xeuo pipefail

AURORA_RELEASE=testing-20261224.162
ARCHIVE_SHA256=e819bfc8ee8f379351fca80479c56ab51e1cab0a72841037d57e15e3cfb1de44
KEY_FINGERPRINT=EC1D8379B48ADD58D5C8A74E52BF31CC0019FCFE

ARCHIVE_URL="https://github.com/aurora-silicon/ubuntu-aurora/releases/download/${AURORA_RELEASE}/ubuntu-aurora-repository.tar"
KEY="$(dirname "$0")/aurora-apt-archive.asc"
SOURCE_LIST=/etc/apt/sources.list.d/aurora-snapshot.list
PREFERENCES=/etc/apt/preferences.d/aurora-snapshot.pref

die() {
	echo "ERROR: $*" >&2
	exit 1
}

for tool in curl gpg gpgv tar sha256sum; do
	command -v "$tool" >/dev/null || die "the Aurora stack needs ${tool} to verify its packages"
done

WORK="$(mktemp -d)"
# The repository and the pins must not stay in the image, also when a step fails.
cleanup() {
	rm -rf "${WORK:?}"
	rm -f "$SOURCE_LIST" "$PREFERENCES"
}
trap cleanup EXIT
# apt reads file:// repositories as the _apt user.
chmod 0755 "$WORK"
export GNUPGHOME="${WORK}/gnupg"
install -d -m 0700 "$GNUPGHOME"

# ── Verify: key, then archive bytes, then the signed Release ────────────────
# One primary key, and it is the pinned one. apt trusts every key in the file.
FOUND="$(gpg --batch --with-colons --show-keys "$KEY" |
	awk -F: '$1 == "pub" { primary = 1 } $1 == "fpr" && primary { print $10; primary = 0 }')"
[ "$FOUND" = "$KEY_FINGERPRINT" ] ||
	die "the Aurora key has fingerprint '${FOUND}', expected ${KEY_FINGERPRINT}"
curl -fsSL --retry 3 "$ARCHIVE_URL" -o "${WORK}/repo.tar"
echo "${ARCHIVE_SHA256}  ${WORK}/repo.tar" | sha256sum --check --quiet - ||
	die "the repository archive of ${AURORA_RELEASE} does not match its pinned sha256"
REPO="${WORK}/repo"
mkdir "$REPO"
tar -xf "${WORK}/repo.tar" -C "$REPO" --no-same-owner
rm "${WORK}/repo.tar"
INRELEASE="${REPO}/dists/aurora/InRelease"
[ -f "$INRELEASE" ] || die "the archive has no dists/aurora/InRelease; it cannot be an apt repository"
gpg --batch --output "${WORK}/key.gpg" --dearmor "$KEY"
chmod 0644 "${WORK}/key.gpg"
# apt only warns about a bad signature, so check it here first.
gpgv --keyring "${WORK}/key.gpg" --output "${WORK}/Release" "$INRELEASE" ||
	die "the signature of InRelease is not valid"
grep -qx 'Origin: Aurora Silicon' "${WORK}/Release" ||
	die "the signed Release is not from Aurora Silicon"

# ── Allowlist ───────────────────────────────────────────────────────────────
# The repository also forks mutter, NetworkManager, bluez and others. Every
# package of it is blocked, then these are allowed. A new fork must be added
# here by hand. Solved against resolute arm64 for the release above.
ALLOWED=(
	linux-image-aurora 'linux-image-*-aurora' aurora-userpages
	aura uboot-aurora update-aura
	# update-aura requires these to manage the boot stub.
	aurora-stub-tools aurora-bless aurora-nvram
	# The kernel requires aurora-audio and avd-fw, which require the rest.
	avd-fw aurora-audio alsa-ucm-conf-aurora aurora-speaker-upgrade speakerguardd-v2
	alsa-utils
	# The kernel Breaks older Mesa, and the whole set must match.
	libgl1-mesa-dri libegl-mesa0 libglx-mesa0 libgbm1 mesa-libgallium mesa-vulkan-drivers
	libdrm2 libdrm-common libdrm-amdgpu1
	# aurora-audio needs Aurora's PipeWire and WirePlumber. Ubuntu's plugins
	# require the PipeWire of the same version, so take those from Aurora too.
	pipewire pipewire-bin pipewire-pulse pipewire-alsa pipewire-audio gstreamer1.0-pipewire
	libpipewire-0.3-0t64 libpipewire-0.3-common libpipewire-0.3-modules
	libspa-0.2-modules libspa-0.2-bluetooth
	wireplumber libwireplumber-0.5-0
)

cat >"$PREFERENCES" <<-EOF
	Package: *
	Pin: release o=Aurora Silicon
	Pin-Priority: -1

	Package: ${ALLOWED[*]}
	Pin: release o=Aurora Silicon
	Pin-Priority: 1001
EOF
echo "deb [arch=arm64 signed-by=${WORK}/key.gpg check-valid-until=no] file://${REPO} aurora main" >"$SOURCE_LIST"
apt-get update -y

# update-aura takes the device tree as proof that it runs on a Mac, and then
# writes the ESP. Hide it, so a build on a Mac cannot write that Mac's boot.bin.
export AURORA_DEVICE_TREE_COMPATIBLE="${WORK}/no-device-tree"

# Kernel, Mesa and boot chain only work together, so one transaction. tiny-dfr
# (the Touch Bar) and linux-firmware come from Ubuntu. So does cpio, which
# Aurora's initramfs module needs to unpack the firmware from the ESP.
DEBIAN_FRONTEND=noninteractive apt-get -o Dpkg::Options::="--force-confold" install -y \
	--no-install-recommends \
	linux-image-aurora aura uboot-aurora update-aura \
	libgl1-mesa-dri libegl-mesa0 libglx-mesa0 libgbm1 mesa-libgallium mesa-vulkan-drivers \
	gstreamer1.0-pipewire tiny-dfr linux-firmware cpio

"$(dirname "$0")/install-aurora-bootbin.sh"

echo "Aurora stack installed: ${AURORA_RELEASE}"
