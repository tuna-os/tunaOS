"""The nightly publishes each qualified medium, moves its cell tag, and prunes only its own cell.

ADR 0018, decision update of 2026-12-17: the image-based medium is the
default install path for every supported cell. The nightly therefore
publishes the medium of each cell that passes all seven stages, from the job
that built and booted it, and retention keeps five dated media per cell.

Falsification: behavioural for retention -- `retain-tags.py` runs on a
version list where `bonito-gnome-` is also the prefix of `bonito-gnome-nvidia`
tags; a prefix match deletes the other cell's media and the test fails. It
also fails when a version that carries the moving tag is deleted, or when the
cosign referrer index of a deleted version stays. Behavioural for the nightly
set -- `matrix.py --nightly` on two days must cover every amd64 supported
cell. Structural for the workflow -- the schedule must reach PUBLISH, and the
moving tag must follow the signature and the cold verify; revert either and a
test here fails.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/image-installer.yml"
RETAIN = ROOT / "installer-medium/publish/retain-tags.py"
MATRIX = ROOT / "scripts/installer-e2e/matrix.py"

spec = importlib.util.spec_from_file_location("medium_retain_tags", RETAIN)
retain = importlib.util.module_from_spec(spec)
spec.loader.exec_module(retain)


def version(vid, tags, digest_char="0"):
    return {"id": vid, "name": "sha256:" + digest_char * 64, "metadata": {"container": {"tags": tags}}}


def test_retention_keeps_the_newest_and_never_touches_another_cell():
    versions = [version(i, [f"bonito-gnome-2026120{i}"], str(i)) for i in range(1, 8)]
    versions += [version(10 + i, [f"bonito-gnome-nvidia-2026120{i}"], "a") for i in range(1, 8)]
    pruned = retain.plan("bonito-gnome", 5, versions)
    assert [row["id"] for row in pruned] == [1, 2]
    assert all(t.startswith("bonito-gnome-2026") for row in pruned for t in row["tags"])


def test_retention_keeps_a_version_that_also_carries_the_moving_tag():
    # The same digest on two nights: the oldest dated tag shares its version
    # with the moving tag, and ghcr.io deletes a version with all its tags.
    versions = [version(1, ["albacore-gnome-20261201", "albacore-gnome"], "1")]
    versions += [version(i, [f"albacore-gnome-2026120{i}"], str(i)) for i in range(2, 8)]
    pruned = retain.plan("albacore-gnome", 5, versions)
    assert [row["id"] for row in pruned] == [2]


def test_retention_deletes_the_cosign_referrers_of_a_pruned_version():
    versions = [version(i, [f"albacore-kde-2026120{i}"], str(i)) for i in range(1, 7)]
    versions.append(version(99, ["sha256-" + "1" * 64], "f"))
    versions.append(version(98, ["sha256-" + "1" * 64 + ".sig"], "e"))
    versions.append(version(97, ["sha256-" + "2" * 64], "d"))
    pruned = retain.plan("albacore-kde", 5, versions)
    assert sorted(row["id"] for row in pruned) == [1, 98, 99]


def test_retention_reads_every_page_and_refuses_keep_zero(tmp_path):
    pages = [[version(i, [f"x-y-2026120{i}"], str(i))] for i in range(1, 8)]
    (tmp_path / "v.json").write_text(json.dumps(pages))
    out = subprocess.run(
        [sys.executable, str(RETAIN), "x-y", "5", str(tmp_path / "v.json")],
        capture_output=True, text=True, check=True,
    )
    assert [json.loads(line)["id"] for line in out.stdout.splitlines()] == [1, 2]
    with pytest.raises(ValueError):
        retain.plan("x-y", 0, retain.flatten(pages))


def matrix(*args):
    out = subprocess.run([sys.executable, str(MATRIX), *args], capture_output=True, text=True, timeout=60, check=True)
    return {row["cell"] for row in json.loads(out.stdout)["include"]}


def test_two_nights_cover_every_amd64_supported_cell_and_each_night_the_grid():
    grid = matrix("--grid")
    night0, night1 = matrix("--nightly", "--day", "0"), matrix("--nightly", "--day", "1")
    assert grid <= night0 and grid <= night1
    # Hardware cells alternate: none runs on both nights.
    assert (night0 - grid).isdisjoint(night1 - grid)
    supported = json.loads(
        subprocess.run([sys.executable, str(MATRIX), "--supported"], capture_output=True, text=True, check=True).stdout
    )["include"]
    every = {row["cell"] for row in supported}
    # The workflow has no arm64 lane; those cells cannot be published.
    arm64_only = {"bonito:gnome-x13s", "bonito:gnome-asahi", "grouper:gnome-asahi"} & every
    assert night0 | night1 == every - arm64_only
    assert {"bonito:gnome-nvidia", "albacore:kde-hwe"} <= night0 | night1


def _workflow():
    return yaml.safe_load(WORKFLOW.read_text())


def test_the_schedule_runs_the_nightly_set_and_publishes():
    doc = _workflow()
    resolve = next(s for s in doc["jobs"]["resolve"]["steps"] if s.get("id") == "matrix")
    assert "github.event_name == 'schedule' && 'nightly'" in resolve["env"]["CELL_FILTER"]
    publish = doc["jobs"]["e2e"]["env"]["PUBLISH"]
    assert "github.event_name == 'schedule'" in publish
    # A pull request never publishes, a diagnosis medium never does.
    assert "github.event_name != 'pull_request'" in publish and "!inputs.live_kargs" in publish


def test_the_moving_tag_moves_after_the_signature_and_the_cold_verify():
    steps = _workflow()["jobs"]["e2e"]["steps"]
    run = next(s for s in steps if s.get("name") == "Publish the installer image by digest")["run"]
    move = run.index('"docker://$dest:$TAG"')
    assert run.index("cosign verify-attestation") < move
    assert run.index("cold pull digest drifted") < move
    assert "--preserve-digests" in run[run.rindex("\n", 0, move):move]
