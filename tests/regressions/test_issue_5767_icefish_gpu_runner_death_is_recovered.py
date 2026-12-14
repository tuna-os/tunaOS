"""tunaOS#5767: an Icefish GPU runner that dies must be retried, not left red.

What shipped: build-icefish.yml's `niri (GPU session)` job on the self-hosted
tuna-iso-gpu scale set. In the scheduled run 49315136997 (job 151782708675)
the runner died about ten minutes into the session test: no step log was
uploaded, the evidence artifact was absent, and the job annotation was "The
self-hosted runner lost communication with the server".

What already existed: rerun-infra-failures.yml classifies that exact message
as infra, and treats a job with no downloadable log as runner death. Its
trigger list simply did not include Build Icefish, so the only recovery path
for the failure mode could not see it.

What the test holds: Build Icefish is in the classifier's workflow_run list,
its scheduled runs pass the classify condition, and the no-log/lost-
communication signatures stay in the classifier.

Falsification: structural. Remove "Build Icefish" from
rerun-infra-failures.yml and test_the_classifier_watches_build_icefish fails;
change the classify condition to exclude schedule and
test_a_scheduled_icefish_run_can_be_classified fails.
"""
from __future__ import annotations

import pathlib

import pytest

yaml = pytest.importorskip("yaml")

ROOT = pathlib.Path(__file__).resolve().parents[2]
RERUN = ROOT / ".github" / "workflows" / "rerun-infra-failures.yml"


def classifier() -> dict:
    return yaml.safe_load(RERUN.read_text(encoding="utf-8"))


def triggers(doc: dict) -> dict:
    on = doc.get("on", doc.get(True))
    return on if isinstance(on, dict) else {}


def test_the_classifier_watches_build_icefish():
    watched = triggers(classifier())["workflow_run"]["workflows"]
    assert "Build Icefish" in watched


def test_a_scheduled_icefish_run_can_be_classified():
    condition = classifier()["jobs"]["classify-and-rerun"]["if"]
    assert "github.event.workflow_run.event == 'schedule'" in condition
    assert "github.event.workflow_run.run_attempt == 1" in condition


def test_runner_death_is_still_an_infra_signature():
    body = RERUN.read_text(encoding="utf-8")
    assert "lost communication with the server" in body
    assert "no logs (runner death) -> infra" in body