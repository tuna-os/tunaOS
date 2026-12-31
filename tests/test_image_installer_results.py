"""The scheduled image-installer runs on the matrix board (tunaOS#5966).

Each cell of image-installer.yml uploads a result file per boot lane. The
board reads them, binds them to the promoted digest, and states next to the
composite count how many cells are proven installable. Nothing here moves the
composite.
"""

from __future__ import annotations

import importlib.util
import io
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import image_installer_results as iir  # noqa: E402


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gms = _load("gms_image_installer", SCRIPTS / "gen-matrix-status.py")
stages = _load("installer_e2e_stages", SCRIPTS / "installer-e2e/stages.py")

INDEX = "sha256:" + "1" * 64
OLD = "sha256:" + "2" * 64
CURRENT = "sha256:" + "3" * 64


def _files(cdrom=None, usb=None, exits=(0, 0)):
    """A cell's result files; each lane takes {stage id: status} overrides."""
    out = {"results.json": {"cell": "x:y", "boot": dict(zip(iir.LANES, exits))}}
    for lane, changed in zip(iir.LANES, (cdrom or {}, usb or {})):
        out[f"{lane}-stages.json"] = {"stages": [
            {"id": stage, "status": changed.get(stage, "pass"),
             **({"published": INDEX} if stage == "desktop-status" else {})}
            for stage in stages.stage_ids()
        ]}
    return out


def test_every_stage_of_the_installer_run_is_mapped():
    """Falsification: a stage added to stages.py and not to AXES fails here."""
    assert [s for ids in iir.AXES.values() for s in ids] == stages.stage_ids()


def test_a_clean_run_passes_every_axis_and_names_its_image():
    assert iir.score(_files()) == {
        "verdict": "pass",
        "axes": {"iso": "pass", "install": "pass", "lifecycle": "pass"},
        "failed": [], "published": INDEX,
    }


@pytest.mark.parametrize("status", ["unverified", "todo"])
def test_a_stage_nobody_verified_is_not_a_pass(status):
    """Falsification: counting everything but `fail` as a pass."""
    result = iir.score(_files(usb={"unlock": status}, exits=(0, 3)))
    assert (result["verdict"], result["axes"]["install"]) == ("untested", "untested")
    assert result["axes"]["iso"] == "pass"


def test_one_failing_lane_fails_the_cell():
    result = iir.score(_files(usb={"live-boot": "fail"}, exits=(0, 1)))
    assert result["verdict"] == "fail"
    assert result["failed"] == ["usb/live-boot"]


def test_a_rollback_failure_does_not_hide_the_install():
    result = iir.score(_files(usb={"switch-rollback": "fail"}, exits=(0, 1)))
    assert result["verdict"] == "pass"
    assert result["axes"]["lifecycle"] == "fail"


def test_a_lane_without_a_report_leaves_the_cell_untested():
    """One lane's pass does not speak for the other."""
    files = _files()
    del files["usb-stages.json"]
    assert iir.score(files)["verdict"] == "untested"


@pytest.mark.parametrize("code", [1, None])
def test_an_exit_code_no_stage_explains_withdraws_the_lane(code):
    """The lane broke outside its stages, or its exit code was never kept."""
    assert iir.score(_files(exits=(0, code)))["verdict"] == "untested"


def test_an_unknown_status_is_an_error():
    with pytest.raises(ValueError, match="unknown cdrom stage result"):
        iir.score(_files(cdrom={"install": "skipped"}))


def test_lanes_that_saw_two_images_name_none():
    files = _files()
    for stage in files["usb-stages.json"]["stages"]:
        if "published" in stage:
            stage["published"] = OLD
    assert iir.score(files)["published"] == ""


def test_only_the_result_files_are_read():
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("e2e/evidence/results.json", '{"boot": {}}')
        bundle.writestr("e2e/evidence/cdrom-stages.json", '{"stages": []}')
        bundle.writestr("e2e/serial-usb.log", "not json")
        bundle.writestr("comparison.json", "not json either")
    assert iir.read_result_files(archive) == {
        "results.json": {"boot": {}}, "cdrom-stages.json": {"stages": []}}


def _collect(monkeypatch, artifacts, fetch):
    monkeypatch.setattr(iir.time, "sleep", lambda _: None)
    runs = [{"databaseId": 2, "createdAt": "2026-12-22T14:00:00Z"},
            {"databaseId": 1, "createdAt": "2026-12-21T14:00:00Z"}]
    cells = {"image-installer-a-gnome": "a:gnome", "image-installer-b-kde": "b:kde"}
    return iir.collect(
        "o/r", cells, runs, lambda run: artifacts[run], lambda cell: ("reg", "o/x"),
        fetch=fetch, resolve=lambda registry, repository, digest: CURRENT)


def _artifact(number, tag, expired=False):
    return {"id": number, "name": f"image-installer-{tag}", "expired": expired}


def test_each_cell_takes_its_newest_run(monkeypatch):
    """A cancelled newest run keeps the previous result of a cell it missed."""
    found = _collect(monkeypatch, {
        2: [_artifact(20, "a-gnome"), _artifact(21, "a-gnome-recording")],
        1: [_artifact(10, "a-gnome"), _artifact(11, "b-kde")],
    }, lambda repo, number: _files())
    assert {c: (r["run_id"], r["date"]) for c, r in found.items()} == {
        "a:gnome": ("2", "2026-12-22"), "b:kde": ("1", "2026-12-21")}
    assert found["a:gnome"]["tested"] == {"amd64": CURRENT}


def test_an_unreadable_artifact_does_not_fall_back_to_an_older_result(monkeypatch):
    def fetch(repo, number):
        if number == 20:
            raise OSError("reset")
        return _files()

    found = _collect(monkeypatch, {
        2: [_artifact(20, "a-gnome")], 1: [_artifact(10, "a-gnome"), _artifact(11, "b-kde")],
    }, fetch)
    assert set(found) == {"b:kde"}


def test_nothing_readable_is_an_error_not_an_empty_board(monkeypatch):
    def fetch(repo, number):
        raise OSError("down")

    with pytest.raises(RuntimeError, match="no image-installer.yml artifact"):
        _collect(monkeypatch, {2: [_artifact(20, "a-gnome")], 1: []}, fetch)


def test_an_expired_artifact_is_no_result(monkeypatch):
    assert _collect(monkeypatch, {2: [_artifact(20, "a-gnome", expired=True)], 1: []},
                    lambda repo, number: _files()) == {}


def _result(digest, **changed):
    return {"verdict": "pass", "axes": {"iso": "pass", "install": "pass", "lifecycle": "pass"},
            "failed": [], "date": "2026-12-22", "run_id": "7",
            "tested": {"amd64": digest} if digest else None, **changed}


def _section(monkeypatch, results):
    monkeypatch.setattr(gms, "installer_grid", lambda config: ["albacore:gnome", "albacore:kde"])
    stage = {"albacore": {"promoted": {"gnome": {"amd64": CURRENT, "arm64": OLD},
                                       "kde": {"amd64": CURRENT}}}}
    return gms.image_installer_section(
        ["albacore:gnome", "albacore:kde", "albacore:base"],
        {"albacore": {"gnome", "kde"}}, stage, results)


def test_only_a_pass_on_the_published_image_is_installable(monkeypatch):
    """Falsification: counting raw passes calls the kde cell installable."""
    headline, lines, records = _section(monkeypatch, {
        "albacore:gnome": _result(CURRENT), "albacore:kde": _result(OLD)})
    assert headline[0].startswith("**1 of 2** cells with an installer test")
    assert "2 passed in their newest run" in headline[0]
    assert "The other 1 published cells" in headline[0]
    assert records["albacore:kde"]["downgrade_reason"] == "digest-mismatch"
    row = next(line for line in lines if line.startswith("| **albacore**"))
    assert f"[{gms.PASS}](" in row and f"[{gms.UNTESTED}](" in row


def test_a_pass_with_no_recorded_image_is_not_installable(monkeypatch):
    headline, _, records = _section(monkeypatch, {"albacore:gnome": _result(None)})
    assert headline[0].startswith("**0 of 2**")
    assert records["albacore:gnome"]["downgrade_reason"] == "digest-unknown"


def test_the_table_and_the_count_agree_without_a_promoted_digest(monkeypatch):
    """Promote recorded no digest for 11 cells on 2026-12-22. Falsification: a
    table that draws a pass the headline does not count."""
    monkeypatch.setattr(gms, "installer_grid", lambda config: ["albacore:gnome"])
    headline, lines, records = gms.image_installer_section(
        ["albacore:gnome"], {"albacore": {"gnome"}}, {}, {"albacore:gnome": _result(CURRENT)})
    assert records["albacore:gnome"]["digest_status"] == "promoted-digest-unavailable"
    assert headline[0].startswith("**0 of 1**")
    assert gms.PASS not in next(line for line in lines if line.startswith("| **albacore**"))


def test_a_failure_before_the_image_is_named_still_shows(monkeypatch):
    """hummingbird:gnome failed live boot in run 50838111534 on both lanes, so
    it recorded no digest. Falsification: reading that as "no result"."""
    failed = {"verdict": "fail", "failed": ["usb/live-boot"]}
    _, lines, _ = _section(monkeypatch, {
        "albacore:gnome": _result(None, **failed), "albacore:kde": _result(OLD, **failed)})
    row = next(line for line in lines if line.startswith("| **albacore**"))
    assert row.count(gms.FAIL) == 1 and row.count(gms.UNTESTED) == 1


def test_failures_and_dates_do_not_fail_the_pull_request_drift_check(monkeypatch):
    """Which cells fail, and when, is live state that a pull request cannot fix."""
    _, empty, _ = _section(monkeypatch, {})
    _, full, _ = _section(monkeypatch, {"albacore:gnome": _result(
        CURRENT, verdict="fail", failed=["usb/install"])})
    assert any(line.startswith("Image installer failures: ") for line in full)
    assert (
        gms.structural("\n".join([*empty, "## Next"])) == gms.structural("\n".join([*full, "## Next"])))


def test_a_sunday_result_outlives_six_runs_of_the_promoted_cells(monkeypatch):
    """Only the Sunday run covers a cell that is not promoted (#5855)."""
    config = gms.tunaos_config.load()
    matrix = _load("installer_e2e_matrix", SCRIPTS / "installer-e2e/matrix.py")
    rows = matrix.load_policy().cells(config, promoted_only=False)
    weekly = next(c["cell"] for c in rows if matrix.is_grid_cell(c) and not c["promoted"]
                  and c["cell"].split(":")[0] in config["variants"])
    nightly = next(c["cell"] for c in rows if matrix.is_grid_cell(c) and c["promoted"]
                   and c["cell"].split(":")[0] in config["variants"])
    # Runs 1 (Sunday, the grid) to 7 (the Saturday after it), newest first.
    runs = [{"databaseId": n, "createdAt": f"2027-01-{n + 2:02d}T06:23:00Z"} for n in range(7, 0, -1)]

    def gh(*args):
        if args[:2] == ("run", "list"):
            return runs[:int(args[args.index("--limit") + 1])]
        run = int(args[-1].split("/runs/")[1].split("/")[0])
        cells = [nightly, weekly] if run == 1 else [nightly]
        return [{"artifacts": [_artifact(run * 10 + i, cell.replace(":", "-"))
                               for i, cell in enumerate(cells)]}]

    collect = iir.collect
    monkeypatch.setattr(gms, "gh_json_required", gh)
    monkeypatch.setattr(gms, "registry_and_namespace", lambda: ("reg", "o"))
    monkeypatch.setattr(gms.image_installer_results, "collect", lambda *args: collect(
        *args, fetch=lambda repo, number: _files(), resolve=lambda *_: CURRENT))
    found = gms.image_installer_results_by_cell()
    assert found[weekly]["run_id"] == "1"
    assert found[nightly]["run_id"] == "7"


def test_the_grid_is_the_one_the_sunday_run_tests():
    """Falsification: a selection rule changed in matrix.py alone."""
    matrix = _load("installer_e2e_matrix", SCRIPTS / "installer-e2e/matrix.py")
    config = gms.tunaos_config.load()
    expected = [c["cell"] for c in matrix.load_policy().cells(config, promoted_only=False)
                if matrix.is_grid_cell(c)]
    assert gms.installer_grid(config) == expected


def test_a_snapshot_with_a_wrong_installable_count_is_rejected():
    """The board states the count twice; both must match the sealed cells.

    Falsification: dropping the image_installer check from validate_snapshot.
    """
    snapshot = _load("snapshot_fixture", ROOT / (
        "tests/regressions/test_issue_3813_matrix_board_and_provenance_are_one_snapshot.py"))
    document, payload = snapshot.pair()
    payload["cells"]["test:gnome"]["image_installer"] = {
        "verdict": "pass", "digest_status": "digest-mismatch", "downgrade_reason": "digest-mismatch",
        "tested_digest": {"amd64": OLD}, "promoted_digest": {"amd64": CURRENT}}
    headline = ("**{0} of 1** cells with an installer test are proven installable at their "
                "published image; 1 passed in their newest run.\n")
    section = ("**{0} of 1** cells proven installable at their published image. "
               "In the newest run of each cell, 1 installed and 1 switched and rolled back.\n")

    def check(first, second):
        board = document.replace("## LUKS E2E", headline.format(first) + section.format(second) + "## LUKS E2E")
        payload["snapshot"] = snapshot.snapshot_identity(board, payload)
        snapshot.validate_snapshot(board, payload)

    check(0, 0)
    for counts in ((1, 0), (0, 1)):
        with pytest.raises(ValueError, match="image_installer headline"):
            check(*counts)
