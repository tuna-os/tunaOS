#!/usr/bin/env python3
"""Stand in for fastfetch in the sibling branding tests (tunaOS#6216).

It prints the text modules of the config.jsonc under XDG_CONFIG_DIRS as
`fastfetch --pipe -l none` lays them out, one `<key><separator><value>` line
each, so the verifier sees what the renderer wrote and not a string that a
test typed. {pretty-name} comes from the os-release of SIBLING_BRANDING_ROOT.
"""

import json
import os
from pathlib import Path

config_path = Path(os.environ["XDG_CONFIG_DIRS"]) / "fastfetch/config.jsonc"
config = json.loads(
    "".join(
        line
        for line in config_path.read_text(encoding="utf-8").splitlines(keepends=True)
        if not line.startswith("//")
    )
)
os_release = Path(os.environ["SIBLING_BRANDING_ROOT"]) / "usr/lib/os-release"
pretty_name = next(
    line.partition("=")[2].strip('"')
    for line in os_release.read_text(encoding="utf-8").splitlines()
    if line.startswith("PRETTY_NAME=")
)
for module in config["modules"]:
    if isinstance(module, dict) and module["type"] in ("os", "custom"):
        value = module["format"].replace("{pretty-name}", pretty_name)
        print(f"{module['key']}{config['display']['separator']}{value}")
