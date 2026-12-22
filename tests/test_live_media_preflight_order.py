"""Every published live ISO workflow runs the preflight before it boots or
uploads the ISO (tunaOS#4904). Compares step order, not just presence."""
import pathlib

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
# workflow -> substring of the first step that consumes the ISO
CASES = {
    "iso-e2e.yml": "iso-e2e.sh",
    "publish-iso-groups.yml": "iso-e2e.sh",
    "live-iso-bootc.yml": "upload-artifact",
    "reusable-build-artifacts.yml": "iso-e2e.sh",
}


def _steps(wf):
    doc = yaml.safe_load((ROOT / ".github/workflows" / wf).read_text())
    for job in doc["jobs"].values():
        yield from job.get("steps", [])


@pytest.mark.parametrize("wf,consumer", CASES.items())
def test_preflight_precedes_consumer(wf, consumer):
    steps = list(_steps(wf))
    text = [(s.get("run", "") + " " + s.get("uses", "")) for s in steps]
    pre = [i for i, t in enumerate(text) if "live-media-preflight.sh" in t and "--iso" in t]
    use = [i for i, t in enumerate(text) if consumer in t]
    assert pre, f"{wf} never runs live-media-preflight.sh --iso"
    assert use, f"{wf} has no step containing {consumer}"
    assert pre[0] < use[0], f"{wf}: preflight must come before {consumer}"
