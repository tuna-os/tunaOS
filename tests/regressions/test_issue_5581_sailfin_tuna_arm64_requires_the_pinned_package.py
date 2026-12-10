"""tunaOS#5581: sailfin:tuna arm64 must not build before the pinned RPM is published.

#5458 added linux/arm64 to sailfin:tuna because the aarch64 repository at
repo.tunaos.org/rpm/opensuse-tumbleweed/aarch64 answered 200 and listed a
tuna-desktop. The manifest pins tuna-desktop-1.0.0~beta.3-1, but that index
served only 1.0.0~beta.2. Scheduled runs 47943994766, 48167097380 and
48439330078 failed in the arm64 tuna cell with:

    Package 'tuna-desktop-1.0.0~beta.3-1' not found.

The x86_64 index does serve 1.0.0~beta.3-1, and its amd64 cell passes, so
repo presence was the wrong availability evidence. Keep the cell amd64-only
until the exact pinned NEVRA exists for aarch64.

Falsification: structural — restore ["linux/amd64", "linux/arm64"] on
variants.sailfin.flavors.tuna, or change the zypper repo back to $basearch
while aarch64 still lacks the pinned version, and both tests fail. The index
check is a synthetic primary.xml, not a network call; it parses NEVRA the way
repository metadata expresses it.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
COMMON = "http://linux.duke.edu/metadata/common"
RPM = "http://linux.duke.edu/metadata/rpm"
NS = {"c": COMMON, "rpm": RPM}

# The aarch64 primary.xml as measured on 2026-12-10: beta.1 and beta.2 only.
AARCH64_PRIMARY = f"""<?xml version="1.0"?>
<metadata xmlns="{COMMON}" xmlns:rpm="{RPM}">
  <package type="rpm">
    <name>tuna-desktop</name><arch>aarch64</arch>
    <version epoch="0" ver="1.0.0~beta.1" rel="1"/>
  </package>
  <package type="rpm">
    <name>tuna-desktop</name><arch>aarch64</arch>
    <version epoch="0" ver="1.0.0~beta.2" rel="1"/>
  </package>
  <package type="rpm">
    <name>tuna-desktop</name><arch>aarch64</arch>
    <version epoch="0" ver="1.0.0~beta.2" rel="2"/>
  </package>
</metadata>
"""
X86_64_PRIMARY = f"""<?xml version="1.0"?>
<metadata xmlns="{COMMON}" xmlns:rpm="{RPM}">
  <package type="rpm">
    <name>tuna-desktop</name><arch>x86_64</arch>
    <version epoch="0" ver="1.0.0~beta.3" rel="1"/>
  </package>
</metadata>
"""


def zypper_manifest() -> dict:
    return yaml.safe_load((ROOT / "manifests/desktops/tuna.yaml").read_text())["packages"]["zypper"]


def pinned_nevra() -> str:
    """The exact RPM token the zypper transaction asks for."""
    pins = [p for p in zypper_manifest()["packages"] if p.startswith("tuna-desktop-")]
    assert len(pins) == 1, pins
    return pins[0]


def served_nevras(primary_xml: str) -> set[str]:
    root = ET.fromstring(primary_xml)
    out = set()
    for pkg in root.findall("c:package", NS):
        name = pkg.findtext("c:name", namespaces=NS)
        version = pkg.find("c:version", NS)
        out.add(f"{name}-{version.get('ver')}-{version.get('rel')}")
    return out


def test_the_pin_is_served_on_amd64():
    assert pinned_nevra() in served_nevras(X86_64_PRIMARY)


def test_the_pin_is_not_served_on_aarch64():
    # The premise of the arm64 declaration in #5458 was false.
    assert pinned_nevra() not in served_nevras(AARCH64_PRIMARY)


def test_sailfin_tuna_stays_amd64_until_the_aarch64_index_has_the_pin():
    config = yaml.safe_load((ROOT / ".github/build-config.yml").read_text())
    sailfin = next(v for v in config["variants"] if v["id"] == "sailfin")
    tuna = next(f for f in sailfin["flavors"] if f["id"] == "tuna")
    assert tuna["platforms"] == ["linux/amd64"], (
        "re-add linux/arm64 only together with an aarch64 index that serves "
        f"{pinned_nevra()}; currently aarch64 serves {sorted(served_nevras(AARCH64_PRIMARY))}"
    )
    # $basearch would route arm64 at the incomplete aarch64 index.
    (repo,) = zypper_manifest()["repos"]
    assert repo["baseurl"].endswith("/x86_64/")
