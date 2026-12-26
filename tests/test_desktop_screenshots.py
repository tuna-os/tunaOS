"""Which nightly pictures the weekly desktop screenshots may publish."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import desktop_screenshots as ds

W, H = ds.run_e2e.SCREEN_W, ds.run_e2e.SCREEN_H
DESKTOP = b"".join(bytes((x % 251, y % 241, 90)) for y in range(H) for x in range(W))
BLACK = bytes(W * H * 3)
# `loginctl list-sessions` rows of run 50838111534.
USER = " 45  1000 tester      seat0 3496 user          tty2 no -"
OHIO_GREETER = "c44 60579 gdm-greeter seat0 4964 greeter       tty1 no -"
SETUP_BEHIND = "c1  974 gnome-initial-setup seat0 2227 greeter       tty1 no -"


@pytest.fixture(autouse=True)
def raw_pictures(monkeypatch):
    """A fixture picture is its raw pixels, so no test needs ffmpeg."""
    monkeypatch.setattr(ds.ocr_fallback, "raw_rgb", lambda path: Path(path).read_bytes())


def _artifact(status="pass", guest=USER, **extra):
    """An artifact zip; extra maps a lane to its desktop stage status."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as bundle:
        for lane in ds.results.LANES:
            stages = [{"id": "desktop-status", "status": extra.get(lane, status), "guest": guest,
                       "published": "sha256:1"}]
            bundle.writestr(f"e2e/evidence/{lane}-stages.json", json.dumps({"stages": stages}))
            bundle.writestr(f"e2e/screenshots/{lane}-6-desktop-status.png", lane)
            bundle.writestr(f"e2e/screenshots/{lane}-4-unlock.png", "a recovery key")
    out.seek(0)
    return out


def _judge(texts=("", ""), pixels=DESKTOP, guest=USER):
    texts = iter(texts)
    return ds.judge({lane: ({"guest": guest}, pixels) for lane in ds.results.LANES},
                    text_of=lambda _: next(texts))


# ── one picture ───────────────────────────────────────────────────────────

def test_only_the_desktop_picture_of_a_passed_lane_is_read():
    assert {lane: png for lane, (_, png) in ds.desktop_files(_artifact(usb="fail")).items()} == {
        "cdrom": b"cdrom"}
    assert ds.desktop_files(_artifact("unverified")) == {}


def test_the_picture_without_first_run_windows_is_preferred():
    out = io.BytesIO(_artifact(usb="fail").getvalue())
    with zipfile.ZipFile(out, "a") as bundle:
        for lane in ds.results.LANES:
            bundle.writestr(f"e2e/screenshots/{lane}-6-desktop.png", f"closed {lane}")
    # The failed lane gives no picture, whichever file it has.
    assert {lane: png for lane, (_, png) in ds.desktop_files(out).items()} == {"cdrom": b"closed cdrom"}


def test_a_good_desktop_is_taken():
    got = _judge()
    assert (got["lane"], got["first_run_window"], got["png"]) == ("cdrom", False, DESKTOP)


@pytest.mark.parametrize("change,why", [
    ({"pixels": BLACK}, "blank"),
    ({"pixels": DESKTOP[: W * 3 * 100]}, "full screen"),
    ({"texts": ("Save your Recovery Key",) * 2}, "recovery key"),
    ({"texts": ("-".join(["cbdefghi"] * 8),) * 2}, "recovery key"),
    ({"texts": ("Tester Not listed?",) * 2}, "login screen"),
    ({"guest": f"{USER}\n{OHIO_GREETER}"}, "login screen"),
])
def test_a_picture_that_is_no_desktop_is_refused(change, why):
    assert why in _judge(**change)["refused"]


def test_a_picture_that_cannot_be_decoded_is_refused(monkeypatch):
    def broken(_):
        raise subprocess.CalledProcessError(1, "ffmpeg")
    monkeypatch.setattr(ds.ocr_fallback, "raw_rgb", broken)
    assert "cannot be read" in _judge()["refused"]


def test_the_first_boot_setup_session_behind_a_desktop_is_no_login_screen():
    assert "refused" not in _judge(guest=f"{SETUP_BEHIND}\n{USER}")


def test_the_lane_without_a_first_run_window_wins():
    assert _judge(("Welcome Center", ""))["lane"] == "usb"
    both = _judge(("Take Tour", "Accessibility setup"))
    assert (both["lane"], both["first_run_window"]) == ("cdrom", True)
    assert _judge(("Take Tour", "Recovery key"))["lane"] == "cdrom"


# ── across nights ─────────────────────────────────────────────────────────

CLEAN, COVERED = ({"png": b"x", "lane": "cdrom", "image": "", "first_run_window": covered}
                  for covered in (False, True))
BAD = {"refused": "the picture is blank"}


def _select(nights, published=None):
    """nights: newest first, {tag: verdict}. Returns select()'s result and the runs listed."""
    runs = [{"id": n, "created_at": f"2026-12-{20 - n:02d}T06:00:00Z"} for n in range(len(nights))]
    listed = []

    def artifacts_of(run_id):
        listed.append(run_id)
        return [{"id": (run_id, tag), "name": f"image-installer-{tag}", "expired": verdict == "expired"}
                for tag, verdict in nights[run_id].items()]

    cells = {"a-gnome": "a:gnome", "b-kde": "b:kde"}
    chosen, kept = ds.select(cells, runs, artifacts_of, lambda i: nights[i[0]][i[1]], published or {})
    return {tag: c["run_id"] for tag, c in chosen.items()}, kept, listed


def test_a_failed_cell_takes_an_older_night_and_the_others_do_not():
    chosen, kept, listed = _select([{"a-gnome": CLEAN, "b-kde": BAD}, {"a-gnome": CLEAN, "b-kde": CLEAN}])
    assert (chosen, kept, listed) == ({"a-gnome": 0, "b-kde": 1}, {}, [0, 1])


def test_a_cell_with_no_usable_picture_is_named_and_stops_nothing():
    chosen, kept, _ = _select([{"a-gnome": CLEAN, "b-kde": BAD, "c-new": CLEAN}])
    assert chosen == {"a-gnome": 0}
    assert kept == {"b-kde": "the picture is blank"}


def test_an_unreadable_artifact_is_no_picture():
    assert _select([{"a-gnome": None}])[1]["a-gnome"] == "the artifact could not be read"


def test_a_cancelled_night_without_artifacts_is_skipped_and_not_counted():
    empty = [{}, {"a-gnome": "expired"}, {}]
    assert _select([*empty, {"a-gnome": CLEAN, "b-kde": CLEAN}])[0] == {"a-gnome": 3, "b-kde": 3}


def test_the_look_back_is_bounded():
    chosen, _, listed = _select([{"a-gnome": BAD}] * ds.NIGHTS + [{"a-gnome": CLEAN}])
    assert chosen == {} and len(listed) == ds.NIGHTS


def test_an_older_picture_never_replaces_a_newer_one():
    published = {"a-gnome": {"taken": "2026-12-20T06:00:00Z", "first_run_window": False}}
    chosen, kept, _ = _select([{"a-gnome": BAD, "b-kde": CLEAN}, {"a-gnome": CLEAN}], published)
    assert chosen == {"b-kde": 0} and "a-gnome" in kept


def test_a_first_run_window_never_replaces_a_clear_desktop():
    old = {"taken": "2026-12-01T06:00:00Z"}
    nights = [{"a-gnome": COVERED, "b-kde": COVERED}]
    chosen, kept, _ = _select(nights, {"a-gnome": {**old, "first_run_window": False},
                                       "b-kde": {**old, "first_run_window": True}})
    assert chosen == {"b-kde": 0} and "first-run window" in kept["a-gnome"]


def test_an_older_night_without_the_window_wins():
    assert _select([{"a-gnome": COVERED}, {"a-gnome": CLEAN}])[0] == {"a-gnome": 1}


def test_the_record_keeps_the_entry_of_a_picture_that_stays():
    old = {"cell": "b:kde", "taken": "2026-11-01T06:00:00Z", "run_id": 1}
    chosen = {"a-gnome": {**CLEAN, "taken": "2026-12-20T06:00:00Z", "run_id": 9}}
    record = ds.new_record({"a-gnome": "a:gnome"}, chosen, {"b-kde": old})["pictures"]
    assert record["b-kde"] == old
    assert record["a-gnome"]["run_id"] == 9 and "png" not in record["a-gnome"]


# ── the command ───────────────────────────────────────────────────────────

def _main(monkeypatch, tmp_path, verdict):
    monkeypatch.setattr(ds.ocr_fallback, "ocr_available", lambda: True)
    monkeypatch.setattr(ds, "grid_cells", lambda: {"a-gnome": "a:gnome"})
    monkeypatch.setattr(ds, "published_record", lambda repo: {})
    monkeypatch.setattr(ds.results, "open_artifact", lambda repo, artifact: io.BytesIO())
    monkeypatch.setattr(ds, "desktop_files", lambda archive: {})
    monkeypatch.setattr(ds, "judge", lambda files: verdict)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.setattr(ds, "gh_json", lambda path: (
        {"total_count": 1, "artifacts": [{"id": 5, "name": "image-installer-a-gnome", "expired": False}]}
        if "artifacts" in path else
        {"workflow_runs": [{"id": 3, "created_at": "2026-12-20T06:00:00Z"}]}))
    return ds.main(["select", "--repo", "o/r", "--out", str(tmp_path / "out")])


def test_a_run_writes_the_pictures_and_the_record(monkeypatch, tmp_path):
    assert _main(monkeypatch, tmp_path, CLEAN) == 0
    assert (tmp_path / "out/a-gnome.png").read_bytes() == b"x"
    assert json.loads((tmp_path / "out" / ds.RECORD).read_text())["pictures"]["a-gnome"]["run_id"] == 3


def test_a_run_that_updates_nothing_fails(monkeypatch, tmp_path, capsys):
    assert _main(monkeypatch, tmp_path, BAD) == 1
    assert "::error::" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_without_ocr_nothing_is_published(monkeypatch, tmp_path):
    monkeypatch.setattr(ds.ocr_fallback, "ocr_available", lambda: False)
    assert ds.main(["select", "--repo", "o/r", "--out", str(tmp_path)]) == 1


@pytest.mark.parametrize("returncode,stdout,stderr,expected", [
    (1, "", "release not found", {}),
    (0, "a-latest.png\n", "", {}),
    (1, "", "HTTP 502", None),
])
def test_only_a_missing_record_counts_as_no_record(monkeypatch, returncode, stdout, stderr, expected):
    """Falsification: treating an API error as an empty record."""
    monkeypatch.setattr(ds.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(
        a, returncode, stdout, stderr))
    if expected is None:
        with pytest.raises(RuntimeError):
            ds.published_record("o/r")
    else:
        assert ds.published_record("o/r") == expected


def test_coverage_is_the_nightly_grid():
    cells = ds.grid_cells()
    assert cells["yellowfin-gnome"] == "yellowfin:gnome"
    assert cells["bonito-rawhide-kde"] == "bonito-rawhide:kde"
