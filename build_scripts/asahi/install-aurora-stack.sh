#!/usr/bin/env bash
# Install the Aurora Silicon kernel, Mesa and boot chain on Fedora 45.
#
# overlay/asahi.sh calls this for ASAHI_STACK=aurora, which tunaos.toml sets
# for bonito:gnome-asahi (ADR 0020, #6090). The Asahi stack stays the default
# for every other image.
#
# Aurora serves only a moving `testing` feed, so this pins one release. Its
# metadata archive is signed, and the primary metadata in it points each RPM at
# the assets of that same release. The three pins move together.
#
# boot.bin has one owner here: update-aura, with the units that it ships
# (aurora-stage2-commit.service and its guard timer). asahi.sh therefore does
# not install asahi-bootbin-sync on this stack. Read from the 20261124-37
# package: in an image build update-aura prints "Stage 2 is left to the image
# builder" and writes no boot.bin, and the commit unit only confirms a trial
# that a package transaction staged. So boot.bin does NOT follow a `bootc upgrade`,
# and update-aura refuses an ostree deployment (ADR 0020, "boot.bin after an
# upgrade"). Settle that before a trial on hardware.
set -xeuo pipefail

AURORA_RELEASE=testing-f45-20261224.2
ARCHIVE_SHA256=086a6357ed0ca7d8e6c3a29d5e33453e0fe231c8af873b507db662b6169ff817
KEY_FINGERPRINT=D6C974933C41AACE00AE3C4591B639B8C6A77AC1

BASE_URL="https://github.com/aurora-silicon/fedora-aurora/releases/download/${AURORA_RELEASE}"
ARCHIVE="repository-metadata-${AURORA_RELEASE}.tar.gz"
REPO_FILE=/etc/yum.repos.d/aurora-trial.repo

die() {
	echo "ERROR: $*" >&2
	exit 1
}

for tool in curl gpg gpgv tar sha256sum; do
	command -v "$tool" >/dev/null || die "the Aurora stack needs ${tool} to verify its packages"
done

WORK="$(mktemp -d)"
# rpm-ostree's kernel-install plugin runs dracut from the kernel's %posttrans,
# and dracut cannot rename its output into the tmpfs /boot (os error 18). dnf
# then fails the transaction (run 51578384441). Mask both initramfs plugins for
# this install; asahi.sh builds the initramfs in /usr/lib/modules afterwards.
PLUGIN_DIR=/etc/kernel/install.d
MASKED=()

# The repository and the masks must not stay in the image, also when a step fails.
cleanup() {
	rm -rf "${WORK:?}"
	rm -f "$REPO_FILE" "${MASKED[@]}"
}
trap cleanup EXIT
export GNUPGHOME="${WORK}/gnupg"
install -d -m 0700 "$GNUPGHOME"

fetch() { curl -fsSL --retry 3 "${BASE_URL}/$1" -o "${WORK}/$1"; }
fetch RPM-GPG-KEY-aurora
fetch "$ARCHIVE"
fetch "${ARCHIVE}.asc"

# ── Verify: key, then archive bytes, then archive signature ─────────────────
KEY="${WORK}/RPM-GPG-KEY-aurora"
# One primary key, and it is the pinned one. dnf imports the whole file, so a
# second key in it would be trusted too.
FOUND="$(gpg --batch --with-colons --show-keys "$KEY" |
	awk -F: '$1 == "pub" { primary = 1 } $1 == "fpr" && primary { print $10; primary = 0 }')"
[ "$FOUND" = "$KEY_FINGERPRINT" ] ||
	die "the Aurora key has fingerprint '${FOUND}', expected ${KEY_FINGERPRINT}"
echo "${ARCHIVE_SHA256}  ${WORK}/${ARCHIVE}" | sha256sum --check --quiet - ||
	die "${ARCHIVE} does not match its pinned sha256"
# gpgv, not `gpg --import`: the import starts gpg-agent, which a build container
# may not be able to run.
gpg --batch --output "${WORK}/key.gpg" --dearmor "$KEY"
gpgv --keyring "${WORK}/key.gpg" "${WORK}/${ARCHIVE}.asc" "${WORK}/${ARCHIVE}" ||
	die "the signature of ${ARCHIVE} is not valid"

mkdir "${WORK}/repo"
tar -xzf "${WORK}/${ARCHIVE}" -C "${WORK}/repo" --no-same-owner
REPO="${WORK}/repo/45/testing/aarch64"
if [ ! -f "${REPO}/repodata/repomd.xml" ]; then
	(cd "${WORK}/repo" && find . -type f) >&2
	die "${ARCHIVE} has no 45/testing/aarch64/repodata/repomd.xml (files above); it cannot be a file:// repository"
fi

# ── Allowlist ───────────────────────────────────────────────────────────────
# The transaction below, solved against the Fedora 45 aarch64 repositories
# without a desktop, takes exactly these packages from Aurora. Names only, no
# globs: a new fork must be added here by hand.
ALLOWED=(
	kernel-aurora kernel-aurora-core kernel-aurora-modules-extra aurora-userpages
	aura uboot-aurora update-aura
	mesa-aurora-filesystem mesa-aurora-dri-drivers mesa-aurora-vulkan-drivers
	# aura and update-aura require these to manage the boot stub.
	aurora-stub-tools aurora-bless aurora-nvram
	# kernel-aurora-core requires avd-fw and aurora-audio, which require the rest.
	avd-fw aurora-audio alsa-ucm-conf-aurora aurora-speaker-upgrade bankstown
	speakerguardd-v2 speakerguardd-v2-selinux
	# The only fork of a Fedora package that the dependencies need:
	# speakerguardd-v2 requires `pipewire-speaker-graph >= 3`, which only
	# Aurora's pipewire-libs provides. The other three must match its version.
	pipewire pipewire-libs pipewire-utils pipewire-module-filter-chain-lv2
	# The dracut modules that load the firmware from the Mac's ESP. No package
	# requires it, but without it asahi.sh would vendor the Asahi modules.
	aurora-vendor-firmware
)

# Aurora's pipewire-plugin-libcamera requires libcamera.so.0.7, the version of
# Fedora 45. ELN and rawhide (Fedora 46) have 0.8, so the plugin cannot move with
# pipewire-libs, and the transaction below would remove it without a word. Remove
# it here and say so.
case "$(. /etc/os-release && echo "${ID}:${VERSION_ID:-}")" in
eln:* | fedora:46)
	if rpm -q pipewire-plugin-libcamera >/dev/null; then
		echo "WARNING: removing pipewire-plugin-libcamera. Aurora's build does not install on this base, so PipeWire has no libcamera camera support." >&2
		dnf -y remove --noautoremove pipewire-plugin-libcamera
	fi
	;;
esac

# A desktop base has more PipeWire subpackages. Each requires pipewire-libs at
# its exact version-release, so an installed one must move with it. Only names
# that are already installed: this adds no package to the image.
INSTALLED="$(rpm -qa --qf '%{NAME}\n' 'pipewire*')"
for pkg in $INSTALLED; do ALLOWED+=("$pkg"); done

INCLUDEPKGS="$(printf '%s,' "${ALLOWED[@]}")"
INCLUDEPKGS="${INCLUDEPKGS%,}"
cat >"$REPO_FILE" <<-EOF
	[aurora-trial]
	name=Aurora Silicon ${AURORA_RELEASE} (trial)
	baseurl=file://${REPO}
	enabled=1
	gpgcheck=1
	repo_gpgcheck=1
	gpgkey=file://${KEY}
	priority=1
	includepkgs=${INCLUDEPKGS}
EOF

# --allowerasing can also remove a desktop package that does not suit the new
# ones. Record what is installed, and fail below if something went away.
installed() { rpm -qa --qf '%{NAME}\n' | sort -u; }
installed >"${WORK}/before"

# ── Swap the kernel ─────────────────────────────────────────────────────────
# The Aurora kernel does not conflict with Fedora's, so --allowerasing alone
# would leave both. Removing kernel-core needs /boot/dtb (see asahi.sh), but
# update-aura refuses a /boot/dtb that is not its own symlink.
STOCK=()
for pkg in kernel kernel-core kernel-modules kernel-modules-core kernel-modules-extra; do
	if rpm -q "$pkg" >/dev/null; then STOCK+=("$pkg"); fi
done
if [ "${#STOCK[@]}" -gt 0 ]; then
	mkdir -p /boot/dtb
	dnf -y remove --noautoremove "${STOCK[@]}"
	rm -rf /boot/dtb
fi

# update-aura takes the device tree as proof that it runs on a Mac, and then
# mounts the ESP. Hide it, so a build on a Mac cannot write that Mac's boot.bin.
export AURORA_DEVICE_TREE_COMPATIBLE="${WORK}/no-device-tree"

install -d "$PLUGIN_DIR"
for plugin in 05-rpmostree.install 50-dracut.install; do
	# An entry that the image already has wins, and stays.
	if [ ! -e "${PLUGIN_DIR}/${plugin}" ] && [ ! -L "${PLUGIN_DIR}/${plugin}" ]; then
		ln -s /dev/null "${PLUGIN_DIR}/${plugin}"
		MASKED+=("${PLUGIN_DIR}/${plugin}")
	fi
done

# tiny-dfr (the Touch Bar) comes from Fedora, as aurora-platform requires it.
# ELN does not build it.
TOUCH_BAR=(tiny-dfr)
if grep -qx 'ID=eln' /etc/os-release; then TOUCH_BAR=(); fi

# Kernel, Mesa and boot chain only work together, so one transaction.
dnf -y install --allowerasing \
	kernel-aurora aura uboot-aurora update-aura aurora-vendor-firmware \
	mesa-aurora-filesystem mesa-aurora-dri-drivers mesa-aurora-vulkan-drivers \
	"${TOUCH_BAR[@]}"

for pkg in "${STOCK[@]}"; do
	if rpm -q "$pkg" >/dev/null; then die "${pkg} is still installed next to the Aurora kernel"; fi
done

installed >"${WORK}/after"
LOST=()
while read -r pkg; do
	case "$pkg" in
	# The swap itself: the stock kernel, and the Mesa that Aurora's replaces.
	kernel | kernel-* | mesa-*) ;;
	*) LOST+=("$pkg") ;;
	esac
done < <(comm -23 "${WORK}/before" "${WORK}/after")
[ "${#LOST[@]}" -eq 0 ] || die "the Aurora transaction removed: ${LOST[*]}"

# update-aura's %posttrans leaves this marker, because the build has no /boot to
# finish into. A fresh install copies /var, and then
# aurora-kernel-install-repair.service would run `kernel-install add` on an
# ostree system, whose boot entries its check does not recognise.
rm -f /var/lib/update-aura/repair-pending

# asahi.sh selects the newest directory in /usr/lib/modules. rpm can restore the
# build date of a directory, and the removed kernel can leave one behind that
# holds its generated initramfs. Mark the Aurora kernel as the newest.
VMLINUZ="$(rpm -ql kernel-aurora-core | grep -E '/vmlinuz$')"
KVER="$(basename "$(dirname "$VMLINUZ")")"
touch "/usr/lib/modules/${KVER}"
"$(dirname "$0")/install-aurora-bootbin.sh"
echo "Aurora stack installed: ${AURORA_RELEASE}, kernel ${KVER}"
