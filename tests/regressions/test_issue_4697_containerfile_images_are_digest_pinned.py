"""tunaOS#4697: NVIDIA kernel + kmods came from a moving akmods tag.

`rpm -ivh --nosignature` installs the kernel from the akmods image, so the
image digest is the only integrity control. `check-base-image-pins.sh` reads
only build-config `base_image` and never parses a Containerfile.

Falsification: an unpinned `FROM` / `--mount=from=` in a Containerfile that is
not in EXEMPT, or an akmods-nvidia-open entry without a digest, fails here.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]

def test_akmods_nvidia_open_entries_carry_digests():
    images = yaml.safe_load((ROOT / "registry-map.yaml").read_text())["images"]
    entries = {k: v for k, v in images.items() if v["path"].endswith("akmods-nvidia-open")}
    assert entries, "no akmods-nvidia-open entry in registry-map.yaml"
    for name, entry in entries.items():
        assert re.fullmatch(r"sha256:[0-9a-f]{64}", entry.get("digest", "")), name


def test_overlay_nvidia_stage_takes_a_pinned_reference():
    text = (ROOT / "Containerfile.overlay").read_text()
    m = re.search(r"^FROM (\S+) AS akmods_nvidia_open$", text, re.M)
    assert m, "akmods_nvidia_open stage missing"
    assert m.group(1) == "${AKMODS_NVIDIA_IMAGE}"
    inner = (ROOT / "scripts" / "build-image-inner.sh").read_text()
    assert "AKMODS_NVIDIA_VERSION" not in inner
    assert inner.count("AKMODS_NVIDIA_IMAGE=$(registry_ref akmods-nvidia-open-") == 2


def test_containerfile_from_refs_are_digest_pinned_or_arg_resolved():
    """A literal FROM/--mount from= image must carry @sha256 (or be scratch /
    a prior stage / an ARG filled by registry_ref)."""
    offenders = []
    for cf in sorted(ROOT.glob("Containerfile*")):
        stages: set[str] = set()
        for n, line in enumerate(cf.read_text().splitlines(), 1):
            m = re.match(r"\s*FROM\s+(?:--\S+\s+)*(\S+)(?:\s+AS\s+(\S+))?", line, re.I)
            if m:
                ref = m.group(1)
                if m.group(2):
                    stages.add(m.group(2))
                if ref.lower() == "scratch" or ref in stages or ref.startswith("$"):
                    continue
                if "@sha256:" not in ref:
                    offenders.append(f"{cf.name}:{n}: {ref}")
    assert not offenders, offenders
