#!/bin/bash

set -xeuo pipefail

printf "::group:: === 26 Packages Post ===\n"

MAJOR_VERSION_NUMBER="$(sh -c '. /usr/lib/os-release ; echo ${VERSION_ID%.*}')"
SCRIPTS_PATH="$(realpath "$(dirname "$0")/scripts")"
export SCRIPTS_PATH
export MAJOR_VERSION_NUMBER

# Download directory - use /var/tmp to avoid tmpfs limitations
DOWNLOADS_DIR="/var/tmp/tunaos-downloads"
mkdir -p "$DOWNLOADS_DIR"

# Download JetBrainsMono tarball separately — large binary downloads can get
# corrupted under curl -Z parallel transfer (partial file on transient error).
curl --retry 3 --fail -L \
	"https://github.com/ryanoasis/nerd-fonts/releases/download/v3.4.0/JetBrainsMono.tar.xz" \
	-o "$DOWNLOADS_DIR/JetBrainsMono.tar.xz"

# The Flathub descriptor is fetched and checked by lib/fetch-flathub-repo.sh below.
curl --retry 3 --fail \
	-o "$DOWNLOADS_DIR/bluefin.pdf" "https://github.com/ublue-os/bluefin-docs/releases/download/0.1/bluefin.pdf"

# Install downloaded assets
install -Dm0644 -t /usr/share/doc/bluefin/ "$DOWNLOADS_DIR/bluefin.pdf"

# Install JetBrains Mono Nerd Font
mkdir -p /usr/share/fonts/JetBrainsMonoNerdFont
tar -xJf "$DOWNLOADS_DIR/JetBrainsMono.tar.xz" -C /usr/share/fonts/JetBrainsMonoNerdFont
if command -v fc-cache >/dev/null 2>&1; then
	fc-cache -f /usr/share/fonts/JetBrainsMonoNerdFont
fi
rm "$DOWNLOADS_DIR/JetBrainsMono.tar.xz"

# Add Flathub by default
mkdir -p /etc/flatpak/remotes.d
"$(dirname "$0")/lib/fetch-flathub-repo.sh" /etc/flatpak/remotes.d/flathub.flatpakrepo

# remora — local layering CLI. Lives in its own script so bases that cannot
# run this one (Containerfile.opensuse skips the numbered scripts entirely —
# see install-remora.sh) can still install it from a single source of truth.
"$(dirname "$0")/install-remora.sh"

# Nothing below needs the downloads. Leaving bluefin.pdf
# in /var/tmp trips `bootc container lint` var-tmpfiles (tunaOS#4379).
rm -rf "$DOWNLOADS_DIR"

# rpak — preferred Flatpak CLI wrapper (tunaOS#4115). Installed alongside
# /usr/bin/flatpak from its own script (see install-rpak.sh) so every base
# gets it without overwriting the underlying Flatpak engine.
"$(dirname "$0")/install-rpak.sh"

# Select the variant's Plymouth theme before the initramfs is rebuilt below,
# so dracut picks it up. The variant-to-theme table lives in
# plymouth-set-theme.sh, shared with every other base. No argument: the
# selector reads the canonical IMAGE_NAME_VARIANT itself. IMAGE_NAME is the
# publish name, "bonito" for bonito-rawhide, and passing it gave Rawhide
# Bonito's fishing-pole (tunaOS#4104).
"$(dirname "$0")/plymouth-set-theme.sh"

# Sleep targets are deliberately NOT masked here: this script runs for the
# installed image, and masking suspend/hibernate there makes
# CanSuspend=no and sends logind into a ~100/s retry loop with the lid
# closed (tunaOS#4305). The installer session masks them itself in
# live-iso/common/src/desktop-*.sh.

# Add the resume module so hibernation works. Live boot needs nothing
# here: tacklebox injects its embedded tbox-live/tbox-root dracut
# modules at ISO build time (tuna-os/tacklebox#90).
echo "add_dracutmodules+=\" resume \"" >/etc/dracut.conf.d/resume.conf 2>/dev/null || true
# Omit optional modules that aren't available in container builds
echo "omit_dracutmodules+=\" pcsc bluetooth pcmcia syslog \"" >/etc/dracut.conf.d/omit-optional.conf 2>/dev/null || true
# The initramfs must open a TPM-enrolled LUKS root (tunaOS#5179, #5141).
# systemd-cryptsetup's dracut module pulls in tpm2-tss only when that module's
# check() passes, and the check needs the tpm2 binary. Hummingbird has the
# token plugin and no tpm2-tools, so its initramfs held only the fido2 and
# pkcs11 plugins and the installed system asked for the passphrase
# (hummingbird:tuna run 46235546660). Naming tpm2-tss there is fatal instead
# ("Module 'tpm2-tss' cannot be installed", job 141641429962), so a base
# without the binary gets dracut/73tunaos-tpm2, which installs the plugin and
# the tss2 libraries without it.
TPM2_TOKEN=false
if compgen -G '/usr/lib*/cryptsetup/libcryptsetup-token-systemd-tpm2.so' >/dev/null; then
	TPM2_TOKEN=true
	if [[ -x /usr/bin/tpm2 ]]; then
		echo "add_dracutmodules+=\" tpm2-tss \"" >/etc/dracut.conf.d/tpm2.conf
	else
		install -Dm0755 "$(dirname "$0")/dracut/73tunaos-tpm2/module-setup.sh" \
			/usr/lib/dracut/modules.d/73tunaos-tpm2/module-setup.sh
		echo "add_dracutmodules+=\" tunaos-tpm2 \"" >/etc/dracut.conf.d/tpm2.conf
	fi
fi
# Force virtio-gpu in: plymouth's dracut module only pulls simpledrm, so on QEMU virtio-vga the LUKS prompt never paints
echo "add_drivers+=\" virtio_gpu \"" >/etc/dracut.conf.d/virtio-gpu.conf 2>/dev/null || true

# /root is a symlink to var/roothome in bootc images, and the AlmaLinux
# bootc base ships it dangling: /var/roothome does not exist yet (it is
# created later by 99-cleanup.sh). dracut unconditionally replicates /root
# into the initramfs skeleton and dracut-install fails on the dangling
# link with `ERROR: installing '/root'`. The error is non-fatal (dracut
# continues and writes a good initramfs) but reads as a build failure in
# CI logs, so pre-create the target; same mkdir 99-cleanup.sh performs.
mkdir -p /var/roothome
chmod 0700 /var/roothome

# Update kernel module dependencies
depmod -a "$(find /lib/modules/ -maxdepth 1 -mindepth 1 -type d -printf '%f\n' | sort | tail -1)"

KERNEL_SUFFIX=""
QUALIFIED_KERNEL="$(rpm -qa | grep -P 'kernel-(|'"$KERNEL_SUFFIX"'-)(\d+\.\d+\.\d+)' | sed -E 's/kernel-(|'"$KERNEL_SUFFIX"'-)//' | tail -n 1)"
export DRACUT_NO_XATTR=1
# dracut copies os-release into the initramfs, and 90-image-info.sh has not
# run yet: give it the variant's DEFAULT_HOSTNAME first (tunaOS#4865).
"$(dirname "$0")/initrd-hostname.sh"
/usr/bin/dracut --tmpdir /tmp --no-hostonly --kver "$QUALIFIED_KERNEL" --reproducible --zstd -v --add ostree -f "/lib/modules/$QUALIFIED_KERNEL/initramfs.img"
"$(dirname "$0")/checks/verify-initrd-hostname.sh" "/lib/modules/$QUALIFIED_KERNEL/initramfs.img"
# The build stops unless the initramfs carries the TPM2 token plugin the image
# has (tunaOS#5179).
if [[ $TPM2_TOKEN == true ]]; then
	"$(dirname "$0")/checks/verify-initramfs-tpm2.sh" "/lib/modules/$QUALIFIED_KERNEL/initramfs.img"
fi

# The splash plymouthd draws is the one dracut just copied in; prove it is
# this variant's, not a sibling's or the generic fish (tunaOS#4104). Any
# failure stops the build, including an image with no plymouth or no script
# plugin. The only images allowed to ship without a splash are listed, with
# the reason, in the checker's no_splash_reason (hummingbird).
"$(dirname "$0")/checks/verify-plymouth-initramfs.sh" \
	"${IMAGE_NAME_VARIANT:-${IMAGE_NAME:-}}" "/lib/modules/$QUALIFIED_KERNEL/initramfs.img"

printf "::endgroup::\n"
