"""Receipts of passing strict runs reach tunaos.toml without a person (#5971)."""

from __future__ import annotations

import datetime
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import receipt_freshness  # noqa: E402
from lib import qualification_receipt, tunaos_config  # noqa: E402

spec = importlib.util.spec_from_file_location(
    "import_qualification_receipts", ROOT / "scripts/import-qualification-receipts.py")
importer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(importer)
collector = importer.collector


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """Copies of tunaos.toml and the receipts, and a producer with settable runs."""
    toml = tmp_path / "tunaos.toml"
    shutil.copy(ROOT / "tunaos.toml", toml)
    receipts = tmp_path / "receipts"
    shutil.copytree(ROOT / "iso-qualification/receipts", receipts)
    state = {"runs": [], "artifacts": {}, "collect": None}
    monkeypatch.setattr(importer, "gh", lambda *a, **k: json.dumps({"workflow_runs": state["runs"]}))
    monkeypatch.setattr(collector, "list_artifacts", lambda run: state["artifacts"][run])
    monkeypatch.setattr(importer, "now", lambda: NOW)
    # Admission of the bytes is the collector's and the policy's job, tested there.
    monkeypatch.setattr(collector, "collect", lambda run, slug, directory: state["collect"](run, slug, directory))
    monkeypatch.setattr(importer.nvidia_sync, "validate_updated_toml", lambda *a: None)
    monkeypatch.setattr(sys, "argv", ["import", "--toml", str(toml), "--receipts-dir", str(receipts)])
    return toml, receipts, state


def add_run(state, run_id, slug="skipjack-gnome", day=20, iso=True):
    state["runs"].append({"id": run_id, "created_at": f"2026-12-{day}T00:00:00Z"})
    names = [f"qualification-receipt-{slug}-run{run_id}-a1"] + ([f"iso-{slug}-run{run_id}-a1"] if iso else [])
    state["artifacts"][run_id] = [{"name": name, "expired": False} for name in names]


def passing(variant="skipjack", flavor="gnome", day="2026-12-20"):
    def collect(run_id, slug, directory):
        receipt = {"target": {"variant": variant, "flavor": flavor}, "qualifiedAt": f"{day}T00:00:00Z",
                   "producer": {"repository": collector.REPOSITORY, "runId": run_id, "runAttempt": 1}}
        data = json.dumps(receipt).encode()
        evidence = qualification_receipt.digest(data)
        qualification_receipt.path_for(evidence, directory).write_bytes(data)
        return receipt, evidence
    return collect


def entry(toml, variant="skipjack", flavor="gnome"):
    targets = tunaos_config.parse(toml.read_bytes(), toml)["iso_delivery"]["cutover_targets"]
    return next(t for t in targets if (t["variant"], t["flavor"]) == (variant, flavor))


def test_a_new_receipt_updates_its_entry_and_nothing_else(repo):
    toml, receipts, state = repo
    before = toml.read_text().splitlines()
    add_run(state, 1)
    state["collect"] = passing()
    assert importer.main() == 0
    changed = entry(toml)
    assert changed["qualified_at"] == "2026-12-20"
    assert qualification_receipt.path_for(changed["evidence"], receipts).is_file()
    after = toml.read_text().splitlines()
    assert len(after) == len(before) + 1  # our one comment line
    assert len(set(before) - set(after)) == 1  # the old entry


def test_the_comment_line_is_replaced_not_stacked(repo):
    toml, _, state = repo
    add_run(state, 1)
    state["collect"] = passing()
    importer.main()
    state["runs"].clear()
    add_run(state, 2, day=21)
    state["collect"] = passing(day="2026-12-21")
    importer.main()
    assert toml.read_text().count("# Entry below: receipt of") == 1
    assert f"{collector.REPOSITORY} run 2 attempt 1" in toml.read_text()


def test_a_committed_run_is_not_collected_again(repo):
    toml, _, state = repo
    add_run(state, 1)
    state["collect"] = passing()
    importer.main()
    text = toml.read_text()
    state["collect"] = lambda *a: pytest.fail("collected twice")
    assert importer.main() == 0
    assert toml.read_text() == text


def test_only_the_newest_run_of_a_target_counts(repo):
    _, _, state = repo
    add_run(state, 1, day=19)
    add_run(state, 2, day=20)
    assert importer.newest_runs({}, set("x")) == {"skipjack-gnome": 2}


def listed(monkeypatch, state):
    """Runs whose artifacts were listed: one API request each."""
    seen = []
    monkeypatch.setattr(collector, "list_artifacts", lambda run: seen.append(run) or state["artifacts"][run])
    return seen


def test_the_search_stops_when_every_target_has_its_run(repo, monkeypatch):
    _, _, state = repo
    for run_id, slug, day in ((1, "bonito-gnome", 19), (2, "skipjack-gnome", 20), (3, "bonito-gnome", 21)):
        add_run(state, run_id, slug, day)
    seen = listed(monkeypatch, state)
    assert importer.newest_runs({}, {"skipjack-gnome", "bonito-gnome"}) == {"bonito-gnome": 3, "skipjack-gnome": 2}
    assert seen == [3, 2]


def test_the_search_stops_at_the_artifact_retention(repo, monkeypatch):
    _, _, state = repo
    add_run(state, 1, day="07")
    add_run(state, 2, "bonito-gnome", day="09")
    seen = listed(monkeypatch, state)
    assert importer.newest_runs({}, {"skipjack-gnome", "bonito-gnome"}) == {"bonito-gnome": 2}
    assert seen == [2]


def test_the_import_runs_only_daily_or_by_hand():
    """Every sweep that ends starts this workflow too, many times a day."""
    yaml = pytest.importorskip("yaml")
    workflow = yaml.safe_load((ROOT / ".github/workflows/matrix-status.yml").read_text())

    def runs(event, branch="main"):
        condition = workflow["jobs"]["import-receipts"]["if"].replace("&&", "and").replace("||", "or")
        for name, value in (("github.event.repository.default_branch", "main"),
                            ("github.event_name", event), ("github.ref_name", branch)):
            condition = condition.replace(name, repr(value))
        return eval(condition, {"__builtins__": {}})

    # Every declared trigger, so that a new one has to be decided here.
    assert {event for event in workflow[True] if runs(event)} == {"schedule", "workflow_dispatch"}
    assert not runs("workflow_dispatch", "topic")


def test_an_older_receipt_never_replaces_a_newer_one(repo):
    toml, receipts, state = repo
    text, files = toml.read_text(), len(list(receipts.iterdir()))
    add_run(state, 1)
    state["collect"] = passing(day="2026-01-01")
    assert importer.main() == 0
    assert toml.read_text() == text
    assert len(list(receipts.iterdir())) == files


def test_a_target_without_an_entry_is_left_to_a_person(repo, capsys):
    toml, receipts, state = repo
    text, files = toml.read_text(), len(list(receipts.iterdir()))
    add_run(state, 1, "nemo-gnome")
    state["collect"] = passing("nemo")
    assert importer.main() == 0
    assert "a person has to add it" in capsys.readouterr().err
    assert (toml.read_text(), len(list(receipts.iterdir()))) == (text, files)


def test_a_refused_receipt_does_not_block_the_others(repo):
    toml, _, state = repo
    add_run(state, 1, "bonito-gnome")
    add_run(state, 2)

    def collect(run_id, slug, directory):
        if slug == "bonito-gnome":
            raise collector.CollectError("attestation does not verify")
        return passing()(run_id, slug, directory)

    old = entry(toml, "bonito")
    state["collect"] = collect
    assert importer.main() == 3
    assert entry(toml)["qualified_at"] == "2026-12-20"
    assert entry(toml, "bonito") == old


def test_a_receipt_whose_iso_is_gone_asks_for_a_new_run(repo, capsys):
    _, _, state = repo
    add_run(state, 1, iso=False)
    state["collect"] = lambda *a: pytest.fail("cannot be bound")
    assert importer.main() == 0
    assert "needs a new strict run" in capsys.readouterr().err


def test_a_rejected_result_changes_nothing(repo, monkeypatch):
    toml, receipts, state = repo
    text, files = toml.read_text(), len(list(receipts.iterdir()))

    def refuse(*_):
        raise importer.nvidia_sync._POLICY.PolicyError("no")

    monkeypatch.setattr(importer.nvidia_sync, "validate_updated_toml", refuse)
    add_run(state, 1)
    state["collect"] = passing()
    assert importer.main() == 1
    assert (toml.read_text(), len(list(receipts.iterdir()))) == (text, files)


# ── the board line ───────────────────────────────────────────────────────────

PIN, OLD = "a" * 64, "b" * 64
KDE = "c" * 64
NOW = datetime.datetime(2026, 12, 22, tzinfo=datetime.timezone.utc)
DOWNLOADS = {"bootc_installer_sha256": {"x86_64": PIN},
             "installer_image_digest": {"kde": {"x86_64": f"sha256:{KDE}"}}}


def stale(tmp_path, flavor, installer, tested, landed_days_ago):
    (tmp_path / "e.json").write_text(json.dumps(
        {"qualifiedAt": tested, "inputs": {"installer": f"sha256:{installer}"}}))
    landed = None if landed_days_ago is None else NOW - datetime.timedelta(days=landed_days_ago)
    return receipt_freshness.long_stale(
        [{"variant": "v", "flavor": flavor, "evidence": "sha256:e"},
         {"variant": "v", "flavor": f"{flavor}-nvidia", "inherits": flavor}],
        DOWNLOADS, tmp_path, lambda digest: landed, NOW)


@pytest.mark.parametrize("flavor,installer,tested,days,expected", [
    ("gnome-hwe", OLD, "2026-12-21T00:00:00Z", 5, ["v:gnome-hwe"]),  # tested late, old installer
    ("gnome", PIN, "2026-12-18T00:00:00Z", 5, []),
    ("gnome", OLD, "2026-11-01T00:00:00Z", 2, []),                   # still within the limit
    ("gnome", OLD, "2026-11-01T00:00:00Z", None, []),                # no history to say so
    ("kde", OLD, "2026-11-01T00:00:00Z", 5, ["v:kde"]),
    ("kde", OLD, "2026-12-21T00:00:00Z", 5, []),
])
def test_long_stale_targets(tmp_path, flavor, installer, tested, days, expected):
    assert stale(tmp_path, flavor, installer, tested, days) == expected


@pytest.mark.parametrize("cells", [[], ["v:gnome"]])
def test_the_pull_request_check_masks_the_line(cells):
    """It changes with time, which no pull request can answer for."""
    text = (ROOT / "scripts/gen-matrix-status.py").read_text()
    assert 'r"|Strict receipts"' in text
    assert receipt_freshness.board_line(cells).startswith("Strict receipts")


def test_the_landing_date_comes_from_history(tmp_path):
    def git(*args, date="2026-12-01T00:00:00+00:00"):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                        "-c", "commit.gpgsign=false", *args], check=True, capture_output=True,
                       env={"PATH": "/usr/bin:/bin", "GIT_COMMITTER_DATE": date, "GIT_AUTHOR_DATE": date})
    git("init", "-q")
    versions = tmp_path / "image-versions.yaml"
    for text, date in ((f"pin: {PIN}\n", "2026-12-01T00:00:00+00:00"),
                       (f"pin: {PIN}\nother: 1\n", "2026-12-09T00:00:00+00:00")):
        versions.write_text(text)
        git("add", ".")
        git("commit", "-qm", "x", date=date)
    assert receipt_freshness.pin_landed(PIN, tmp_path).day == 1
    assert receipt_freshness.pin_landed(OLD, tmp_path) is None
