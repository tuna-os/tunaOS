#!/usr/bin/env bash
# verify-asahi-image.sh — validate that a bootc image contains everything an
# Apple Silicon (Asahi) machine needs to boot and run.
#
# Golden manifest derived from the known-working image
# quay.io/fedora-asahi-remix-atomic-desktops/silverblue:43.20260718.0
# (kernel 7.0.13-400.asahi.fc43.aarch64+16k), 2026-07-23.
# Path checks are multi-family (Fedora/EL, Debian/Ubuntu, Arch layouts).
#
# Usage: verify-asahi-image.sh <image-ref> [--no-pull] [--profile asahi|aurora]
#
# The aurora profile is for the Aurora Silicon images (ADR 0020). Its names come
# from the packages of Aurora's releases: testing-f45-20261224.2 (Fedora),
# testing-20261225.2 (Arch Linux ARM), testing-20261225.410 (Debian) and
# testing-20261224.162 (Ubuntu). A pass proves the packaging, not a boot on a
# Mac.
# Works rootless or as root; only needs podman. Exit 0 = all required checks pass.

set -u

IMAGE="${1:?usage: verify-asahi-image.sh <image-ref> [--no-pull] [--profile asahi|aurora]}"
shift
NO_PULL=false
PROFILE=asahi
while (($#)); do
	case "$1" in
	--no-pull) NO_PULL=true ;;
	--profile=*) PROFILE="${1#--profile=}" ;;
	--profile)
		PROFILE="${2:-}"
		(($# < 2)) || shift
		;;
	"") ;;
	*)
		echo "ERROR: unknown option '$1'" >&2
		exit 2
		;;
	esac
	shift
done
case "$PROFILE" in
asahi | aurora) ;;
*)
	echo "ERROR: unknown profile '$PROFILE' (asahi, aurora)" >&2
	exit 2
	;;
esac

if [[ "$NO_PULL" != true ]]; then
	podman pull --platform linux/arm64 "$IMAGE" >/dev/null || exit 2
fi

CTR=$(podman create --platform linux/arm64 "$IMAGE" true) || exit 2
trap 'podman rm -f "$CTR" >/dev/null 2>&1' EXIT

# Rootless podman can mount only inside its user namespace. Root needs none,
# and `podman unshare` refuses to run as root.
UNSHARE=(podman unshare)
[[ "$(id -u)" != 0 ]] || UNSHARE=()

"${UNSHARE[@]}" bash -s "$CTR" "$PROFILE" "$IMAGE" <<'INNER'
CTR="$1"
# Also the name that the kernel version and the initramfs must carry.
profile="$2"
image="$3"
mnt=$(podman mount "$CTR") || exit 2
trap 'podman umount "$CTR" >/dev/null 2>&1' EXIT

pass=0 fail=0 warn=0
# Only target-unavailable EL10 components may be soft. Restore hard checks
# when the packages tracked here land.
el10_gap="https://github.com/tuna-os/tunaos/issues/4259"
ok()   { echo "  ok   $*"; ((pass++)); }
bad()  { echo "  FAIL $*"; ((fail++)); }
note() { echo "  warn $*"; ((warn++)); }
check_file() {
    local soft="${2:-false}"
    if [[ -e "$mnt$1" ]]; then
        ok "$1"
    elif [[ "$soft" == "true" ]]; then
        note "$1 missing (not built for EL10 or ELN; $el10_gap)"
    else
        bad "$1 missing"
    fi
}

echo "== distro family =="
is_el10=false
if [[ -f "$mnt/etc/os-release" ]]; then
    if grep -qE 'PLATFORM_ID="platform:el10"|VERSION_ID="10"' "$mnt/etc/os-release" 2>/dev/null; then
        is_el10=true
        ok "EL10 packaging family detected (os-release)"
    else
        ok "standard packaging family detected (os-release)"
    fi
elif [[ "$kver" == *el10* ]]; then
    is_el10=true
    ok "EL10 packaging family detected (kernel ver: $kver)"
else
    ok "standard packaging family detected"
fi

echo "== kernel =="
mapfile -t kvers < <(ls "$mnt/usr/lib/modules/" 2>/dev/null)
if [[ ${#kvers[@]} -eq 1 ]]; then ok "exactly one kernel: ${kvers[0]}"
else bad "expected exactly 1 kernel in /usr/lib/modules, found ${#kvers[@]}: ${kvers[*]:-none}"; fi
# Grade the asahi kernel where one exists, not simply the first entry `ls`
# returns. Shipping two kernels stays a hard failure above — it is a real
# ambiguous-boot defect — but it must not also decide WHICH kernel the rest of
# the checks grade. albacore shipped a correct asahi kernel alongside an
# unremoved stock one; `6.12.0-…el10_2` sorts before `6.16.4-…asahi…+16k`, so
# every subsequent check graded the stock kernel and 24 cascading failures
# buried the single real defect (#776).
kver="${kvers[0]:-}"
for k in "${kvers[@]}"; do
    if [[ "$k" == *"$profile"* ]]; then kver="$k"; break; fi
done
M="$mnt/usr/lib/modules/$kver"
# 16K pages are a hard requirement of Apple Silicon's DART IOMMU, not a
# distro naming convention — Fedora encodes it in the version (+16k),
# Ubuntu's asahi-arm kernels don't but do carry CONFIG_ARM64_16K_PAGES=y
# (verified against the linux-buildinfo config, 2026-07-24). Trust the
# version suffix where present; fall back to the shipped kernel config.
if [[ "$kver" == *+16k ]]; then
    ok "16K page-size kernel flavor (+16k)"
elif [[ -f "$M/config" ]] && grep -qx "CONFIG_ARM64_16K_PAGES=y" "$M/config"; then
    ok "16K page-size kernel (CONFIG_ARM64_16K_PAGES=y)"
else
    bad "kernel is not confirmed 16K-page: $kver"
fi
# Aurora's Arch kernel is linux-aurora, but its version says "ARCH".
arch_aurora=("$mnt"/usr/lib/sysimage/lib/pacman/local/linux-aurora-[0-9]* "$mnt"/var/lib/pacman/local/linux-aurora-[0-9]*)
if [[ "$kver" == *"$profile"* ]]; then ok "$profile kernel build"
elif [[ "$profile" == aurora && ( -d "${arch_aurora[0]}" || -d "${arch_aurora[1]}" ) ]]; then ok "$profile kernel build (linux-aurora package)"
else bad "kernel version lacks '$profile': $kver"; fi
[[ -f "$M/vmlinuz" ]]      && ok "vmlinuz present" || bad "vmlinuz missing"
[[ -f "$M/initramfs.img" ]] && ok "initramfs.img present" || bad "initramfs.img missing (bootc images must ship a prebuilt initramfs)"

echo "== kernel modules (Apple Silicon hardware) =="
deps="$M/modules.dep"
for mod in "$profile.ko" appledrm.ko nvme-apple.ko hci_bcm4377.ko brcmfmac.ko \
           apple-dart.ko macsmc.ko apple-isp.ko spi-hid-apple.ko \
           apple-admac.ko apple-soc-cpufreq.ko dockchannel-hid.ko; do
    if grep -qE "/${mod}(\.xz|\.zst|\.gz)?:" "$deps" 2>/dev/null; then ok "$mod"
    elif [[ "$profile" == aurora && "$mod" =~ ^(apple-dart|macsmc)\.ko$ ]] &&
        grep -qE "/${mod}$" "$M/modules.builtin" 2>/dev/null; then ok "$mod (built in)"
    elif [[ "$is_el10" == "true" && "$mod" == "apple-isp.ko" ]]; then note "$mod not in modules.dep (known EL10 packaging gap; $el10_gap)"
    else bad "$mod not in modules.dep"; fi
done

echo "== devicetrees =="
dtb_dir="$M/dtb/apple"
dtb_count=$(ls "$dtb_dir" 2>/dev/null | wc -l)
[[ "$dtb_count" -ge 50 ]] && ok "apple DTBs present ($dtb_count)" || bad "apple DTB dir missing/sparse ($dtb_count)"
[[ -f "$dtb_dir/t8103-j313.dtb" ]] && ok "t8103-j313.dtb (M1 MacBook Air)" || bad "t8103-j313.dtb missing"

echo "== boot chain payloads =="
check_any() { # label, soft, candidate paths...
    local label="$1"
    local soft="$2"
    shift 2
    for f in "$@"; do
        if [[ -e "$mnt$f" ]]; then ok "$label ($f)"; return; fi
    done
    if [[ "$soft" == "true" ]]; then
        note "$label missing (known EL10 packaging gap; $el10_gap, tried: $*)"
    else
        bad "$label missing (tried: $*)"
    fi
}
if [[ "$profile" == aurora ]]; then
check_file /usr/lib/aurora-boot/aura.bin
check_file /usr/lib/aurora-boot/u-boot-nodtb.bin
# update-aura obsoletes and provides update-m1n1.
check_file /usr/bin/update-aura
# Each family runs it from its own place: a kernel-install plugin, a pacman
# hook, a kernel postinst hook (Ubuntu), or (Debian) the dpkg triggers of the
# package itself.
family=fedora
if grep -qsE '^ID=(arch|archarm)$' "$mnt/etc/os-release" "$mnt/usr/lib/os-release"; then family=arch
elif grep -qsE '^(ID|ID_LIKE)=.*ubuntu' "$mnt/etc/os-release"; then family=ubuntu
elif grep -qsE '^ID=debian$' "$mnt/etc/os-release" "$mnt/usr/lib/os-release"; then family=debian
fi
case "$family" in
arch) check_file /usr/share/libalpm/hooks/95-update-aura-install.hook ;;
ubuntu) check_file /etc/kernel/postinst.d/zz-aurora-update-aura ;;
debian) check_any "update-aura dpkg triggers" false /var/lib/dpkg/info/update-aura.triggers /usr/lib/sysimage/dpkg/info/update-aura.triggers /usr/share/factory/var/lib/dpkg/info/update-aura.triggers ;;
*) check_file /usr/lib/kernel/install.d/15-update-aura.install ;;
esac
# Without these, update-aura refuses every run on ostree (ADR 0020).
check_file /usr/libexec/tunaos/aurora-bootbin/aurora_bootbin.py
check_file /usr/libexec/tunaos/aurora-bootbin/refresh
check_file /usr/lib/systemd/system/aurora-stage2-commit.service.d/50-tunaos-bootbin.conf
if grep -qs aurora-bootbin "$mnt/etc/sysconfig/update-aura" "$mnt/etc/default/update-aura"; then
    ok "update-aura reads ostree deployments"
else bad "update-aura is not pointed at /usr/libexec/tunaos/aurora-bootbin"; fi

echo "== boot.bin owner =="
owner=aurora-stage2-commit.service
owners=()
for unit in "$owner" asahi-bootbin-sync.service; do
    if [[ -e "$mnt/usr/lib/systemd/system/$unit" || -e "$mnt/etc/systemd/system/$unit" ]]; then owners+=("$unit"); fi
done
if [[ "${owners[*]}" == "$owner" ]]; then ok "one boot.bin owner: $owner"
else bad "boot.bin needs exactly one owner, $owner; found: ${owners[*]:-none}"; fi
# The link target is absolute, so test the link and not what it points at.
enabled=false
for dir in etc usr/lib; do
    link="$mnt/$dir/systemd/system/multi-user.target.wants/$owner"
    if [[ -e "$link" || -L "$link" ]]; then enabled=true; fi
done
[[ "$enabled" == true ]] && ok "$owner enabled" || bad "$owner is not enabled"

echo "== mesa =="
check_any "aurora GL driver" false /usr/lib64/dri/aurora_dri.so /usr/lib/aarch64-linux-gnu/dri/aurora_dri.so /usr/lib/dri/aurora_dri.so
check_any "aurora Vulkan driver" false /usr/lib64/libvulkan_aurora.so /usr/lib/aarch64-linux-gnu/libvulkan_aurora.so /usr/lib/libvulkan_aurora.so
# Debian names the manifest without the architecture.
check_any "aurora Vulkan manifest" false /usr/share/vulkan/icd.d/aurora_icd.aarch64.json /usr/share/vulkan/icd.d/aurora_icd.json

echo "== package source =="
if grep -rqsE 'aurorasilicon|aurora-silicon|aurora-trial|Aurora Silicon|aurora-snapshot|[[:space:]]aurora main' "$mnt/etc/yum.repos.d" "$mnt/etc/apt" "$mnt/etc/pacman.conf" "$mnt/etc/pacman.d/mirrorlist"*; then bad "an Aurora repository is left in the image"
else ok "no Aurora repository left in the image"; fi

echo "== firmware handling =="
# Fedora's aurora-firmware-refresh provides asahi-fwupdate and asahi-fwextract.
# The kernel, Mesa and boot chain do not require it, so we do not install it.
# Ubuntu's Aurora repository has neither tool.
for tool in asahi-fwextract asahi-fwupdate; do
    note "$tool not checked: the Aurora image does not install it"
done
[[ -d "$mnt/usr/lib/dracut/modules.d/99aurora-firmware" ]] && ok "dracut 99aurora-firmware" || bad "dracut module 99aurora-firmware missing"
[[ -d "$mnt/usr/lib/dracut/modules.d/91kernel-modules-aurora" ]] && ok "dracut 91kernel-modules-aurora" || bad "dracut module 91kernel-modules-aurora missing"
# The setting itself: a comment or a longer module name must not count.
if grep -qsE '^[[:space:]]*add_dracutmodules\+=.*["'"'"' ]aurora-firmware["'"'"' ]' "$mnt"/usr/lib/dracut/dracut.conf.d/*; then
    ok "dracut.conf.d enables aurora modules"
else bad "no dracut.conf.d entry adding aurora-firmware"; fi
else
# Paths differ per packaging family (Fedora lib64, Debian/Ubuntu lib, Arch boot)
check_any "m1n1 payload" false /usr/lib64/m1n1/m1n1.bin /usr/lib/m1n1/m1n1.bin /usr/lib/asahi-boot/m1n1.bin /boot/m1n1.bin
# /usr/lib/asahi-boot/u-boot.bin was a guess at Arch's filename under that
# directory; the real uboot-asahi package (asahi-alarm/asahi-alarm, verified
# by downloading uboot-asahi-2026.04.asahi2-1-aarch64.pkg.tar.xz and listing
# its contents directly) ships u-boot-nodtb.bin there instead, matching the
# other two families' filename — only the directory differs by family.
check_any "Apple U-Boot payload" false /usr/share/uboot/apple_m1/u-boot-nodtb.bin /usr/lib/u-boot/apple_m1/u-boot-nodtb.bin /usr/lib/asahi-boot/u-boot-nodtb.bin /boot/u-boot-nodtb.bin
# CentOS Hyperscale SIG's update-m1n1 RPM (EL10: skipjack/yellowfin/albacore)
# installs to /usr/sbin, not /usr/bin like Fedora's — verified by downloading
# update-m1n1-20250426.1-1.hs+asahi.el10.noarch.rpm from the Hyperscale
# packages-asahi repo and reading its file list directly (tunaOS#777). This
# was a hard-coded single-path check missing that family split, unlike the
# two checks above it — every yellowfin/skipjack sweep was scoring a FAIL for
# a binary that was actually present the whole time.
check_any "update-m1n1" false /usr/bin/update-m1n1 /usr/sbin/update-m1n1
# Hyperscale's update-m1n1 RPM genuinely does not ship a kernel-install.d (or
# postinst.d) hook — confirmed the same way, by reading its actual file list;
# there is no plausible alternate path to add here for this family. This is a
# real, still-open EL10 packaging gap (tunaOS#4259), not a harness bug like the
# path above. It does not leave EL10 boot-chain updates unmaintained in
# practice: this repo ships asahi-bootbin-sync.service
# (build_scripts/asahi/install-bootbin-sync.sh) specifically because bootc
# deploys never run package scriptlets anyway, on every family, Fedora
# included — a working kernel-install hook would never fire after a `bootc
# switch` regardless of which family's kernel it came from. So this FAIL
# tracks upstream packaging completeness, not "does this image regenerate its
# boot.bin after an upgrade" — that question is asahi-bootbin-sync.service's,
# and it does not depend on this hook existing.
check_any "update-m1n1 kernel hook" "$is_el10" /usr/lib/kernel/install.d/15-update-m1n1.install /etc/kernel/postinst.d/update-m1n1 /etc/kernel/postinst.d/zz-update-m1n1

echo "== firmware handling =="
check_file /usr/bin/asahi-fwextract
# Same family split as update-m1n1 above, same verification method: Hyperscale
# SIG's asahi-fwupdate RPM (asahi-fwupdate-20250426.1-1.hs+asahi.el10.noarch)
# installs to /usr/sbin/asahi-fwupdate. asahi-fwextract, checked just above,
# really is at /usr/bin in the same RPM family — the split is per-binary, not
# uniformly bin-vs-sbin, so it is not safe to assume from one to the other.
check_any "asahi-fwupdate" false /usr/bin/asahi-fwupdate /usr/sbin/asahi-fwupdate
[[ -d "$mnt/usr/lib/dracut/modules.d/99asahi-firmware" ]] && ok "dracut 99asahi-firmware" || bad "dracut module 99asahi-firmware missing"
[[ -d "$mnt/usr/lib/dracut/modules.d/91kernel-modules-asahi" ]] && ok "dracut 91kernel-modules-asahi" || bad "dracut module 91kernel-modules-asahi missing"
if grep -qs "asahi-firmware" "$mnt"/usr/lib/dracut/dracut.conf.d/*; then
    ok "dracut.conf.d enables asahi modules"
else bad "no dracut.conf.d entry adding asahi-firmware"; fi
fi
# best-effort: confirm the built initramfs actually contains the profile's modules
listing=""
if [[ "$profile" == aurora ]]; then
    # Read with the image's own lsinitrd, which matches the dracut that wrote
    # the file. dracut 112 with 3cpio writes two archives (stingray), and the
    # lsinitrd of dracut 060 on the CI runner lists neither file below.
    listing="$(podman run --rm --network=none --platform linux/arm64 --entrypoint lsinitrd \
        "$image" "${M#"$mnt"}/initramfs.img" 2>/dev/null)" || listing=""
fi
if [[ -z "$listing" ]] && command -v lsinitrd >/dev/null 2>&1; then
    listing="$(lsinitrd "$M/initramfs.img" 2>/dev/null)"
fi
if [[ -z "$listing" ]] && ! command -v lsinitrd >/dev/null 2>&1; then
    note "lsinitrd unavailable — initramfs content not verified"
elif [[ "$profile" == aurora ]]; then
    # "aurora" alone always matches: the header of lsinitrd and every module
    # path carry the kernel version. Ask for files that only the dracut module
    # 99aurora-firmware installs.
    missing=()
    for file in usr/share/aurora-vendor-firmware/functions.sh load-aurora-firmware.sh; do
        grep -qE "[ /-]${file//./\\.}$" <<<"$listing" || missing+=("$file")
    done
    if [[ ${#missing[@]} -eq 0 ]]; then ok "initramfs contains the aurora firmware loader"
    else bad "initramfs.img does not contain: ${missing[*]}"; fi
elif grep -q "$profile" <<<"$listing"; then ok "initramfs contains $profile bits"
else bad "initramfs.img does not contain $profile bits"; fi

echo "== audio stack (speakers stay disabled if any piece is missing) =="
if [[ "$profile" == aurora ]]; then
# aurora-audio obsoletes speakersafetyd and requires speakerguardd-v2.
check_any "speakerguardd" false /usr/libexec/speakerguardd-v2/speakerguardd /usr/lib/speakerguardd-v2/speakerguardd
check_file /usr/lib/systemd/system/speakerguardd-v2.service
else
check_file /usr/bin/speakersafetyd
check_file /usr/lib/systemd/system/speakersafetyd.service
fi
[[ -d "$mnt/usr/share/alsa/ucm2/conf.d/macaudio" ]] && ok "alsa-ucm macaudio profiles" || bad "alsa ucm2/conf.d/macaudio missing"
aa=$(ls "$mnt/usr/share/asahi-audio" 2>/dev/null | wc -l)
[[ "$aa" -ge 5 ]] && ok "asahi-audio machine profiles ($aa)" || bad "asahi-audio profiles missing"

echo "== misc userspace =="
# ELN does not build tiny-dfr.
if grep -qsx 'ID=eln' "$mnt/etc/os-release" "$mnt/usr/lib/os-release"; then
check_file /usr/bin/tiny-dfr true
check_file /usr/lib/systemd/system/tiny-dfr.service true
else
check_file /usr/bin/tiny-dfr "$is_el10"
check_file /usr/lib/systemd/system/tiny-dfr.service "$is_el10"
fi
if [[ "$profile" == aurora ]]; then
note "asahi-diagnose not checked: no package in the Aurora release provides it"
else
# Hyperscale asahi-scripts installs this in sbin (filelists, 2026-11-03).
# This package is available on EL10: absence is a regression, never a warning.
check_any "asahi-diagnose" false /usr/bin/asahi-diagnose /usr/sbin/asahi-diagnose
fi

echo
echo "RESULT: $pass passed, $fail failed, $warn warnings"
[[ "$fail" -eq 0 ]]
INNER
rc=$?
exit $rc
