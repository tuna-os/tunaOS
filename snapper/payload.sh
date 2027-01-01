#!/bin/bash
# payload.sh TARGET OUT
#
# Collects what the core26-desktop base needs from the tools stage to be a
# bootc image: the bootc toolchain tree, the systemd-boot EFI binaries that
# `bootctl install --root` reads from the image, and every shared library
# those binaries load that TARGET (the base) does not already carry.
# Also prints what the base has and lacks, for the spike record.
set -euo pipefail
T="$1"
OUT="$2"
mkdir -p "$OUT"

echo "=== base facts"
cat "$T/etc/os-release" 2>/dev/null || cat "$T/usr/lib/os-release"
for p in /usr/lib/systemd/systemd /usr/bin/dpkg /usr/bin/apt /usr/sbin/mkfs.ext4 /usr/sbin/mkfs.vfat \
	/usr/sbin/sfdisk /usr/bin/bootctl /usr/sbin/useradd /usr/sbin/gdm3 /usr/sbin/sshd /usr/sbin/apparmor_parser \
	/usr/lib/snapd/snapd /usr/bin/snap /usr/bin/skopeo /usr/lib/systemd/boot/efi; do
	if [ -e "$T$p" ] || [ -L "$T$p" ]; then echo "has  $p"; else echo "lacks $p"; fi
done
for d in /lib /bin /sbin /usr/lib/modules /lib/modules /usr/lib/firmware /home /root /snap /var/lib/snapd \
	/etc/writable /writable /etc/hostname /etc/machine-id /etc/passwd /etc/os-release /etc/fstab; do
	printf '%-22s ' "$d"
	(ls -ld "$T$d" 2>/dev/null || echo absent)
done
"$T/usr/lib/systemd/systemd" --version 2>/dev/null | head -1 || true

echo "=== payload"
cp -a /toolchain/. "$OUT/"
# Packages the base lacks, carried with their dependency closure; a file the
# base already has is never replaced.
# - bootc pulls an update through containers-image-proxy (skopeo), and
#   `bootc switch` initialises its image store with podman (run 46978147865:
#   "Creating imgstorage: Initializing images: No such file or directory");
#   podman then wants conmon, an OCI runtime and netavark (runs 46982517986,
#   46987253719).
# - python3: the installer medium's live setup (medium-live-setup) is a
#   python3 script, and the base has no python3.
# - systemd-boot (bootctl): the installer medium runs `bootc install
#   to-disk --bootloader systemd` inside this image (build-to-disk.sh), and
#   bootc then runs bootctl, which the base lacks.
# - util-linux (fsfreeze): bootc install finishes each filesystem with
#   `fsfreeze -f` and `-u`; the base has mount and fstrim but not fsfreeze
#   (run 47407821910: "Installing to disk: No such file or directory").
# - libtss2 (esys, rc, mu, tcti-device): systemd dlopen()s them for a
#   TPM2-sealed LUKS volume, and the base has none. The live medium's
#   systemd-repart failed with "Shared library 'libtss2-esys.so.0' is not
#   available" (#5593, runs 47576303362, 48206376855, 48214067693);
#   the installed system needs them to unlock and re-enroll its root.
TSS2="libtss2-esys-3.0.2-0t64 libtss2-rc0t64 libtss2-mu-4.0.1-0t64 libtss2-tcti-device0t64"
CARRY="skopeo podman conmon crun netavark aardvark-dns containers-common python3 systemd-boot util-linux ${TSS2}"
closure="$(apt-cache depends --recurse --no-recommends --no-suggests --no-conflicts \
	--no-breaks --no-replaces --no-enhances $CARRY 2>/dev/null | grep -E '^[a-z0-9]' | sort -u)"
EXTRA_BINS=""
for pkg in $closure; do
	dpkg -s "$pkg" >/dev/null 2>&1 || continue
	added=0
	while IFS= read -r f; do
		case "$f" in /usr/share/doc/* | /usr/share/man/* | /usr/share/lintian/* | /usr/share/info/*) continue ;; esac
		[ -f "$f" ] || [ -L "$f" ] || continue
		[ -d "$f" ] && continue
		dst="$f"
		case "$dst" in /lib/* | /bin/* | /sbin/* | /lib64/*) dst="/usr$dst" ;; esac
		[ -e "$T$dst" ] || [ -L "$T$dst" ] || [ -e "$T$f" ] && continue
		mkdir -p "$OUT$(dirname "$dst")"
		cp -a "$f" "$OUT$dst"
		added=$((added + 1))
		if head -c4 "$f" 2>/dev/null | grep -q ELF; then EXTRA_BINS="$EXTRA_BINS $f"; fi
	done < <(dpkg -L "$pkg")
	[ "$added" = 0 ] || echo "payload package: $pkg ($added files)"
done

# Libraries: for each ELF in the toolchain, add each needed library the
# base lacks (same path), so the result loads against the base.

while IFS= read -r f; do
	ldd "$f" 2>/dev/null | awk '/=> \//{print $3} /^\t\/lib/{print $1}' | while IFS= read -r lib; do
		real="$(readlink -f "$lib")"
		for path in "$lib" "$real"; do
			# Merged /usr: never create a real /lib in the payload, COPY
			# would replace the base's /lib symlink with it.
			case "$path" in /lib/* | /lib64/*) path="/usr$path" ;; esac
			if [ ! -e "$T$path" ] && [ ! -e "$OUT$path" ]; then
				mkdir -p "$OUT$(dirname "$path")"
				cp -a "$path" "$OUT$path"
				echo "lib: $path (for $(basename "$f"))"
			fi
		done
	done
done < <(
	find /toolchain -type f -perm -u+x -exec sh -c 'head -c4 "$1" | grep -q ELF' _ {} \; -print
	for b in $EXTRA_BINS; do echo "$b"; done
)
find "$OUT" -maxdepth 4 | sort | head -80
# The image must hold each TPM2 library systemd dlopen()s (#5593).
case "$(uname -m)" in
x86_64) TRIPLET=x86_64-linux-gnu ;;
aarch64) TRIPLET=aarch64-linux-gnu ;;
*)
	echo "payload: unsupported architecture $(uname -m)" >&2
	exit 1
	;;
esac
for lib in libtss2-esys.so.0 libtss2-rc.so.0 libtss2-mu.so.0 libtss2-tcti-device.so.0; do
	p="/usr/lib/${TRIPLET}/$lib"
	[ -e "$OUT$p" ] || [ -e "$T$p" ] || {
		echo "payload: $p is in neither the payload nor the base: a TPM2-sealed LUKS root could not be made or opened" >&2
		exit 1
	}
	echo "tpm2: $p"
done
echo "payload done"
