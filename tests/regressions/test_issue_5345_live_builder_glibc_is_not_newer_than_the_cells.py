"""tunaOS#5345: the live medium's builder moved to Fedora Rawhide and broke wolffish.

Renovate PRs #5309 and #5311 moved the installer medium's Fedora builder
(installer-medium/Containerfile.live, sysext/Containerfile.sysext,
frontends/gnome-setup/Containerfile) from fedora:43 to fedora:46, which is
Rawhide with glibc 2.44.9000. gnome-setup, built there, then needed
GLIBC_2.45, and on wolffish (glibc 2.44) the installer never started:
"/usr/bin/gnome-setup: /usr/lib/libc.so.6: version `GLIBC_2.45' not found",
image-installer run 48180423344, stage live-boot "no readiness stamp".

The builders are back on fedora:43 (glibc 2.42), and renovate.json no longer
proposes Fedora majors for installer-medium/. A new builder release is a
deliberate change.

Falsification: drop the renovate rule, or let one builder move to another
Fedora release than the others, and a test fails.
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILDERS = (
    "installer-medium/Containerfile.live",
    "installer-medium/sysext/Containerfile.sysext",
    "installer-medium/frontends/gnome-setup/Containerfile",
)


def _release(path: str) -> int:
    text = (ROOT / path).read_text(encoding="utf-8")
    m = re.search(r"(?:registry\.fedoraproject\.org/)?fedora:(\d+)@sha256:[0-9a-f]{64}", text)
    assert m, f"{path}: no digest-pinned Fedora builder"
    return int(m.group(1))


def test_every_builder_is_on_one_fedora_release():
    releases = {path: _release(path) for path in BUILDERS}
    assert len(set(releases.values())) == 1, releases


def test_renovate_does_not_propose_fedora_majors_for_the_medium():
    rules = json.loads((ROOT / "renovate.json").read_text(encoding="utf-8"))["packageRules"]
    blocked = [r for r in rules
               if r.get("enabled") is False and "major" in r.get("matchUpdateTypes", [])
               and any(g.startswith("installer-medium/") for g in r.get("matchFileNames", []))
               and {"registry.fedoraproject.org/fedora", "fedora"} <= set(r.get("matchPackageNames", []))]
    assert blocked, "renovate.json would again propose a Fedora major for the medium's builders"
