#!/usr/bin/env bash
# Make the .bmap block map of the hybrid medium (tunaOS#5088).
#
# Usage: make-bmap.sh ISO OUT.bmap [SUMMARY_FILE]
#
# `bmaptool create` records which blocks of ISO hold data, with a checksum per
# range. `bmaptool copy` then writes only those blocks to a USB drive and
# verifies them. The image bytes do not change: the map only describes them.
# The script prints the sparse ratio (mapped bytes over apparent size).
set -euo pipefail

iso=${1:?usage: make-bmap.sh ISO OUT.bmap [SUMMARY_FILE]}
out=${2:?usage: make-bmap.sh ISO OUT.bmap [SUMMARY_FILE]}
summary=${3:-}

[[ -f "$iso" ]] || { echo "make-bmap: no such image: $iso" >&2; exit 1; }
command -v bmaptool >/dev/null || { echo "make-bmap: bmaptool is not installed (apt: bmap-tools)" >&2; exit 1; }

bmaptool create --output "$out" "$iso"

python3 - "$iso" "$out" "$summary" <<'PY'
import re, sys
from pathlib import Path
iso, bmap, summary = sys.argv[1:4]
text = Path(bmap).read_text()
def tag(name):
    m = re.search(rf"<{name}>\s*(\d+)\s*</{name}>", text)
    if not m:
        sys.exit(f"make-bmap: {name} missing from {bmap}")
    return int(m.group(1))
size, mapped = tag("ImageSize"), tag("MappedBlocksCount") * tag("BlockSize")
ratio = mapped / size if size else 0.0
line = (f"bmap: {Path(iso).name} apparent {size / 1e9:.2f} GB, "
        f"mapped {mapped / 1e9:.2f} GB ({ratio:.1%} written by bmaptool copy)")
print(line)
if summary:
    with open(summary, "a") as f:
        f.write(f"### Block map\n\n{line}\n\n")
PY
