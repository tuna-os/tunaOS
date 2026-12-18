#!/usr/bin/env bash
# Prove the medium is hybrid: a GPT for USB and a UEFI El Torito image that
# contains the full ESP for CD (tunaOS#4913).
#
# Usage: installer-medium/repart/verify-hybrid.sh OUT.ISO [--dry-run]
#
# Fails when the file has no GPT with one ESP, no UEFI El Torito boot catalog,
# or a boot image that starts anywhere else or is shorter than the ESP. A
# CD-only boot image cannot hold the live kernel and initrd of a full medium.
# Needs sfdisk and xorriso (CI has both); reads the file only.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
IMG="${1:?usage: verify-hybrid.sh OUT.ISO [--dry-run]}"
if [[ "${2:-}" = "--dry-run" ]]; then
	echo "sfdisk --json ${IMG}: require label gpt and one EFI System partition"
	echo "xorriso -indev ${IMG} -report_el_torito plain: require the UEFI El Torito image at the ESP offset to cover the whole ESP (dry run: nothing read)"
	exit 0
fi
ESP_TYPE="C12A7328-F81F-11D2-BA4B-00A0C93EC93B"

table="$("${SFDISK:-sfdisk}" --json "${IMG}")" || {
	echo "verify-hybrid: sfdisk could not read a partition table from ${IMG}" >&2
	exit 1
}
report="$(LC_ALL=C "${XORRISO:-xorriso}" -indev "${IMG}" -report_el_torito plain -return_with SORRY 0 2>&1)" || {
	echo "verify-hybrid: xorriso could not read the El Torito catalog of ${IMG}" >&2
	echo "${report}" >&2
	exit 1
}
python3 -I "${HERE}/verify-hybrid.py" --esp-type "${ESP_TYPE}" \
	--sfdisk-json <(printf '%s' "${table}") \
	--el-torito-report <(printf '%s' "${report}")
