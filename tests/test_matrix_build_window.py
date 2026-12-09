"""The board reads a variant's build runs as far back as a weekly flavor's week.

bonito builds hwe/nvidia once a week (Tuesday) and logs about four runs a day
(the nightly plus the hardware-overlay dispatches its Promote fires). On
2026-12-06 its Tuesday run, 46746003010, where base-nvidia and base-hwe
promoted, was the 15th run back, and build_stage_results() read only ten:
nine bonito weekly cells scored "builds: untested" for a week they had built.

Falsification: with main_runs(..., limit=10) back in build_stage_results,
test_a_weekly_cell_fifteen_runs_back_is_scored fails (checked).
"""

import importlib.util
import sys
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "gen-matrix-status.py"
_spec = importlib.util.spec_from_file_location("gen_matrix_status_window", SCRIPT)
gms = importlib.util.module_from_spec(_spec)
sys.modules["gen_matrix_status_window"] = gms
_spec.loader.exec_module(gms)


def _run_entry(i: int, day: str) -> dict:
    return {"databaseId": str(1000 - i), "conclusion": "success", "createdAt": f"{day}T12:00:00Z"}


def _views(runs, weekly_id):
    views = {}
    for r in runs:
        jobs = [
            {"name": "🎣-bonito / generate_matrix", "conclusion": "success"},
            {"name": "🎣-bonito / gnome / Gate", "conclusion": "success"},
            {"name": "🎣-bonito / gnome / Promote", "conclusion": "success"},
        ]
        if r["databaseId"] == weekly_id:
            jobs += [
                {"name": "🎣-bonito / base-nvidia / Gate", "conclusion": "success"},
                {"name": "🎣-bonito / base-nvidia / Promote", "conclusion": "success"},
            ]
        views[r["databaseId"]] = {"jobs": jobs}
    return views


def _score(runs, views):
    def gh_json(*args):
        if args[0] == "api":
            return {"workflow_runs": [{"id": int(runs[0]["databaseId"])}]}
        if args[:2] == ("run", "list"):
            limit = int(args[args.index("--limit") + 1])
            return runs[:limit]
        if args[:2] == ("run", "view"):
            return views[args[2]]
        raise AssertionError(args)

    with (
        mock.patch.object(gms, "_matrix", return_value={"bonito": {"gnome", "base-nvidia"}}),
        mock.patch.object(gms, "gh_json", gh_json),
    ):
        return gms.build_stage_results()["bonito"]


def test_a_weekly_cell_fifteen_runs_back_is_scored():
    # Four runs a day from Sunday Dec 6 back; Tuesday Dec 1 is the 15th+.
    days = ["2026-12-06"] * 3 + ["2026-12-05"] * 4 + ["2026-12-04"] * 4 + ["2026-12-03"] * 4 + ["2026-12-02"] * 2 + ["2026-12-01"]
    runs = [_run_entry(i, d) for i, d in enumerate(days)]
    weekly = runs[-1]["databaseId"]
    got = _score(runs, _views(runs, weekly))
    assert got["cell_run"]["base-nvidia"] == ("2026-12-01", weekly)
    assert got["cell_run"]["gnome"][1] == runs[0]["databaseId"]


def test_runs_older_than_the_weekly_window_are_not_read():
    runs = [_run_entry(0, "2026-12-06"), _run_entry(1, "2026-11-20")]
    views = _views(runs, runs[1]["databaseId"])
    read = []
    original = views.__getitem__

    class Views(dict):
        def __getitem__(self, key):
            read.append(key)
            return original(key)

    got = _score(runs, Views(views))
    assert "base-nvidia" not in got["cell_run"]
    assert runs[1]["databaseId"] not in read


def test_the_window_is_measured_from_the_newest_run():
    runs = [_run_entry(0, "2026-09-24"), _run_entry(1, "2026-09-18")]
    assert gms.within_build_window(runs) == runs
    old = _run_entry(2, "2026-09-10")
    assert gms.within_build_window(runs + [old]) == runs
