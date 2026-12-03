"""tunaOS#5378: a sibling cell gets a stage 7 candidate without one from the caller.

What shipped: in image-installer run 47052226564, brussels:xfce passed stages
1-6 on both boots and exited 3. The step "Resolve baseline and candidate" took
a sibling's candidate only from `inputs.candidate`. A dispatch and the nightly
grid send none, so run_e2e.py recorded stage 7 as `todo` ("no --candidate
digest given"), and `finish()` changed exit code 0 to 3. When a caller did send
a digest, the step wrote `<repo>@sha256:...`. run_e2e.py adds the repository
itself, so the switch target was `<repo>@<repo>@sha256:...`.

What the test holds: the step's own shell, run with a stub skopeo that serves
the tags of ghcr.io/tuna-os/brussels, writes as the candidate the digest of
the newest `nightly-YYYYMMDD` tag that is not the baseline. A caller's digest
goes through as a bare digest. With no other digest, the candidate stays empty.

Falsification: behavioural. Restore the sibling branch of the step from
origin/main and `candidate=` is empty for the dispatch case, as in run
47052226564, and the caller case writes `ghcr.io/tuna-os/brussels@sha256:...`.
"""

import importlib.util
import json
import os
import stat
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/image-installer.yml"

LATEST = "sha256:" + "b" * 64
NIGHTLY_1201 = "sha256:" + "3" * 64
# `skopeo list-tags docker://ghcr.io/tuna-os/brussels` on 2026-12-03 (cut):
# nightly-20261202 is the same build as :latest.
TAGS = {
    "latest": LATEST,
    "nightly": LATEST,
    "nightly-20261202": LATEST,
    "nightly-20261201": NIGHTLY_1201,
    "nightly-20261130": "sha256:" + "f" * 64,
    "7eab857b453c603f555cf1ad8a6196c3f09610db": LATEST,
    "sha256-baab9d5362fb44550ad9152cfda36c786e7d85a97d8e8f952e97e93f45725248": "sha256:" + "a" * 64,
}

STUB_SKOPEO = r"""#!/usr/bin/env python3
import json, os, sys
tags = json.loads(os.environ["STUB_TAGS"])
args = sys.argv[1:]
ref = args[-1].removeprefix("docker://")
if args[0] == "list-tags":
    print(json.dumps({"Repository": ref, "Tags": list(tags)}))
elif args[0] == "inspect":
    tag = ref.rpartition(":")[2]
    if tag not in tags:
        sys.exit(1)
    print(tags[tag])
else:
    sys.exit(2)
"""


def resolve_step():
    doc = yaml.safe_load(WORKFLOW.read_text())
    steps = doc["jobs"]["e2e"]["steps"]
    return next(s for s in steps if s.get("id") == "base")["run"]


def run_step(tmp_path, tags, caller=""):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    skopeo = bin_dir / "skopeo"
    skopeo.write_text(STUB_SKOPEO)
    skopeo.chmod(skopeo.stat().st_mode | stat.S_IEXEC)
    sudo = bin_dir / "sudo"
    sudo.write_text("#!/bin/sh\nexit 0\n")  # the pull of the image
    sudo.chmod(sudo.stat().st_mode | stat.S_IEXEC)
    out = tmp_path / "output"
    out.write_text("")
    env = {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "STUB_TAGS": json.dumps(tags),
        "SIBLING_IMAGE": "ghcr.io/tuna-os/brussels:latest",
        "CALLER_CANDIDATE": caller,
        "GITHUB_OUTPUT": str(out),
        "CELL": "brussels:xfce",
    }
    subprocess.run(["bash", "-c", resolve_step()], cwd=ROOT, env=env, check=True, capture_output=True, text=True)
    return dict(line.split("=", 1) for line in out.read_text().splitlines() if "=" in line)


def test_a_dispatch_of_a_sibling_gets_the_previous_nightly_as_its_candidate(tmp_path):
    got = run_step(tmp_path, TAGS)
    assert got["baseline"] == LATEST
    assert got["candidate"] == NIGHTLY_1201, f"stage 7 gets no candidate: {got!r}"


def test_a_callers_digest_goes_to_run_e2e_as_a_bare_digest(tmp_path):
    caller = "sha256:" + "c" * 64
    assert run_step(tmp_path, TAGS, caller=caller)["candidate"] == caller


def test_a_sibling_with_one_published_build_keeps_no_candidate(tmp_path):
    one = {"latest": LATEST, "nightly-20261202": LATEST}
    assert run_step(tmp_path, one)["candidate"] == ""


def test_the_pick_skips_undated_tags_and_the_baseline():
    spec = importlib.util.spec_from_file_location(
        "sibling_candidate", ROOT / "scripts/installer-e2e/sibling_candidate.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    repo = module.repository("ghcr.io/tuna-os/brussels:latest")
    assert repo == "ghcr.io/tuna-os/brussels"
    seen = []

    def digest(ref):
        seen.append(ref)
        return TAGS[ref.rpartition(":")[2]]

    assert module.pick(repo, LATEST, list(TAGS), digest) == NIGHTLY_1201
    assert seen == [f"{repo}:nightly-20261202", f"{repo}:nightly-20261201"]
