"""EL10 XFCE builds amd64 and arm64; its layered flavors have no arm64 (tunaOS#5973).

manifests/desktops/xfce.yaml names an index for x86_64 and one for aarch64.
The arm64 kernels and drivers of xfce-hwe and xfce-nvidia are not reviewed.
"""

from __future__ import annotations

from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

CONFIG = Path(__file__).resolve().parents[1] / ".github" / "build-config.yml"


@pytest.mark.parametrize("variant", ["yellowfin", "albacore", "skipjack"])
def test_el10_xfce_builds_arm64_and_the_layered_flavors_do_not(variant):
    cfg = yaml.safe_load(CONFIG.read_text())
    entry = next(v for v in cfg["variants"] if v["id"] == variant)
    xfce = {
        f["id"]: f.get("platforms", entry["platforms"])
        for f in entry["flavors"]
        if f["id"].startswith("xfce") and f.get("build_image", True)
    }
    assert {"linux/amd64", "linux/arm64"} <= set(xfce.pop("xfce"))
    for flavor, declared in xfce.items():
        assert "linux/arm64" not in declared, f"{variant}:{flavor} declares {declared}"
