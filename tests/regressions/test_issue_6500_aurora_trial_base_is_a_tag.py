"""tunaOS#6500: the Aurora trial base must not be pinned to a digest.

The trial Containerfile pinned quay.io/fedora/fedora-bootc:45 by digest. Quay
deletes replaced fedora-bootc manifests: the manifest GET for
sha256:84d3b4c6... answered 404 while :45 answered sha256:a606338c..., and
`aurora on Fedora 45 (arm64)` stopped in the base pull with exit code 125 on
PRs #6483 and #6375. The previous digest went the same way within about a day.

Falsification: structural. Put `@sha256:...` back on the base image, or remove
the renovate.json rule that stops `docker:pinDigests` from adding it, and this
fails.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONTAINERFILE = "build_scripts/asahi/Containerfile.aurora-trial"
IMAGE = "quay.io/fedora/fedora-bootc"


def test_the_trial_base_is_the_release_tag():
    text = (ROOT / CONTAINERFILE).read_text(encoding="utf-8")
    assert re.findall(r"(?m)^ARG BASE_IMAGE=(\S+)", text) == [f"{IMAGE}:45"]
    assert re.findall(r"(?m)^FROM\s+(\S+)", text) == ["${BASE_IMAGE}"]


def test_renovate_does_not_pin_the_trial_base_again():
    rules = json.loads((ROOT / "renovate.json").read_text(encoding="utf-8"))["packageRules"]
    matching = [
        rule
        for rule in rules
        if CONTAINERFILE in rule.get("matchFileNames", [])
        and IMAGE in rule.get("matchPackageNames", [])
    ]
    assert matching and matching[-1].get("pinDigests") is False
