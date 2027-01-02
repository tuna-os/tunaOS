#!/usr/bin/env bash
# Install the Aurora Silicon kernel, Mesa and boot chain on Arch Linux ARM.
#
# Trial only (ADR 0020, #6090): overlay/asahi.sh calls this for
# ASAHI_STACK=aurora, and no published image does. The packages are the ones
# that github.com/aurora-silicon/alarm-aurora publishes.
#
# Aurora serves a moving `testing` feed, so this pins one release: the URL, and
# the sha256 of the signed pacman database that names every package in it.
#
# boot.bin has one owner: update-aura, with the units that it ships.
set -xeuo pipefail

AURORA_RELEASE=testing-20261231.5
DB_SHA256=a3f39d0e1c03ec405af6e47f281baf4807e4fe753116e48b1e53a5749526e602
KEY_FINGERPRINT=A33623FB30665BEFAA0FFB6DE35EC749219B20F7
ALARM_AURORA_COMMIT=99e94b04343d0f9ca6fc815e6ad3f2047fb36431
# Only for tiny-dfr (the Touch Bar): Aurora does not build it, ALARM has none.
ASAHI_KEYRING_COMMIT=5103f1eb621b54d7e6fe87070042c2d297878456
ASAHI_KEYRING_SHA256=bd5a05085bc9ec99bc17156e60f5c7f1cd29f2b550bb80f652e0ba4a4820d5b2
ASAHI_FINGERPRINT=12CE6799A94A3F1B5DDFFE88F576553597FB8FEB

# The dracut modules that load the firmware from the Mac's ESP. alarm-aurora
# builds its initramfs with mkinitcpio and ships hooks for it only; every
# TunaOS image uses dracut. These are the modules that Aurora's own Fedora and
# Debian packages ship, at pinned commits.
FEDORA_AURORA_COMMIT=84cded3189aa2a586bbdf71367753442c30c35bd
DEBIAN_AURORA_COMMIT=562e89ba90ebc12a91170ef137f6e2805895ff99

BASE_URL="https://github.com/aurora-silicon/alarm-aurora/releases/download/${AURORA_RELEASE}"
RAW=https://raw.githubusercontent.com

die() {
	echo "ERROR: $*" >&2
	exit 1
}

fetch() { # url, sha256, destination
	curl -fsSL --retry 3 "$1" -o "$3"
	echo "$2  $3" | sha256sum --check --quiet - || die "$1 does not match its pinned sha256"
}

WORK="$(mktemp -d)"
cp /etc/pacman.conf "${WORK}/pacman.conf"
# The repositories must not stay in the image, also when a step fails.
cleanup() {
	cp "${WORK}/pacman.conf" /etc/pacman.conf
	rm -f "$(pacman-conf DBPath)"/sync/{aurora,asahi-alarm}.db*
	rm -rf "${WORK:?}"
}
trap cleanup EXIT

# ── Keys ────────────────────────────────────────────────────────────────────
pacman-key --init
pacman-key --populate || true

curl -fsSL --retry 3 "${RAW}/aurora-silicon/alarm-aurora/${ALARM_AURORA_COMMIT}/keys/aurora-alarm.asc" \
	-o "${WORK}/aurora.asc"
# One primary key, and it is the pinned one.
FOUND="$(gpg --batch --with-colons --show-keys "${WORK}/aurora.asc" |
	awk -F: '$1 == "pub" { primary = 1 } $1 == "fpr" && primary { print $10; primary = 0 }')"
[ "$FOUND" = "$KEY_FINGERPRINT" ] ||
	die "the Aurora key has fingerprint '${FOUND}', expected ${KEY_FINGERPRINT}"
fetch "${RAW}/asahi-alarm/asahi-alarm-keyring/${ASAHI_KEYRING_COMMIT}/asahi-alarm.gpg" \
	"$ASAHI_KEYRING_SHA256" "${WORK}/asahi-alarm.gpg"
pacman-key --add "${WORK}/aurora.asc"
pacman-key --add "${WORK}/asahi-alarm.gpg"
pacman-key --lsign-key "$KEY_FINGERPRINT"
pacman-key --lsign-key "$ASAHI_FINGERPRINT"

# ── Repositories ────────────────────────────────────────────────────────────
# Aurora before [core], as on an Aurora install: pacman takes a package from the
# first repository that has it.
# shellcheck disable=SC2016 # $arch is pacman's variable.
{
	# Usage leaves out Upgrade: `pacman -u` then takes nothing from these two
	# unless it is named below. Aurora's feed has gnome-shell-aurora, mutter-aurora
	# and more, which `replaces=` would put in place of the desktop's packages.
	printf '[aurora]\nSigLevel = Required DatabaseRequired\nUsage = Sync Search Install\nServer = %s\n\n' "$BASE_URL"
	printf '[asahi-alarm]\nSigLevel = Required DatabaseOptional\nUsage = Sync Search Install\n'
	printf 'Server = https://github.com/asahi-alarm/asahi-alarm/releases/download/$arch\n\n'
} >"${WORK}/repos"
awk -v repos="${WORK}/repos" \
	'$0 == "[core]" { while ((getline line < repos) > 0) print line } { print }' \
	"${WORK}/pacman.conf" >/etc/pacman.conf

pacman -Sy --noconfirm
DB="$(pacman-conf DBPath)/sync/aurora.db"
echo "${DB_SHA256}  ${DB}" | sha256sum --check --quiet - ||
	die "aurora.db of ${AURORA_RELEASE} does not match its pinned sha256"

# ── Swap the kernel, Mesa and boot chain ────────────────────────────────────
# --noconfirm answers "no" to the removal of a conflicting package, so remove
# the ones that the Aurora packages conflict with first.
for pkg in linux-aarch64 linux-aarch64-headers linux-asahi mesa libva-mesa-driver \
	vulkan-mesa-implicit-layers vulkan-mesa-device-select vulkan-asahi \
	vulkan-radeon vulkan-intel vulkan-nouveau m1n1 uboot-asahi asahi-scripts \
	asahi-fwextract asahi-audio speakersafetyd; do
	if pacman -Qq "$pkg" >/dev/null 2>&1; then
		pacman -Rdd --noconfirm "$pkg"
	fi
done

# The desktop's PipeWire packages must come from Aurora too: speakerguardd needs
# its `pipewire-speaker-graph`, and the parts require each other exactly.
PIPEWIRE=()
while read -r pkg; do
	if pacman -Qq "$pkg" >/dev/null 2>&1; then PIPEWIRE+=("aurora/${pkg}"); fi
done < <(pacman -Slq aurora | grep -E 'pipewire|^alsa-card-profiles$|^pulse-native-provider$')

# The package hooks run update-aura, which mounts the ESP of the machine that it
# runs on. Turn it off for this transaction, so a build on a Mac cannot write
# that Mac's boot.bin.
export AURA_UPDATE_DISABLED=1

pacman -Syu --noconfirm --needed \
	aurora/linux-aurora aurora/aura aurora/uboot-aurora aurora/update-aura \
	aurora/aurora-firmware aurora/mesa-aurora aurora/vulkan-aurora \
	"${PIPEWIRE[@]}" asahi-alarm/tiny-dfr
pacman -Scc --noconfirm || true

# ── dracut modules ──────────────────────────────────────────────────────────
MODULES=/usr/lib/dracut/modules.d
FEDORA_FW="${RAW}/aurora-silicon/fedora-aurora/${FEDORA_AURORA_COMMIT}/packages/aurora-vendor-firmware"
DEBIAN_FW="${RAW}/aurora-silicon/debian-aurora/${DEBIAN_AURORA_COMMIT}/packages/aurora-firmware"
install -d "${MODULES}/91kernel-modules-aurora" "${MODULES}/99aurora-firmware" \
	"${MODULES}/98aurora-peripherals" /usr/lib/dracut/dracut.conf.d /usr/lib/firmware/vendor
fetch "${FEDORA_FW}/91kernel-modules-aurora-module-setup.sh" \
	dbee969ba2df892c22a2d0d0c3e96e03dbbafe613b3603c6b87699d078a5a707 \
	"${MODULES}/91kernel-modules-aurora/module-setup.sh"
fetch "${FEDORA_FW}/99aurora-firmware-module-setup.sh" \
	f0355594804e95ca984ba2cfa438b1c21b20899ef65c9f9bdec6fc7f6292bb70 \
	"${MODULES}/99aurora-firmware/module-setup.sh"
fetch "${FEDORA_FW}/load-aurora-firmware.sh" \
	a3f664d1860371ab57bdbc74b11a496194d80b9c5c4f6758869113011b4bddbd \
	"${MODULES}/99aurora-firmware/load-aurora-firmware.sh"
fetch "${FEDORA_FW}/install-aurora-firmware.sh" \
	f3090fc7738323349e30b08dcd3adb9950e30d356f3d81eb783a39cfdfdcdbec \
	"${MODULES}/99aurora-firmware/install-aurora-firmware.sh"
fetch "${FEDORA_FW}/10-aurora-vendor-firmware.conf" \
	a9551a8d7cb60746e32688861097e74e5dc3bf4e691b01839762e08315e86273 \
	/usr/lib/dracut/dracut.conf.d/10-aurora-vendor-firmware.conf
fetch "${DEBIAN_FW}/module-setup.sh" \
	41d90bf7a8be2cc271ba18ee1b83afe67f7f12a8dcfd96e622c7fa872cddabf4 \
	"${MODULES}/98aurora-peripherals/module-setup.sh"
fetch "${DEBIAN_FW}/admit-peripherals.sh" \
	0e7f3bd0f8fa59c33c6636d882971ec1df4c804d6d6cdc40bfab32a3124f247b \
	"${MODULES}/98aurora-peripherals/admit-peripherals.sh"
chmod 0755 "${MODULES}"/{91kernel-modules-aurora,99aurora-firmware,98aurora-peripherals}/*.sh
[ -f /usr/share/aurora-vendor-firmware/functions.sh ] ||
	die "update-aura did not ship aurora-vendor-firmware/functions.sh"

# asahi.sh selects the newest directory in /usr/lib/modules.
VMLINUZ="$(pacman -Qlq linux-aurora | grep -E '/vmlinuz$')"
KVER="$(basename "$(dirname "$VMLINUZ")")"
touch "/usr/lib/modules/${KVER}"
# boot.bin on bootc (ADR 0020).
"$(dirname "$0")/install-aurora-bootbin.sh"
echo "Aurora stack installed: ${AURORA_RELEASE}, kernel ${KVER}"

# The login screen waits for the Apple GPU, as on Aurora's own images.
"$(dirname "$0")/install-aurora-platform.sh"
