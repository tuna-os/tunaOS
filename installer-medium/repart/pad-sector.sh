#!/usr/bin/env bash
# Make the medium a whole number of 2048-byte CD sectors (tunaOS#5908).
#
# Usage: installer-medium/repart/pad-sector.sh IMAGE
#
# systemd-repart sizes the image in steps smaller than a CD sector. Ventoy
# refuses such an ISO in both its modes: "The size of the iso file is invalid.
# File corrupted ?" (16795058688 bytes, 512 over, run 51691625326). The file
# grows with zeros and the backup GPT moves to the new end. No partition moves,
# and the ISO 9660 file system is not touched.
set -euo pipefail

IMG="${1:?usage: pad-sector.sh IMAGE}"
size="$(stat -c %s "${IMG}")"
padded=$(((size + 2047) / 2048 * 2048))
[[ ${padded} -eq ${size} ]] && exit 0
truncate -s "${padded}" "${IMG}"
sfdisk --quiet --relocate gpt-bak-std "${IMG}"
echo "pad-sector: ${IMG} grew from ${size} to ${padded} bytes"
