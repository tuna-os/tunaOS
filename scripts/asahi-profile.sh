#!/usr/bin/env bash
# Print the verify-asahi-image.sh profile for an Apple Silicon image ref: the
# asahi_stack that tunaos.toml gives the variant's -asahi flavors, else
# "asahi". The variant is the repository name, or an alias of it. All the
# desktops of one variant use one stack, so the tag is not read.
#
# Usage: asahi-profile.sh <image-ref>
set -euo pipefail

name="${1:?usage: asahi-profile.sh <image-ref>}"
name="${name%@*}"
name="${name##*/}"
name="${name%%:*}"

python3 - "$name" "$(dirname "$0")" <<'PY'
import sys
from pathlib import Path

name, scripts = sys.argv[1], Path(sys.argv[2]).resolve()
sys.path.insert(0, str(scripts / "lib"))
import tunaos_config

for variant_id, variant in tunaos_config.load()["variants"].items():
    if name not in (variant_id, variant.get("publish_name"), *variant.get("aliases", [])):
        continue
    for flavor in variant["flavors"]:
        if flavor["id"].endswith("-asahi") and "asahi_stack" in flavor:
            print(flavor["asahi_stack"])
            sys.exit(0)
print("asahi")
PY
