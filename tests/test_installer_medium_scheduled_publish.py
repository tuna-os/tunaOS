"""The Sunday installer run publishes only behind the owner's switch, and retention prunes only its own cell.

ADR 0018, amendment of 2026-12-17. Falsification: drop the switch from PUBLISH,
let the weekday run publish, or move the undated tag before the cold verify,
and a test here fails. The retention tests run `plan` on version lists: a
prefix match for the cell tag, a pruned moving tag, or a signature bundle left
behind each fail.
"""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/image-installer.yml"
RETAIN = ROOT / "installer-medium/publish/retain-tags.py"
SUNDAY = "23 6 * * 0"
WEEKDAYS = "23 6 * * 1-6"

_spec = importlib.util.spec_from_file_location("medium_retain_tags", RETAIN)
retain = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(retain)


def e2e_job():
    return yaml.safe_load(WORKFLOW.read_text())["jobs"]["e2e"]


def evaluate(expression, *, event="schedule", schedule="", switch="", aws="", branch="main", tunaos_ref="", publish=False):
    """Evaluate the GitHub expression subset of PUBLISH and runs-on."""
    values = {
        "github.event.repository.default_branch": "main",
        "github.event.schedule": schedule,
        "github.event_name": event,
        "github.ref_name": branch,
        "github.ref": f"refs/heads/{branch}",
        "github.run_id": "1",
        "vars.INSTALLER_MEDIUM_PUBLISH": switch,
        "vars.VM_TEST_RUNNER": aws,
        "inputs.tunaos_ref": tunaos_ref,
        "inputs.publish": publish,
    }
    text = " ".join(expression.strip().removeprefix("${{").removesuffix("}}").split())
    text = text.replace("fromJSON('[\"push\",\"schedule\"]')", "('push', 'schedule')")
    tokens = re.split(r"('[^']*')", text)
    for i in range(0, len(tokens), 2):
        part = re.sub(r"\b(?:github|inputs|vars)\.[\w.]+", lambda m: repr(values.get(m.group(), "")), tokens[i])
        part = part.replace("||", " or ").replace("&&", " and ")
        tokens[i] = re.sub(r"!(?!=)", " not ", part)
    names = {"contains": lambda items, item: item in items, "format": str.format}
    return eval("".join(tokens).strip(), {"__builtins__": {}}, names)  # noqa: S307


def test_a_scheduled_run_publishes_only_on_sunday_with_the_switch_on():
    publish = e2e_job()["env"]["PUBLISH"]
    assert evaluate(publish, schedule=SUNDAY, switch="true")
    assert not evaluate(publish, schedule=SUNDAY)
    assert not evaluate(publish, schedule=SUNDAY, switch="false")
    assert not evaluate(publish, schedule=WEEKDAYS, switch="true")
    assert not evaluate(publish, schedule=SUNDAY, switch="true", branch="trial")
    # A called run reads the event of its caller, so a sibling's own cron stays a test.
    assert not evaluate(publish, schedule=SUNDAY, switch="true", tunaos_ref="a" * 40)


def test_the_switch_does_not_make_any_other_event_publish():
    publish = e2e_job()["env"]["PUBLISH"]
    for event in ("push", "pull_request", "workflow_dispatch"):
        assert not evaluate(publish, event=event, switch="true"), event
    assert evaluate(publish, event="workflow_dispatch", publish=True)


def test_a_run_that_publishes_never_uses_the_aws_pool():
    job = e2e_job()
    for schedule in (SUNDAY, WEEKDAYS):
        for switch in ("", "true"):
            runner = evaluate(job["runs-on"], schedule=schedule, switch=switch, aws="runs-on")
            publishes = evaluate(job["env"]["PUBLISH"], schedule=schedule, switch=switch, aws="runs-on")
            assert runner.startswith("ubuntu-") == bool(publishes), (schedule, switch, runner)


def test_the_undated_tag_moves_after_the_signature_and_the_cold_verify():
    step = next(s for s in e2e_job()["steps"] if s.get("name") == "Publish the installer image by digest")
    run = step["run"]
    move = run.index('"docker://$dest:$TAG"')
    for earlier in ("cosign verify ", "cosign verify-attestation ", "cold pull digest drifted"):
        assert run.index(earlier) < move, earlier


def version(vid, tags, name=None):
    return {"id": vid, "name": f"sha256:{name or vid}", "metadata": {"container": {"tags": tags}}}


def no_index(_digest):
    raise AssertionError("no signature index expected")


def ids(rows):
    return [row["id"] for row in rows]


def test_retention_keeps_the_newest_and_never_touches_another_cell():
    versions = [version(i, [f"bonito-gnome-2026120{i}"]) for i in range(1, 8)]
    versions += [version(10 + i, [f"bonito-gnome-nvidia-2026120{i}"]) for i in range(1, 8)]
    assert ids(retain.plan("bonito-gnome", 5, versions, no_index)) == [1, 2]
    assert retain.plan("bonito-gnome", 7, versions, no_index) == []


def test_retention_keeps_a_version_that_also_carries_the_moving_tag():
    versions = [version(1, ["albacore-gnome-20261201", "albacore-gnome"])]
    versions += [version(i, [f"albacore-gnome-2026120{i}"]) for i in range(2, 8)]
    assert ids(retain.plan("albacore-gnome", 5, versions, no_index)) == [2]


def signed(vid):
    """A medium, its index and its two untagged bundles, as cosign v3 leaves them on ghcr.io."""
    return [
        version(vid, [f"albacore-kde-2026120{vid}"]),
        version(vid * 100, [f"sha256-{vid}"]),
        version(vid * 100 + 1, []),
        version(vid * 100 + 2, []),
    ]


def read_signed(digest):
    index = int(digest.removeprefix("sha256:"))
    return {"manifests": [{"digest": f"sha256:{index + 1}"}, {"digest": f"sha256:{index + 2}"}]}


def test_retention_deletes_the_signature_bundles_of_a_pruned_medium_only():
    versions = [v for vid in range(1, 7) for v in signed(vid)]
    assert ids(retain.plan("albacore-kde", 5, versions, read_signed)) == [101, 102, 100, 1]


def test_a_later_run_finishes_an_interrupted_cleanup():
    versions = [v for vid in range(1, 7) for v in signed(vid)]
    order = ids(retain.plan("albacore-kde", 5, versions, read_signed))
    for done in range(1, len(order)):
        left = [v for v in versions if v["id"] not in order[:done]]
        assert ids(retain.plan("albacore-kde", 5, left, read_signed)) == order[done:]


def test_retention_keeps_a_medium_whose_signature_index_it_cannot_read():
    def unreadable(_digest):
        raise subprocess.CalledProcessError(1, "skopeo")

    versions = [v for vid in range(1, 7) for v in signed(vid)]
    assert retain.plan("albacore-kde", 5, versions, unreadable) == []


def test_retention_reads_every_page_and_refuses_keep_zero(tmp_path):
    pages = [[version(i, [f"x-y-2026120{i}"])] for i in range(1, 8)]
    (tmp_path / "v.json").write_text(json.dumps(pages))
    out = subprocess.run(
        [sys.executable, str(RETAIN), "ghcr.io/o/installer", "x-y", "5", str(tmp_path / "v.json")],
        capture_output=True, text=True, check=True,
    )
    assert ids(map(json.loads, out.stdout.splitlines())) == [1, 2]
    with pytest.raises(ValueError):
        retain.plan("x-y", 0, retain.flatten(pages), no_index)
