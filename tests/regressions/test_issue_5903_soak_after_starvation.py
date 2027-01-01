"""tunaOS#5903: a Soak-After trailer must not freeze :stable under daily builds.

On 2026-12-31 bare ``marlin:tuna`` was still tuna-20261219 (revision d12a9bc6b).
promote-stable.py tried only the newest generation that had served soak_days
(3), tuna-20261227, whose range from stable held ``Soak-After: 7d``. A newer
4-day-old candidate replaced it every day, so stable never moved, although
tuna-20261223 (revision a8dbb4cb, with the tuna-desktop beta.4 pin) was a
step forward.

Falsification: behavioural. Runs evaluate() day after day over a simulated
registry; on the unfixed tree stable never leaves its first image.
"""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
import importlib.util
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("promote_stable_5903", ROOT / "scripts/promote-stable.py")
ps = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = ps
spec.loader.exec_module(ps)

CELL = ps.Cell(variant="marlin", flavor="tuna", image="ghcr.io/tuna-os/marlin", tag="tuna",
               platforms=("linux/amd64",), aliases=(), soak_days=3)
START = date(2026, 12, 1)
TRAILER = 3  # build number of the commit that says Soak-After: 7d
DAYS = 7


def day(number: int) -> date:
    return START + timedelta(days=number)


class World:
    """One build a day. Build N is digest sha256:N at commit N of a linear
    history; the bare tag starts at build 0. "side" is a revision off that
    history, with one commit of its own."""

    def __init__(self, monkeypatch):
        self.today = 0
        self.stable = 0
        self.first_tag = 0
        self.reads = 0
        monkeypatch.setattr(ps, "manifest", self.manifest)
        monkeypatch.setattr(ps, "revision", lambda _i, digest, _r: digest.removeprefix("sha256:"))
        monkeypatch.setattr(ps, "commit_trailers", self.commit_trailers)

    def manifest(self, ref):
        self.reads += 1
        tag = ref.rsplit(":", 1)[1]
        if tag == CELL.tag:
            return f"sha256:{self.stable}", {}
        number = (datetime.strptime(tag.rsplit("-", 1)[1], "%Y%m%d").date() - START).days
        if not self.first_tag <= number <= self.today:
            return None
        return f"sha256:{number}", {}

    @staticmethod
    def commit_trailers(base, head):
        if head == "side":
            return 1, ()
        commits = range(1 if base == "side" else int(base) + 1, int(head) + 1)
        return len(commits), tuple((f"{n:040x}", DAYS) for n in commits if n == TRAILER)

    def evaluate(self, today, blockers=(), lifecycle_result="success"):
        self.today = today
        now = datetime.combine(day(today), datetime.min.time(), tzinfo=UTC) + timedelta(hours=6)
        lifecycle = ps.Lifecycle("1", day(today), {CELL.name: {"amd64": lifecycle_result}})
        facts = ps.Facts(list(blockers), ps.Sweep({}), "", lifecycle, "",
                         {"desktop": 2, "lifecycle": 8})
        return ps.evaluate(CELL, now, facts), now


def test_stable_advances_under_daily_builds_and_never_early(monkeypatch):
    world = World(monkeypatch)
    promoted = []
    for today in range(4, 25):
        verdict, now = world.evaluate(today)
        if verdict.decision != "PROMOTE":
            continue
        number = int(verdict.source.digest.removeprefix("sha256:"))
        assert number > world.stable, "stable moved backwards"
        if world.stable < TRAILER <= number:  # the range holds the trailer
            assert now >= ps.eligible_at(verdict.source.oldest, DAYS), verdict.reason
        world.stable = number
        promoted.append((today, number, verdict.reason))
    assert any(number >= TRAILER for _, number, _ in promoted), "stable is starved"
    # Build 3 is eligible 8 days after day 3; it is promoted that day.
    assert (11, 3) in [(today, number) for today, number, _ in promoted]
    reason = next(r for today, _, r in promoted if today == 11)
    assert "newer tuna-20261208 waits: Soak-After" in reason
    # With the trailer in stable, the newest soaked build (today - 4) goes again.
    assert world.stable == 24 - CELL.soak_days - 1


def test_no_older_generation_qualifies_keeps_the_hold(monkeypatch):
    world = World(monkeypatch)
    world.stable = TRAILER - 1
    verdict, _ = world.evaluate(9)
    assert verdict.decision == "HOLD"
    assert verdict.candidate.startswith("tuna-20261206")
    assert verdict.reason.startswith("Soak-After: ") and "waits" not in verdict.reason


BLOCKER = {"number": 9, "title": "marlin:tuna is broken", "labels": []}
HOLDS = [{"blockers": [BLOCKER]}, {"lifecycle_result": "failure"}]


def rolled_back(monkeypatch):
    """Stable is rolled back to build 2; builds 3-9 are bad, build 10 has the fix."""
    world = World(monkeypatch)
    world.stable = TRAILER - 1
    return world


@pytest.mark.parametrize("hold", HOLDS, ids=["release-blocker", "lifecycle"])
def test_a_hold_names_the_older_image_that_clearing_it_would_promote(monkeypatch, hold):
    """The rollback runbook: build 10 has soaked, but not for the 7 days."""
    world = rolled_back(monkeypatch)
    held, _ = world.evaluate(14, **hold)
    assert held.decision == "HOLD"
    assert held.candidate.startswith("tuna-20261211")
    assert "the older tuna-20261207 is promoted instead" in held.reason
    cleared, _ = world.evaluate(14)
    assert (cleared.decision, cleared.source.tag) == ("PROMOTE", "tuna-20261207")


def test_once_the_fixed_image_qualifies_the_dry_run_names_it(monkeypatch):
    """The runbook's condition for closing the release-blocker: on day 18
    build 10 has served the 7 days."""
    world = rolled_back(monkeypatch)
    held, _ = world.evaluate(18, blockers=[BLOCKER])
    assert "the older tuna-20261211 is promoted instead" in held.reason
    cleared, _ = world.evaluate(18)
    assert (cleared.decision, cleared.source.tag) == ("PROMOTE", "tuna-20261211")


def test_soak_after_with_no_older_image_yet_names_none(monkeypatch):
    """Keep the blocker open: an older image can still qualify later."""
    held, _ = rolled_back(monkeypatch).evaluate(9, blockers=[BLOCKER])
    assert "Soak-After: " in held.reason and "instead" not in held.reason


def test_fallback_does_not_get_around_the_other_gates(monkeypatch):
    world = World(monkeypatch)
    verdict, _ = world.evaluate(11, blockers=[BLOCKER])
    assert verdict.decision == "HOLD"
    assert "release-blocker: #9" in verdict.reason


@pytest.mark.parametrize("stable, decision", [(1, "PROMOTE"), ("side", "HOLD")])
def test_stable_outside_the_history_needs_a_descendant_revision(monkeypatch, stable, decision):
    """With no dated tag for stable, only its revision can show what is newer."""
    world = World(monkeypatch)
    world.first_tag, world.stable = 2, stable
    verdict, _ = world.evaluate(11)
    assert verdict.decision == decision, verdict.reason
    assert world.reads <= ps.LOOKBACK_DAYS + 2


def fail(*_args):
    raise ps.FactError("injected read failure")


def break_revision(monkeypatch, number):
    real = ps.revision
    monkeypatch.setattr(ps, "revision", lambda i, digest, raw: fail()
                        if digest == f"sha256:{number}" else real(i, digest, raw))


def break_range(monkeypatch, base, head):
    real = ps.commit_trailers
    monkeypatch.setattr(ps, "commit_trailers", lambda b, h: fail()
                        if (b, h) == (base, head) else real(b, h))


UNREADABLE = [lambda m: break_revision(m, 10), lambda m: break_range(m, "2", "10")]


@pytest.mark.parametrize("broken", UNREADABLE, ids=["config", "commit-range"])
@pytest.mark.parametrize("blockers", [(), (BLOCKER,)], ids=["closed", "open"])
def test_an_unreadable_older_image_holds_and_is_never_skipped(monkeypatch, broken, blockers):
    """The fixed build 10 qualifies on day 18; 3-9 are bad. A failed read of
    build 10 must not promote one of them, or name one in a dry run."""
    world = rolled_back(monkeypatch)
    broken(monkeypatch)
    verdict, _ = world.evaluate(18, blockers=blockers)
    assert verdict.decision == "HOLD", verdict.reason
    assert verdict.candidate.startswith("tuna-20261215")
    assert "older :testing images not checked: tuna-20261211: " in verdict.reason
    assert "injected read failure" in verdict.reason and "instead" not in verdict.reason


def test_an_unfinished_descendant_check_holds(monkeypatch):
    """Stable has no dated tag, and build 3 cannot be compared with it."""
    world = World(monkeypatch)
    world.first_tag, world.stable = 2, 1
    break_range(monkeypatch, "3", "1")
    verdict, _ = world.evaluate(11)
    assert verdict.decision == "HOLD", verdict.reason
    assert "not checked: tuna-20261204: injected read failure" in verdict.reason


def test_an_unreadable_newest_candidate_searches_no_older_image(monkeypatch):
    """The runbook's "Soak-After not checked" row: the image is unknown."""
    world = rolled_back(monkeypatch)
    break_revision(monkeypatch, 10)
    held, _ = world.evaluate(14, blockers=[BLOCKER])
    assert held.decision == "HOLD"
    assert "Soak-After not checked: " in held.reason and "instead" not in held.reason
