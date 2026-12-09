#!/usr/bin/env bash
# Give the live layer the TPM device TCTI of tpm2-tss when the cell image has
# none (tunaOS#5307). Containerfile.live runs this on the cell base, before it
# builds the initramfs again.
#
# systemd loads libtss2-tcti-device.so.0 with dlopen() to reach /dev/tpmrm0.
# No package declares that dependency. openSUSE's tpm2.0-tools pulls in
# libtss2-esys0, -mu0, -rc0 and -tctildr0, but not libtss2-tcti-device0, and
# sailfin:gnome shipped without it. The installer's systemd-repart then
# stopped while it sealed the root to the TPM (run 46832602750, debug log):
#   Shared library 'libtss2-tcti-device.so.0' is not available
#   TPM TCTI driver not available.
#   ERRNO=65 EXIT_STATUS=1
# The error is logged at debug level only, so fishermand reported the last
# info line, "Informing kernel about changed partitions...".
#
# The installer copies the medium, so the installed system keeps the library,
# and dracut's tpm2-tss module puts it in the initramfs that unlocks the root.
# TCTI_ROOT is for the test suite; a build leaves it unset.
set -euo pipefail

root="${TCTI_ROOT:-}"
lib=libtss2-tcti-device.so.0

have_lib() {
	local d
	for d in "${root}"/usr/lib64 "${root}"/usr/lib "${root}"/usr/lib/*-linux-gnu; do
		[[ -e "${d}/${lib}" ]] && return 0
	done
	return 1
}

if have_lib; then
	echo "live-tpm2-tcti: the image has ${lib}"
	exit 0
fi

echo "live-tpm2-tcti: the image has no ${lib}; installing it"
if command -v apt-get >/dev/null 2>&1; then
	mkdir -p "${root}/var/cache/apt/archives/partial" \
		"${root}/var/lib/apt/lists/partial" "${root}/var/log/apt"
	apt-get update -qq
	# Debian 13 and Ubuntu 24.04 renamed the package for the 64-bit time_t ABI.
	DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends libtss2-tcti-device0t64 ||
		DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends libtss2-tcti-device0
	apt-get clean
	rm -rf "${root}/var/lib/apt/lists/"*
elif command -v dnf5 >/dev/null 2>&1; then
	dnf5 install -y --setopt=install_weak_deps=False tpm2-tss
elif command -v dnf >/dev/null 2>&1; then
	dnf install -y --setopt=install_weak_deps=False tpm2-tss
elif command -v zypper >/dev/null 2>&1; then
	zypper --non-interactive install -y --no-recommends libtss2-tcti-device0
elif command -v pacman >/dev/null 2>&1; then
	pacman -Sy --noconfirm --needed tpm2-tss
# Wolfi (wolffish): tpm2-tss ships /usr/lib/libtss2-tcti-device.so.0 (measured in wolfi-base).
elif command -v apk >/dev/null 2>&1; then
	apk add --no-cache tpm2-tss
else
	echo "live-tpm2-tcti: error: no package manager that this script knows (apt-get, dnf5, dnf, zypper, pacman, apk)" >&2
	exit 1
fi

if ! have_lib; then
	echo "live-tpm2-tcti: error: the install left no ${lib}" >&2
	exit 1
fi
echo "live-tpm2-tcti: ${lib} installed"
