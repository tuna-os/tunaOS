"""Scheduled workflows are grouped and staggered (#5882).

The rules are in docs/schedule-policy.md. Group and cancel-in-progress
expressions are evaluated as GitHub would for each event, so these tests check
what a run gets and not how the expression is spelled.
"""

from __future__ import annotations

import itertools
import re
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"
RUN_ID = "424242"

# Workflows whose newer scheduled run may cancel the older one, with the reason.
# Variant builds are listed by name, so a new cancelling workflow fails.
VARIANT_BUILDS = (
    "albacore", "bonito", "bonito-rawhide", "flounder", "flounder-sid",
    "grouper", "guppy", "hummingbird", "marlin", "sailfin", "skipjack",
    "stingray", "wahoo", "wolffish", "yellowfin",
)
CANCEL_EXCEPTIONS = {
    f"build-{variant}.yml": "a newer nightly build supersedes the older one"
    for variant in VARIANT_BUILDS
} | {
    "iso-e2e.yml": "only the newest commit's verdict matters for a full ISO build",
}


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text())


def _triggers(doc: dict) -> dict:
    triggers = doc.get("on", doc.get(True))
    return triggers if isinstance(triggers, dict) else {}


SCHEDULED = {
    p.name: _load(p)
    for p in sorted(WORKFLOWS.glob("*.yml"))
    if "schedule" in _triggers(_load(p))
}


def _concurrency(doc: dict) -> list[dict]:
    """The blocks that limit a whole run: the workflow's, or else one per job.
    Empty when any job is left unlimited."""
    if "concurrency" in doc:
        return [doc["concurrency"]]
    blocks = [j.get("concurrency") for j in doc["jobs"].values()]
    return blocks if all(blocks) else []


def _evaluate(value, context: dict) -> str:
    """Expand the `${{ }}` expressions of `value`. Unknown properties are ''."""

    def expression(match: re.Match) -> str:
        parts = re.split(r"('[^']*')", match.group(1))
        for i in range(0, len(parts), 2):
            code = parts[i].replace("&&", " and ").replace("||", " or ")
            code = re.sub(r"!(?!=)", " not ", code)
            parts[i] = re.sub(
                r"\b(?:github|inputs|matrix|vars)(?:\.[\w-]+)+",
                lambda m: repr(context.get(m.group(0), "")),
                code,
            )
        functions = {
            "format": lambda template, *args: template.format(*args),
            "contains": lambda haystack, needle: needle in haystack,
        }
        result = eval("".join(parts).strip(), {"__builtins__": {}}, functions)
        if isinstance(result, bool):
            return "true" if result else "false"
        return str(result)

    if isinstance(value, bool):
        return "true" if value else "false"
    return re.sub(r"\$\{\{(.*?)\}\}", expression, str(value))


def _context(name: str, event: str, **extra: str) -> dict:
    return {
        "github.event_name": event,
        "github.workflow": name,
        "github.ref": "refs/heads/main",
        "github.run_id": RUN_ID,
        "github.repository": "tuna-os/tunaos",
        **extra,
    }


@pytest.mark.parametrize("name", SCHEDULED)
def test_every_scheduled_workflow_has_concurrency(name: str) -> None:
    assert _concurrency(SCHEDULED[name]), f"{name} does not limit its scheduled runs"


@pytest.mark.parametrize("name", SCHEDULED)
def test_scheduled_runs_share_a_group(name: str) -> None:
    for block in _concurrency(SCHEDULED[name]):
        group = _evaluate(block["group"], _context(name, "schedule"))
        assert RUN_ID not in group, f"{name}: {group} is unique per run"


@pytest.mark.parametrize("name", [n for n in SCHEDULED if n not in CANCEL_EXCEPTIONS])
def test_a_scheduled_run_never_cancels_one_in_progress(name: str) -> None:
    for block in _concurrency(SCHEDULED[name]):
        cancel = _evaluate(block.get("cancel-in-progress", False), _context(name, "schedule"))
        assert cancel == "false", name


@pytest.mark.parametrize("name", CANCEL_EXCEPTIONS)
def test_every_cancel_exception_is_needed(name: str) -> None:
    assert any(
        _evaluate(b.get("cancel-in-progress", False), _context(name, "schedule")) == "true"
        for b in _concurrency(SCHEDULED[name])
    ), f"{name} does not cancel on schedule; drop the exception"


# Groups this policy added or rewrote: a push, PR or dispatch run stays unique,
# so it is never replaced while pending.
UNIQUE_UNLESS_SCHEDULED = [
    n for n, doc in SCHEDULED.items()
    if "github.event_name != 'schedule' && format(" in str(doc.get("concurrency"))
]


@pytest.mark.parametrize("name", UNIQUE_UNLESS_SCHEDULED)
def test_other_events_are_never_grouped_together(name: str) -> None:
    for event in ("push", "pull_request", "workflow_dispatch"):
        group = _evaluate(SCHEDULED[name]["concurrency"]["group"], _context(name, event))
        assert RUN_ID in group, f"{name} ({event}): {group}"


def test_the_called_luks_matrix_legs_do_not_replace_each_other() -> None:
    """post-build-luks-e2e calls luks-e2e once per flavor. In a shared group,
    GitHub keeps one pending run and cancels the rest."""
    block = SCHEDULED["luks-e2e.yml"]["concurrency"]
    groups = [
        _evaluate(
            block["group"],
            _context("Post-Build LUKS E2E", "schedule",
                     **{"inputs.variant": "marlin", "inputs.flavor": flavor}),
        )
        for flavor in ("kde", "gnome")
    ]
    assert groups[0] != groups[1]
    assert all(g.startswith("luks-e2e-") for g in groups), groups


def _field(expr: str, low: int, high: int) -> set[int]:
    values: set[int] = set()
    for part in expr.split(","):
        span, _, step = part.partition("/")
        if span == "*":
            first, last = low, high
        else:
            first, _, last = span.partition("-")
            first, last = int(first), int(last or (high if step else first))
        values.update(range(int(first), int(last) + 1, int(step or 1)))
    return values


def _overlap(a: str, b: str) -> bool:
    """True when some minute can fire both crons.

    Day of month and day of week are compared one by one. A cron that sets only
    one of them can meet a cron that sets only the other on some date.
    """
    fields = zip(a.split(), b.split(), [(0, 59), (0, 23), (1, 31), (1, 12), (0, 6)])
    return all(_field(x, *r) & _field(y, *r) for x, y, r in fields)


def test_no_two_crons_collide() -> None:
    crons = [
        (name, entry["cron"])
        for name, doc in SCHEDULED.items()
        for entry in _triggers(doc)["schedule"]
    ]
    collisions = [
        f"{a} '{x}' and {b} '{y}'"
        for (a, x), (b, y) in itertools.combinations(crons, 2)
        if _overlap(x, y)
    ]
    assert not collisions, "\n".join(collisions)


def test_the_luks_tpm_sweep_still_matches_its_cron() -> None:
    """The matrix step tells the two luks schedules apart by the cron string."""
    text = (WORKFLOWS / "luks-e2e.yml").read_text()
    crons = [e["cron"] for e in _triggers(SCHEDULED["luks-e2e.yml"])["schedule"]]
    matched = re.findall(r"github\.event\.schedule == '([^']+)'", text)
    assert len(matched) == 1 and matched[0] in crons, (matched, crons)


def test_the_policy_page_names_every_scheduled_workflow() -> None:
    page = (WORKFLOWS.parents[1] / "docs/schedule-policy.md").read_text()
    missing = [n for n in SCHEDULED if n not in page and not n.startswith("build-")]
    assert not missing, missing
