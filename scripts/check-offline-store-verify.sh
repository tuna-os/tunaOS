#!/usr/bin/env bash
# Fail an ISO that carries an offline store when its build log does not show
# tacklebox reading the payload layers back (tunaOS#6107, tacklebox#604).
# Also surface which SELinux labelling lines the build printed; they never fail.
# Usage: check-offline-store-verify.sh <iso> <build-log>
set -euo pipefail

if [[ $# -ne 2 ]]; then
	echo "usage: $0 <iso> <build-log>" >&2
	exit 2
fi
iso=$1
log=$2

notice_matches() {
	local line
	while IFS= read -r line; do
		echo "::notice::${line}"
	done <<<"$1"
}

# A listing that fails is an error, never "this ISO has no store".
if ! listing="$(xorriso -indev "$iso" -find /LiveOS -type f -name store.squashfs.img)"; then
	echo "::error::xorriso could not list /LiveOS in ${iso}"
	exit 1
fi

# -a: build logs can hold bytes that make grep treat them as binary.
verify="$(grep -aF '[offline-store] verifying layers of' "$log" || true)"
if [[ -n "$verify" ]]; then
	notice_matches "$verify"
elif [[ "$listing" == *store.squashfs.img* ]]; then
	echo "::error::${iso} carries LiveOS/store.squashfs.img but ${log} has no '[offline-store] verifying layers of' line"
	exit 1
else
	echo "::notice::no LiveOS/store.squashfs.img in ${iso}; no offline-store layers to verify"
fi

labels="$(grep -aF -e 'squashfs carries SELinux labels' -e 'selinux-pseudo failed' \
	-e 'mksquashfs -pf rejected' "$log" || true)"
if [[ -n "$labels" ]]; then
	notice_matches "$labels"
else
	echo "::notice::no SELinux labelling line in ${log}"
fi
