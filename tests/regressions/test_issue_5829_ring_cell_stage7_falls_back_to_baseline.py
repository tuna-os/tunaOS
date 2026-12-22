"""tunaOS#5829: a non-sibling cell with no usable :candidate still gets a stage 7 candidate.

What shipped: in image-installer nightlies 48900317732 to 50063937566,
yellowfin:kde, yellowfin:niri and skipjack:niri passed stages 1-6 on both
boots and exited 3. The step "Resolve baseline and candidate" read
`<image>-candidate` with `skopeo inspect --format '{{.Digest}}'`, and set the
candidate to empty when the read failed or equalled `-testing`. run_e2e.py then
recorded stage 7 as `todo` and `finish()` changed exit 0 to 3. The reads failed
because yellowfin:kde-candidate is an index with only an amd64/v2 manifest and
skipjack:niri-candidate an index with no manifest (measured 2026-12-17).

What the test holds: the step's own shell, run with a stub skopeo, writes the
baseline digest as the candidate when `-candidate` is unreadable or equals
`-testing`, and the `-candidate` digest when it is a different build.

Falsification: behavioural. Restore the non-sibling branch of the step from
origin/main and `candidate=` is empty in the first two cases.
"""

import json
import os
import stat
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/image-installer.yml"

TESTING = "sha256:" + "f" * 64
CANDIDATE = "sha256:" + "c" * 64

# Answers like skopeo: a tag missing from the map fails as an unreadable
# index does ("no image found in image index for architecture amd64").
STUB_SKOPEO = r"""#!/usr/bin/env python3
import json, os, sys
tags = json.loads(os.environ["STUB_TAGS"])
ref = sys.argv[-1].removeprefix("docker://")
tag = ref.rpartition(":")[2]
if sys.argv[1] != "inspect" or tag not in tags:
    sys.exit(1)
print(tags[tag])
"""


def resolve_step():
    doc = yaml.safe_load(WORKFLOW.read_text())
    steps = doc["jobs"]["e2e"]["steps"]
    return next(s for s in steps if s.get("id") == "base")["run"]


def run_step(tmp_path, tags):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    skopeo = bin_dir / "skopeo"
    skopeo.write_text(STUB_SKOPEO)
    skopeo.chmod(skopeo.stat().st_mode | stat.S_IEXEC)
    out = tmp_path / "output"
    out.write_text("")
    env = {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "STUB_TAGS": json.dumps(tags),
        "SIBLING_IMAGE": "",
        "CALLER_CANDIDATE": "",
        "GITHUB_OUTPUT": str(out),
        "CELL": "yellowfin:kde",
    }
    subprocess.run(["bash", "-c", resolve_step()], cwd=ROOT, env=env, check=True, capture_output=True, text=True)
    return dict(line.split("=", 1) for line in out.read_text().splitlines() if "=" in line)


def test_an_unreadable_candidate_falls_back_to_the_baseline(tmp_path):
    got = run_step(tmp_path, {"kde-testing": TESTING})
    assert got["baseline"] == TESTING
    assert got["candidate"] == TESTING, f"stage 7 gets no candidate: {got!r}"


def test_a_candidate_equal_to_testing_is_still_a_candidate(tmp_path):
    got = run_step(tmp_path, {"kde-testing": TESTING, "kde-candidate": TESTING})
    assert got["candidate"] == TESTING, f"stage 7 gets no candidate: {got!r}"


def test_a_different_candidate_build_is_used(tmp_path):
    got = run_step(tmp_path, {"kde-testing": TESTING, "kde-candidate": CANDIDATE})
    assert got == {"baseline": TESTING, "candidate": CANDIDATE}
