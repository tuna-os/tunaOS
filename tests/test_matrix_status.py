#!/usr/bin/env python3
"""Unit tests for the structural comparison in scripts/gen-matrix-status.py.

docs/MATRIX-STATUS.md is generated from live Actions data, so its cells, tallies
and provenance rows move whenever any run in the repo completes. The
pull_request drift gate used to compare bytes, which meant a LUKS run landing
mid-review failed the PR for something the PR neither caused nor could fix.
`--check-structure` masks that live content instead. These tests pin both halves
of that contract: live churn is ignored, and the things a PR really can break
(hand-edits inside the generated block, cells build-config stops scheduling) are
still caught.
"""

import contextlib
import importlib.util
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "gen-matrix-status.py"

_spec = importlib.util.spec_from_file_location("gen_matrix_status", SCRIPT)
gms = importlib.util.module_from_spec(_spec)
sys.modules["gen_matrix_status"] = gms
_spec.loader.exec_module(gms)


BLOCK = """\
<!-- BEGIN GENERATED — scripts/gen-matrix-status.py -->

## LUKS E2E

**10 of 54** cells green (12 tested, 42 never tested).

| Variant | gnome | kde | cosmic | niri | xfce |
|---|:--:|:--:|:--:|:--:|:--:|
| **guppy** | ⬜ | ⬜ | — | — | ❌ |
| **marlin** | ✅ | ⬜ | ⬜ | ⬜ | ⬜ |

Newest result 2026-08-06, oldest still-authoritative result 2026-08-05.

## Live overlay

**41** tags published.

Missing for 6 non-NVIDIA, non-HWE ISO cell(s): `gurnard-pantheon`, `hummingbird-base`

## Provenance

| Date | Run | Cells |
|---|---|---|
| 2026-08-06 | [31059184838](https://github.com/tuna-os/tunaOS/actions/runs/31059184838) | 1 |

<!-- END GENERATED -->"""


def normalized(block, other=None):
    """Mirror what --check-structure does, including the shared-row pairing."""
    if other is None:
        return gms.structural(block)
    shared = gms.table_rows(block) & gms.table_rows(other)
    return gms.structural(block, shared)


class LiveChurnIsIgnored(unittest.TestCase):
    def assertSameStructure(self, other):
        self.assertEqual(normalized(BLOCK, other), normalized(other, BLOCK))

    def test_cell_results_flipping(self):
        self.assertSameStructure(
            BLOCK.replace("| **marlin** | ✅ | ⬜", "| **marlin** | ❌ | ✅")
        )

    def test_tally_moving(self):
        self.assertSameStructure(
            BLOCK.replace("**10 of 54** cells green (12 tested, 42 never tested).",
                          "**3 of 54** cells green (41 tested, 13 never tested).")
        )

    def test_provenance_rows_churning(self):
        churned = BLOCK.replace(
            "| 2026-08-06 | [31059184838](https://github.com/tuna-os/tunaOS/"
            "actions/runs/31059184838) | 1 |",
            "| 2026-08-06 | [31092676972](https://github.com/tuna-os/tunaOS/"
            "actions/runs/31092676972) | 4 |\n"
            "| 2026-07-31 | [30601507789](https://github.com/tuna-os/tunaOS/"
            "actions/runs/30601507789) | 5 |",
        )
        self.assertSameStructure(churned)

    def test_data_freshness_line_moving(self):
        self.assertSameStructure(
            BLOCK.replace("Newest result 2026-08-06, oldest still-authoritative "
                          "result 2026-08-05.",
                          "Newest result 2026-08-07, oldest still-authoritative "
                          "result 2026-08-06.")
        )


    def test_overlay_inventory_changing(self):
        published = BLOCK.replace("**41** tags published.", "**43** tags published.")
        published = published.replace(
            "Missing for 6 non-NVIDIA, non-HWE ISO cell(s): "
            "`gurnard-pantheon`, `hummingbird-base`",
            "Every non-NVIDIA, non-HWE ISO cell has an overlay.",
        )
        self.assertSameStructure(published)

    def test_row_that_only_a_run_created(self):
        # variants_in_scope() adds a row for any variant a run touched, so rows
        # for variants the matrix does not schedule appear and vanish with the
        # run window alone.
        with_row = BLOCK.replace(
            "| **marlin** |",
            "| **gurnard** | — | — | — | — | — |\n| **marlin** |",
        )
        self.assertSameStructure(with_row)


class RealDriftIsCaught(unittest.TestCase):
    def assertDrifted(self, other):
        self.assertNotEqual(normalized(BLOCK, other), normalized(other, BLOCK))

    def test_hand_edited_narrative(self):
        self.assertDrifted(BLOCK.replace("## LUKS E2E", "## LUKS E2E (all green)"))

    def test_section_deleted(self):
        self.assertDrifted(BLOCK.replace("## Live overlay\n\n**41** tags "
                                         "published.\n\n", ""))

    def test_cell_stops_being_scheduled(self):
        # NA is structure, not live state: it means build-config schedules
        # nothing for that cell, so — flipping to a result must still fail.
        self.assertDrifted(
            BLOCK.replace("| **guppy** | ⬜ | ⬜ | — | — | ❌ |",
                          "| **guppy** | ⬜ | ⬜ | ⬜ | — | ❌ |")
        )

    def test_column_removed(self):
        self.assertDrifted(
            BLOCK.replace("| Variant | gnome | kde | cosmic | niri | xfce |",
                          "| Variant | gnome | kde | cosmic | niri |")
        )


class HistoricalCellsAreLiveChurn(unittest.TestCase):
    SECTIONS = (
        "## Silent omissions", "## Package parity", "## LUKS E2E",
        "## Desktop Contract Sweep", "## Bootc Lifecycle", "## Installer smoke",
    )

    def normalize(self, section, row, matrix):
        with (
            patch.object(gms, "_matrix", return_value=matrix),
            patch.object(gms, "luks_matrix", return_value=matrix),
            patch.object(gms, "iso_matrix", return_value=matrix),
        ):
            return gms.structural(section + "\n" + row)

    def test_unscheduled_history_can_appear_and_expire(self):
        # The Oct 18 PR #3317 gate failed when old niri jobs entered the LUKS
        # window and removed desktop results left the lifecycle window.
        empty = "| **flounder** | — | ⬜ | — | — | ⬜ |"
        matrix = {"flounder": {"kde", "xfce"}}
        for section in self.SECTIONS:
            for verdict in (gms.PASS, gms.FAIL):
                with self.subTest(section=section, verdict=verdict):
                    history = empty.replace("| — | ⬜ |", f"| {verdict} | ⬜ |", 1)
                    self.assertEqual(self.normalize(section, empty, matrix),
                                     self.normalize(section, history, matrix))

    def test_unknown_variant_history_is_not_current_coverage(self):
        empty = "| **retired** | — | — | — | — | — |"
        history = "| **retired** | ❌ | ✅ | — | — | — |"
        self.assertEqual(self.normalize("## LUKS E2E", empty, {}),
                         self.normalize("## LUKS E2E", history, {}))
        results = {"LUKS retired:gnome": ("failure", "2026-08-01", "123")}
        before = dict(results)
        self.assertIn("❌", "\n".join(gms.desktop_table({}, results, lambda v, d: f"LUKS {v}:{d}")))
        self.assertEqual(gms.tally({}, results, lambda v, d: f"LUKS {v}:{d}"), (0, 0, 0))
        self.assertEqual(results, before)

    def test_newly_scheduled_cell_still_requires_doc_update(self):
        absent = "| **flounder** | — | ⬜ | — | — | ⬜ |"
        matrix = {"flounder": {"gnome", "kde", "xfce"}}
        for section in self.SECTIONS:
            for glyph in (gms.PASS, gms.FAIL, gms.UNTESTED):
                with self.subTest(section=section, glyph=glyph):
                    scheduled = absent.replace("| — | ⬜ |", f"| {glyph} | ⬜ |", 1)
                    self.assertNotEqual(self.normalize(section, absent, matrix),
                                        self.normalize(section, scheduled, matrix))

    def test_unscheduled_untested_cell_is_still_drift(self):
        absent = "| **flounder** | — | ⬜ | — | — | ⬜ |"
        old_schedule = absent.replace("| — | ⬜ |", "| ⬜ | ⬜ |", 1)
        matrix = {"flounder": {"kde", "xfce"}}
        self.assertNotEqual(self.normalize("## LUKS E2E", absent, matrix),
                            self.normalize("## LUKS E2E", old_schedule, matrix))

    def test_composite_is_not_a_historical_table(self):
        absent = "| **retired** | — | — | — | — | — |"
        result = absent.replace("| — |", "| ✅ |", 1)
        self.assertNotEqual(self.normalize("## Composite green — the bar", absent, {}),
                            self.normalize("## Composite green — the bar", result, {}))

    def test_each_table_uses_its_own_schedule(self):
        row = "| **sample** | ✅ | ✅ | ✅ | ✅ | ✅ |"
        with (
            patch.object(gms, "_matrix", return_value={"sample": {"gnome"}}),
            patch.object(gms, "luks_matrix", return_value={"sample": {"xfce"}}),
            patch.object(gms, "iso_matrix", return_value={"sample": {"kde"}}),
        ):
            for section in self.SECTIONS:
                expected = {"## LUKS E2E": "xfce", "## Installer smoke": "kde"}.get(section, "gnome")
                cells = gms.structural(section + "\n" + row).splitlines()[1].split("|")[2:-1]
                self.assertEqual([c.strip() for c in cells],
                                 ["?" if d == expected else gms.NA for d in gms.DESKTOPS])

    def test_linked_historical_evidence_is_preserved(self):
        empty = "| **retired** | — | — | — | — | — |"
        linked = empty.replace("| — |", "| [✅](https://github.com/tuna-os/tunaOS/actions/runs/123#artifacts) |", 1)
        original = linked
        self.assertEqual(self.normalize("## LUKS E2E", empty, {}),
                         self.normalize("## LUKS E2E", linked, {}))
        self.assertEqual(linked, original)


class RunWindowCountsCompletedRuns(unittest.TestCase):
    """Queued and in-progress runs must not consume the window.

    They carry no results, so letting them occupy slots demoted cells a
    completed run had already asserted back to "never tested" — a status page
    quietly downgrading itself, which is what this document exists to prevent.
    """

    def test_in_flight_runs_do_not_shrink_coverage(self):
        completed = [
            {"databaseId": 100 + i, "createdAt": "2026-08-06T00:00:00Z",
             "status": "completed"}
            for i in range(gms.RUN_DEPTH)
        ]
        in_flight = [
            {"databaseId": 900 + i, "createdAt": "2026-08-06T12:00:00Z",
             "status": "in_progress"}
            for i in range(10)
        ]
        listed = in_flight + completed
        viewed = []

        def fake_gh_json(*args):
            if args[1] == "list":
                self.assertIn("--limit", args)
                limit = int(args[args.index("--limit") + 1])
                return listed[:limit]
            run_id = args[2]
            viewed.append(run_id)
            return {"jobs": [{"name": f"LUKS v{run_id}:gnome",
                              "conclusion": "success"}]}

        original = gms.gh_json
        gms.gh_json = fake_gh_json
        try:
            results = gms.latest_results("luks-e2e.yml", r"^LUKS ")
        finally:
            gms.gh_json = original

        self.assertEqual(len(viewed), gms.RUN_DEPTH)
        self.assertEqual(len(results), gms.RUN_DEPTH)
        self.assertTrue(all(int(r) < 900 for r in viewed))


class TruncationWarningTracksTheWindow(unittest.TestCase):
    """The "raise RUN_DEPTH" warning must key off the walk, not the fetch.

    RUN_DEPTH has been outgrown twice, and both times the only symptom was cells
    quietly reading ⬜ "never tested", so the warning is the thing that decides
    when to raise it. Now that the fetch is deliberately wider than the window
    (FETCH_DEPTH), the size of the fetched list says nothing about whether the
    walk was cut short — only hitting the RUN_DEPTH cap does.
    """

    def _walk(self, listed):
        def fake_gh_json(*args):
            if args[1] == "list":
                limit = int(args[args.index("--limit") + 1])
                return listed[:limit]
            run_id = args[2]
            return {"jobs": [{"name": f"LUKS v{run_id}:gnome",
                              "conclusion": "success"}]}

        original, err = gms.gh_json, io.StringIO()
        gms.gh_json = fake_gh_json
        try:
            with contextlib.redirect_stderr(err):
                gms.latest_results("luks-e2e.yml", r"^LUKS ")
        finally:
            gms.gh_json = original
        return err.getvalue()

    @staticmethod
    def _runs(count, status, first_id):
        return [
            {"databaseId": first_id + i, "createdAt": "2026-08-06T00:00:00Z",
             "status": status}
            for i in range(count)
        ]

    def test_warns_when_the_cap_cut_the_walk_short(self):
        # Every run contributes a cell no newer run had, so the deepest one we
        # were allowed to look at was still mid-discovery.
        err = self._walk(self._runs(gms.RUN_DEPTH + 25, "completed", 100))
        self.assertIn("Raise RUN_DEPTH", err)

    def test_silent_when_completed_runs_ran_out_before_the_cap(self):
        # A wide fetch that is mostly in-flight: the walk ends because there is
        # nothing left to walk, not because the window truncated it, so there is
        # no reason to believe a deeper window would find more. Keying the guard
        # off len(runs) instead of the walked count warns here spuriously.
        listed = (self._runs(gms.RUN_DEPTH - 1, "completed", 100)
                  + self._runs(50, "in_progress", 900))
        self.assertGreaterEqual(len(listed), gms.RUN_DEPTH)
        self.assertEqual(self._walk(listed), "")


class UndeclaredCellsAreNotCountedAgainstUs(unittest.TestCase):
    """A cell build-config no longer schedules is out of scope, not failing.

    flounder:cosmic and flounder-sid:cosmic were removed on purpose in 491544d1
    ("drop the COSMIC flavours Debian cannot build"). Their last results are
    still in the run window, and tally() used to enter any cell with a result
    into the denominator — so the LUKS line read "39 of 54" when the live set
    was 52, with two cells no run could ever turn green.

    That is the same stale-result distinction: a gap reported as if someone
    should close it is its own kind of dishonest status page.
    These tests hold the line in both directions — undeclared cells leave the
    count, and declared ones stay in it however they did.
    """

    KEY = staticmethod(lambda v, d: f"LUKS {v}:{d}")

    # flounder ships gnome/kde/xfce and no longer ships cosmic.
    MATRIX = {"flounder": {"gnome", "kde", "xfce"}}

    def test_a_removed_flavor_leaves_the_denominator(self):
        results = {
            "LUKS flounder:gnome": ("success", "2026-08-06"),
            "LUKS flounder:kde": ("success", "2026-08-06"),
            "LUKS flounder:xfce": ("success", "2026-08-06"),
            "LUKS flounder:cosmic": ("failure", "2026-08-01"),
        }
        total, tested, passed = gms.tally(self.MATRIX, results, self.KEY)
        self.assertEqual((total, tested, passed), (3, 3, 3))

    def test_a_declared_failing_cell_still_counts(self):
        """The guard against reading this as 'hide the reds'."""
        results = {
            "LUKS flounder:gnome": ("success", "2026-08-06"),
            "LUKS flounder:kde": ("failure", "2026-08-06"),
        }
        total, tested, passed = gms.tally(self.MATRIX, results, self.KEY)
        # xfce is declared and untested: in the total, not in tested.
        self.assertEqual((total, tested, passed), (3, 2, 1))

    def test_declared_image_only_overlay_counts_for_install(self):
        matrix = {"flounder": {"gnome", "gnome-nvidia"}}
        results = {
            "LUKS flounder:gnome": ("success", "2026-08-06"),
            "LUKS flounder:gnome-nvidia": ("failure", "2026-08-06"),
        }
        self.assertEqual(
            gms.tally(matrix, results, self.KEY), (2, 2, 1)
        )

    def test_configured_filtered_cell_is_disclosed(self):
        configured = {"flounder": {"gnome", "base"}}
        scheduled = {"flounder": {"gnome"}}
        results = {"LUKS flounder:base": ("success", "2026-08-06")}
        self.assertEqual(
            gms.excluded_tally(configured, scheduled, results, self.KEY),
            ["flounder:base"],
        )

    def test_scheduled_cell_is_not_disclosed_as_filtered(self):
        configured = {"flounder": {"gnome"}}
        scheduled = {"flounder": {"gnome"}}
        results = {"LUKS flounder:gnome": ("success", "2026-08-06")}
        self.assertEqual(
            gms.excluded_tally(configured, scheduled, results, self.KEY), []
        )


    def test_the_removed_flavor_is_still_disclosed(self):
        """Dropped from the count, but named — not silently forgotten."""
        results = {
            "LUKS flounder:gnome": ("success", "2026-08-06"),
            "LUKS flounder:cosmic": ("failure", "2026-08-01"),
        }
        self.assertEqual(
            gms.undeclared_tally(self.MATRIX, results, self.KEY),
            ["flounder:cosmic"],
        )

    def test_nothing_is_disclosed_once_the_result_ages_out(self):
        """The count has to be able to reach zero, or it is just noise."""
        results = {"LUKS flounder:gnome": ("success", "2026-08-06")}
        self.assertEqual(
            gms.undeclared_tally(self.MATRIX, results, self.KEY), []
        )

    def test_an_undeclared_cell_with_no_result_is_not_disclosed(self):
        """Never-tested and never-scheduled is not a stale result."""
        self.assertEqual(gms.undeclared_tally(self.MATRIX, {}, self.KEY), [])

    def test_the_disclosure_does_not_trip_the_drift_gate(self):
        """It appears and vanishes with the run window, like any
        filtered-history note.

        The pull_request gate compares structure with live-derived content
        masked. A paragraph that exists only while a stale result does is live
        content: without a VOLATILE_LINE entry it would fail every PR opened
        while such a result sits in the window, for something no PR caused.
        """
        line = (
            "Historical results remain for `flounder:cosmic`. "
            "`.github/build-config.yml` no longer declares that flavour, so "
            "..."
        )
        self.assertRegex(line, gms.VOLATILE_LINE)
        # Control: an ordinary narrative line is NOT masked, so this is not
        # passing because the regex matches everything.
        self.assertNotRegex(
            "This is the only axis that checks a human could actually install.",
            gms.VOLATILE_LINE,
        )

    def test_the_real_build_config_declares_111_luks_cells(self):
        """Tie the generator to the current configured LUKS denominator.

        The workflow schedules every enabled image flavor with an amd64 leg,
        including hardware overlays; base flavors and flavors with
        ``luks_e2e: false`` are excluded.
        """
        matrix = gms.luks_matrix()
        self.assertEqual(sum(len(v) for v in matrix.values()), 111)
        self.assertNotIn("base", matrix.get("albacore", set()))
        self.assertIn("gnome-nvidia", matrix.get("albacore", set()))
        self.assertEqual(matrix.get("hummingbird"), {"gnome", "cosmic"})
        # On hold (tunaOS#6064). When it ends: {"gnome", "cosmic", "kde"}, 114 cells.
        self.assertNotIn("wahoo", matrix)
        self.assertEqual(matrix.get("stingray"), {"gnome", "kde", "xfce", "cosmic"})
        self.assertNotIn("cosmic", matrix.get("flounder", set()))
        self.assertNotIn("cosmic", matrix.get("flounder-sid", set()))
        self.assertEqual(
            matrix.get("flounder"),
            {"kde", "kde-nvidia", "xfce", "xfce-nvidia"},
        )
        self.assertIn("gnome", matrix.get("flounder-sid", set()))


class StructureCheckCollectsNoLiveData(unittest.TestCase):
    """The pull_request gate masks every live value, so it must not fetch any.

    Collecting them took 20-35 minutes of runner time per pull request, most of
    it retrying HTTP 502 from the Actions jobs API, to produce values that
    `structural()` then threw away.
    """

    def test_structure_only_inputs_render_without_network(self):
        def forbidden(*args, **kwargs):
            raise AssertionError(f"live collection attempted: {args!r}")

        with patch.object(gms.subprocess, "run", side_effect=forbidden), patch.object(
            gms.urllib.request, "urlopen", side_effect=forbidden
        ), patch.object(gms, "_gh_run", side_effect=forbidden), patch.object(
            gms, "_gh_json", side_effect=forbidden
        ):
            block, provenance = gms.build_pair(gms.structure_only_inputs())
        self.assertIn("## LUKS E2E", block)
        self.assertIn("## Live overlay", block)

    def test_no_results_mask_to_the_same_shape_as_passing_cells(self):
        """UNTESTED (what an empty evidence set renders) equals PASS once masked."""
        passing = BLOCK
        untested = BLOCK.replace("✅", "⬜").replace("❌", "⬜")
        self.assertEqual(normalized(passing), normalized(untested))


if __name__ == "__main__":
    unittest.main()
