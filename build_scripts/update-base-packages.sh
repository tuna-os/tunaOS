#!/usr/bin/env bash
# update-base-packages.sh — bring the packages of a dnf4 bootc base image up to
# date, kernel included. 10-base-packages.sh runs it for CentOS Stream.
#
# WHY. CentOS stopped rebuilding centos-bootc:stream10 on 2026-11-13, and
# nothing here updated the packages in it: skipjack:gnome of 2026-12-19 still
# had the kernel and OpenSSL of November (tunaOS#6068).
#
# Every step is fatal. An image that is half updated must not be published.
#
# `dnf upgrade` alone returns 0 and leaves three kinds of defects (measured on
# centos-bootc@sha256:0df2ed8f, 2026-12-22, kernel -284 -> -295 and GRUB
# 2.12-58 -> 2.12-61):
#   * No initramfs for the new kernel. kernel-core's %posttrans fails with
#     "Invalid cross-device link", because /boot is a tmpfs in this build. dnf
#     prints the error and continues. 26-packages-post.sh builds the initramfs
#     for the one installed kernel, so this script proves that there is one.
#   * Old boot files. `bootc install` copies shim and GRUB from bootupd's
#     payload in /usr/lib/bootupd/updates, not from the packages, and no
#     scriptlet updates the payload.
#   * The changes that rpm-ostree made when CentOS composed the base image are
#     undone, because an update writes the files of the package again:
#     systemd-firstboot is back and waits at the console, `/home` has no SELinux
#     label, and the new policy modules go to /var/lib/selinux, which this image
#     does not read, so the old policy stays active.
#
# TUNAOS_SYSROOT prefixes every image path; it is empty in a build.
set -euo pipefail

R="${TUNAOS_SYSROOT:-}"
UPDATES="${R}/usr/lib/bootupd/updates"
SELINUX="${R}/etc/selinux/targeted"
ALIASES="${SELINUX}/contexts/files/file_contexts.subs_dist"
PACKAGE_STORE="${R}/var/lib/selinux/targeted/active/modules/100"
# Files that rpm-ostree writes in place of the one in the systemd package.
COMPOSE_FILES=(/usr/lib/kernel/install.conf /usr/lib/tmpfiles.d/provision.conf)
KERNEL_PACKAGES=(kernel kernel-core kernel-modules kernel-modules-core kernel-modules-extra kernel-uki-virt kernel-devel kernel-devel-matched)

# shellcheck source=build_scripts/lib/packages.sh
source "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/lib/packages.sh"

die() {
	echo "ERROR: update-base-packages.sh: $*" >&2
	exit 1
}

# ── 1. packages ──────────────────────────────────────────────────────────────
package_list() { rpm -qa --queryformat '%{NAME}.%{ARCH} %{VERSION}-%{RELEASE}\n' | LC_ALL=C sort; }
before="$(package_list)"
saved="$(mktemp -d)"
trap 'rm -rf "${saved}"' EXIT
for file in "${COMPOSE_FILES[@]}"; do
	[[ ! -f "${R}${file}" ]] || install -Dpm0644 "${R}${file}" "${saved}${file}"
done
# Files that a package owns and the compose removed. rpm returns 1 when it
# prints any difference.
mapfile -t removed < <({ rpm -Va --nodeps --nodigest --nosignature --nofiledigest || true; } |
	awk '$1 == "missing" && $NF ~ "^/(usr|etc)/" { print $NF }')
# rpm-ostree puts a comment with its own URL above each alias that it adds.
ostree_aliases="$(awk '/^#.*\/rpm-ostree\// { url = $0; next } url && NF == 2 { print url; print } { url = "" }' "${ALIASES}")"
dnf_retry -y upgrade --refresh
after="$(package_list)"
echo "== packages changed by the base update (< base image, > this build) =="
diff <(printf '%s\n' "${before}") <(printf '%s\n' "${after}") | grep '^[<>]' || echo "(none)"

# ── 2. the changes of the base image compose ─────────────────────────────────
for file in "${removed[@]}"; do
	[[ -e "${R}${file}" || -L "${R}${file}" ]] || continue
	echo "removing again: ${file}"
	rm -rf "${R}${file}"
done
for file in "${COMPOSE_FILES[@]}"; do
	[[ -f "${saved}${file}" ]] || continue
	cmp -s "${saved}${file}" "${R}${file}" || { echo "restoring: ${file}" && cp "${saved}${file}" "${R}${file}"; }
done
while read -r url && read -r path target; do
	awk -v path="${path}" '$1 == path { found = 1 } END { exit !found }' "${ALIASES}" && continue
	echo "restoring the SELinux path alias: ${path} ${target}"
	printf '%s\n%s %s\n' "${url}" "${path}" "${target}" >>"${ALIASES}"
done <<<"${ostree_aliases}"
if [[ -d "${PACKAGE_STORE}" ]] && grep -q '^store-root=/etc/selinux$' "${R}/etc/selinux/semanage.conf"; then
	echo "moving the updated SELinux modules to /etc/selinux"
	rm -rf "${SELINUX}/active/modules/100"
	cp -a "${PACKAGE_STORE}" "${SELINUX}/active/modules/100"
	rm -rf "${R}/var/lib/selinux"
	semodule -n -B -s targeted
fi

# ── 3. exactly one kernel ────────────────────────────────────────────────────
mapfile -t kernels < <(rpm -q --queryformat '%{VERSION}-%{RELEASE}.%{ARCH}\n' kernel-core)
((${#kernels[@]} == 1)) || die "expected one kernel-core, found: ${kernels[*]}"
kver="${kernels[0]}"
for package in "${KERNEL_PACKAGES[@]}"; do
	rpm -q --quiet "${package}" || continue
	installed="$(rpm -q --queryformat '%{VERSION}-%{RELEASE}.%{ARCH}\n' "${package}")"
	[[ "${installed}" == "${kver}" ]] || die "${package} is ${installed//$'\n'/, }, but the kernel is ${kver}"
done
# The initramfs of the base image has no owner, so an update can leave the old
# directory behind. The kernel ABI directories are not kernels (tunaOS#1118).
for tree in "${R}"/usr/lib/modules/[0-9]*/; do
	[[ "$(basename "${tree}")" == "${kver}" ]] && continue
	echo "removing the module directory of a replaced kernel: ${tree}"
	rm -rf "${tree}"
done
for file in vmlinuz modules.dep; do
	[[ -s "${R}/usr/lib/modules/${kver}/${file}" ]] || die "kernel ${kver} has no ${file}"
done

# ── 4. the boot files that `bootc install` copies ────────────────────────────
mapfile -t boot_packages < <(rpm -qa --queryformat '%{NAME}\n' | grep -E '^(shim|grub2-efi)-(x64|aa64)$')
((${#boot_packages[@]} == 2)) || die "expected a shim and a GRUB package, found: ${boot_packages[*]}"

# Print each payload file that is not the file of the installed package. The
# packages are signed, so equal digests also keep the Secure Boot signatures.
stale_boot_files() {
	local path digest nevra
	while read -r path digest; do
		[[ "$(sha256sum "${UPDATES}/${path#/boot/efi/}" 2>/dev/null | cut -d' ' -f1)" == "${digest}" ]] ||
			echo "${path#/boot/efi/}"
	done < <(rpm -q --dump "${boot_packages[@]}" | awk '$1 ~ "^/boot/efi/EFI/" && $4 !~ /^0*$/ { print $1, $4 }')
	while read -r nevra; do
		grep -qF "${nevra}" "${UPDATES}/EFI.json" || echo "EFI.json: no ${nevra}"
	done < <(rpm -q --queryformat '%{NAME}-%|EPOCH?{%{EPOCH}:}|%{VERSION}-%{RELEASE}\n' "${boot_packages[@]}")
}

if [[ -n "$(stale_boot_files)" ]]; then
	echo "== updating the bootupd payload =="
	# /boot is empty in the build, and the update wrote only the packages that
	# changed. bootupd needs the files of both, below usr/lib/ostree-boot.
	dnf_retry -y reinstall "${boot_packages[@]}"
	install -d "${R}/usr/lib/ostree-boot"
	cp -r "${R}/boot/efi" "${R}/usr/lib/ostree-boot/"
	rm -rf "${UPDATES}"
	bootupctl backend generate-update-metadata "${R:-/}"
	# /boot/efi has mode 0700; the payload of the base image has 0755.
	find "${UPDATES}/EFI" -type d -exec chmod 0755 {} +
fi
stale="$(stale_boot_files)"
[[ -z "${stale}" ]] || die "the bootupd payload does not match ${boot_packages[*]}: ${stale//$'\n'/, }"
echo "boot files: $(rpm -q "${boot_packages[@]}" | paste -sd' ')"

# ── 5. lock the kernel again ─────────────────────────────────────────────────
# A later transaction must not add a second kernel, or a kernel-devel for a
# different one. The full version is needed: for a package that is not
# installed, a bare name locks every available version and holds nothing.
dnf versionlock add "${KERNEL_PACKAGES[@]/%/-${kver%.*}}"
locked="$(dnf versionlock list)"
for package in kernel-core kernel-devel; do
	grep -qE "^${package}-([0-9]+:)?${kver%.*}" <<<"${locked}" || die "${package} is not locked to ${kver}"
done
echo "kernel ${kver}: installed once and locked"
