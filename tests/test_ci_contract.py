"""Every green criterion must be asserted by a gate that actually runs.

`.github/green-criteria.yml` is the definition of green, and its own header
names the failure mode it exists to prevent: a criterion everyone believes is
checked and which nothing actually blocks on. The `gates` block on each
criterion is the machine-readable claim of what checks it; this file is what
makes the claim cost something.

Each case here corresponds to a way the claim has already been wrong in this
repo's history:

  * `boots` "silently broke matrix-wide on 2026-08-17 (#1811)" — the gate was
    skippable per cell, so a run with no gate looked identical to a pass.
  * `parity` read "not scheduled" for its whole first life — the script
    existed, nothing ran it.
  * `no_silent_omissions` was "written into every image; read by nothing on a
    schedule" — an assertion with no consumer.
  * `bootc-lifecycle.yml` ran once in 9 seconds and the matrix believed it
    was covered (docs/GREEN-MASTER-PLAN.md W2).

The logic lives in scripts/check-ci-contract.py so `just test-contract` and
this PR gate cannot disagree; the tests below drive it per criterion for
precise failures, and pin the helpers it relies on.

Adopted from Hive practice #1 in #2250: "a test existing in the repository is
not the same as a test being run."
"""

from __future__ import annotations

import fnmatch
import importlib.util
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CRITERIA_PATH = ROOT / ".github" / "green-criteria.yml"

spec = importlib.util.spec_from_file_location(
    "check_ci_contract", ROOT / "scripts" / "check-ci-contract.py"
)
contract = importlib.util.module_from_spec(spec)
spec.loader.exec_module(contract)

CRITERIA = contract.load_criteria(CRITERIA_PATH)
WORKFLOWS = contract.load_workflows()


@pytest.mark.parametrize("criterion", CRITERIA, ids=[c["id"] for c in CRITERIA])
def test_every_gate_exists_is_reachable_and_cannot_be_waved_through(criterion):
    problems = contract.violations_for(criterion, WORKFLOWS)
    assert not problems, "\n".join(problems)


def test_every_criterion_with_an_assertion_declares_gates():
    """`asserted_by` is prose; `gates` is what the checker can prove. A
    criterion that names an assertion in prose only is exactly the shape
    this file exists to reject."""
    for c in CRITERIA:
        if c.get("asserted_by"):
            assert c.get("gates"), f"{c['id']}: asserted_by without gates"


def test_the_cli_and_the_test_agree():
    """`just test-contract` runs the script; a contributor must not be able
    to get a different verdict from it than CI gets from pytest."""
    assert contract.check() == []
    assert contract.main([]) == 0


def test_promote_covers_every_blocking_gate_in_the_same_workflow():
    """Promote requires the deep E2E axes, not only the boot Gate (#2263).

    Every blocking gate defined in a workflow that contains a Promote job must
    be declared in Promote's `needs:` and checked in its `if:` condition.
    """
    problems = contract.check_promote_covers_blocking_gates(CRITERIA, WORKFLOWS)
    assert not problems, "\n".join(problems)


# ── the checker would notice ──────────────────────────────────────────────
#
# Guard the guard: each of these mutates a real criterion into a shape that
# has happened before and asserts the checker names it. Without them a
# checker that silently matched nothing would pass the suite above by
# finding zero problems in a clean tree.

def _clone(cid: str) -> dict:
    import copy
    return copy.deepcopy(next(c for c in CRITERIA if c["id"] == cid))


def test_a_blocking_gate_omitted_from_promote_needs_is_a_violation():
    import copy
    wfs = copy.deepcopy(WORKFLOWS)
    promote_job = wfs[".github/workflows/reusable-build-image.yml"]["jobs"]["tag-image"]
    promote_job["needs"] = [j for j in promote_job["needs"] if j != "verify_desktop"]
    problems = contract.check_promote_covers_blocking_gates(CRITERIA, wfs)
    assert any("verify_desktop" in p and "needs" in p for p in problems), problems


def test_a_blocking_gate_omitted_from_promote_if_is_a_violation():
    import copy
    wfs = copy.deepcopy(WORKFLOWS)
    promote_job = wfs[".github/workflows/reusable-build-image.yml"]["jobs"]["tag-image"]
    promote_job["if"] = (
        "!cancelled() && github.event_name != 'pull_request' && "
        "needs.manifest.result == 'success' && needs.sign.result == 'success' && "
        "(needs.verify_boot.result == 'success' || needs.verify_boot.result == 'skipped')"
    )
    problems = contract.check_promote_covers_blocking_gates(CRITERIA, wfs)
    assert any("verify_desktop" in p and "needs.verify_desktop.result" in p for p in problems), problems


def test_a_missing_workflow_is_a_violation():
    c = _clone("builds")
    c["gates"][0]["workflow"] = ".github/workflows/does-not-exist.yml"
    c["asserted_by"] = "does-not-exist.yml"
    assert any("does not exist" in p for p in contract.violations_for(c, WORKFLOWS))


def test_a_missing_job_is_a_violation():
    c = _clone("builds")
    c["gates"][0]["jobs"] = {"no_such_job": None}
    assert any("no job 'no_such_job'" in p for p in contract.violations_for(c, WORKFLOWS))


def test_a_missing_verdict_step_is_a_violation():
    c = _clone("boots")
    c["gates"][0]["jobs"] = {"verify_boot": "Boot and hope"}
    assert any("no step named 'Boot and hope'" in p
               for p in contract.violations_for(c, WORKFLOWS))


def test_a_blocking_gate_with_continue_on_error_is_a_violation():
    import copy
    wfs = copy.deepcopy(WORKFLOWS)
    wfs[".github/workflows/reusable-build-image.yml"]["jobs"]["verify_boot"][
        "continue-on-error"] = True
    problems = contract.violations_for(_clone("boots"), wfs)
    assert any("continue-on-error" in p for p in problems), problems


def test_an_advisory_gate_may_carry_continue_on_error():
    """The rule is about blocking criteria. bootc-lifecycle's BETA lane is
    continue-on-error by design and lifecycle is advisory."""
    import copy
    wfs = copy.deepcopy(WORKFLOWS)
    wfs[".github/workflows/bootc-lifecycle.yml"]["jobs"]["lifecycle"][
        "continue-on-error"] = True
    assert contract.violations_for(_clone("lifecycle"), wfs) == []


def test_a_flavor_skip_without_scope_is_a_violation():
    c = _clone("boots")
    del c["scope"]
    problems = contract.violations_for(c, WORKFLOWS)
    assert any("no `scope` exemption" in p for p in problems), problems


def test_an_unreachable_reusable_workflow_is_a_violation():
    """Delete every caller of reusable-build-image.yml: it still exists, its
    jobs still exist, and nothing would ever run it."""
    wfs = {k: v for k, v in WORKFLOWS.items()
           if k in {".github/workflows/reusable-build-image.yml"}}
    problems = contract.violations_for(_clone("builds"), wfs)
    assert any("not reachable" in p for p in problems), problems


def test_a_schedule_slower_than_the_sla_is_a_violation():
    c = _clone("parity")
    c["freshness_sla_days"] = 0.5
    problems = contract.violations_for(c, WORKFLOWS)
    assert any("freshness SLA" in p for p in problems), problems


def test_a_criterion_without_an_sla_is_a_violation():
    c = _clone("parity")
    del c["freshness_sla_days"]
    assert any("freshness_sla_days" in p for p in contract.violations_for(c, WORKFLOWS))


# ── helpers ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("expr,gap", [
    ("0 1 * * *", 1),        # nightly
    ("20 22 * * *", 1),
    ("0 5 * * 4", 7),        # weekly, Thursday
    ("0 0 * * MON", 7),
    ("0 6 * * 1,4", 4),      # Mon + Thu: longest wait is Thu → Mon
    ("0 7 1 * *", 31),       # monthly
    ("0 0 1,15 * *", 17),    # 15th → 1st of next month
    ("0 7 1 */3 *", 93),     # quarterly
])
def test_cron_gap_is_bounded_correctly(expr, gap):
    assert contract.cron_max_gap_days(expr) == gap


def test_reachability_follows_uses_chains():
    """reusable-build-image.yml has only workflow_call; it is reachable via
    build-variant.yml (workflow_call) via scheduled and PR callers."""
    assert contract.is_reachable(".github/workflows/reusable-build-image.yml", WORKFLOWS)
    assert contract.cadence_days(".github/workflows/reusable-build-image.yml", WORKFLOWS) == 0


def test_a_dispatch_only_workflow_is_not_active():
    doc = {"on": {"workflow_dispatch": None}, "jobs": {}}
    assert not contract.is_reachable("x.yml", {"x.yml": doc})
    assert contract.cadence_days("x.yml", {"x.yml": doc}) is None


def _filter_matches(path: str, patterns: list[str]) -> bool:
    """Would a change to `path` match any entry in a paths filter?

    Compares coverage, not spelling. The assertion below used to require the
    literal strings ".github/workflows/**" and ".github/green-criteria.yml",
    which failed when the filter was widened to ".github/**" -- a change that
    covers strictly more, including .github/build-config.yml, which twenty
    test files read and no entry had matched. A literal check cannot tell
    "broader" from "gone", so it reads a safer filter as a broken one.
    """
    return any(fnmatch.fnmatch(path, pat.replace("/**", "/*"))
               or path.startswith(pat.removesuffix("**"))
               for pat in patterns)


def test_the_contract_test_runs_on_workflow_changes():
    """A contract that only runs when tests/ change cannot catch a workflow
    edit that breaks a gate. The pull-request test-input filter
    (.github/pr-filters.yml, filter `test`) must cover the workflows, the
    criteria file and the PR entry workflow."""
    paths = contract.pr_check_filter("test")
    for needed in (".github/workflows/reusable-build-image.yml",
                   ".github/green-criteria.yml",
                   ".github/workflows/pr.yml"):
        assert _filter_matches(needed, paths), (
            f"a change to {needed} would not re-run Unit Tests; "
            f"paths filter is {paths}")


# The check contexts the main ruleset requires (tunaOS#1167). A required check
# must report on every pull request and every merge-queue entry, or the PR
# waits on it forever. On a merge-queue entry the workflow's own job reports
# it. On a pull request pr.yml calls the workflow, gated on its `changes` job
# (.github/pr-filters.yml), and reports the context from a check job.
#   workflow: (job id, context, pr.yml caller job, pr.yml check job, filter)
REQUIRED_CHECKS = {
    "test.yml": ("unit-tests", "Unit Tests", "test", "unit-tests-check", "test"),
    "lint.yml": ("lint", "Lint", "lint", "lint-check", "lint"),
    "gnome-setup-series.yml": ("build", "gnome-setup series builds",
                               "gnome-setup", "gnome-setup-check", "gnome-setup"),
}
QUEUE_IF = {
    # test.yml's job reports for its two suites, and is skipped (passing)
    # when both succeeded; test_the_unit_tests_context_* evaluates this. It
    # also skips the push the merge queue makes: that commit is the one the
    # merge_group run already tested (see the comment in test.yml).
    "test.yml": ("${{ always() && (github.event_name != 'pull_request' || !cancelled()) && "
                 "!(github.event_name == 'push' && "
                 "github.actor == 'github-merge-queue[bot]') && "
                 "(contains(needs.*.result, 'failure') || "
                 "contains(needs.*.result, 'cancelled') || "
                 "contains(needs.*.result, 'skipped')) }}"),
    "lint.yml": None,
    # On a merge-queue entry, gnome-setup-series.yml's own `changes` job
    # diffs the trees; a failed detection builds.
    "gnome-setup-series.yml": ("${{ !cancelled() && "
                               "needs.changes.outputs.relevant != 'false' }}"),
}
# Called on merge-queue entries by a workflow that reports the context, so that
# the queue also waits for the heavy builds there.
QUEUE_ENTRY = {"gnome-setup-series.yml": "merge-queue-builds.yml"}
QUEUE_BUILDS = {"gnome-setup", "icefish", "snapper", "tuna"}
# Built in the queue, but no merge waits for it.
ADVISORY_BUILDS = {"snapper"}


def _assert_queue_entry_reports(workflow: str, context: str) -> None:
    doc = yaml.safe_load((ROOT / ".github/workflows" / QUEUE_ENTRY[workflow]).read_text())
    jobs = doc["jobs"]
    gate = jobs["gate"]
    assert gate["name"] == context
    # always(): a cancelled entry must fail, not pass by skipping.
    assert gate["if"] == ("${{ always() && (contains(needs.*.result, 'failure') || "
                          "contains(needs.*.result, 'cancelled')) }}")
    assert set(gate["needs"]) == (QUEUE_BUILDS - ADVISORY_BUILDS) | {"changes"}
    assert {j for j, spec in jobs.items() if "uses" in spec} == QUEUE_BUILDS
    for name in QUEUE_BUILDS:
        called = ROOT / ".github/workflows" / jobs[name]["uses"].rsplit("/", 1)[1]
        assert "workflow_call" in contract.triggers(yaml.safe_load(called.read_text()))
    assert jobs["gnome-setup"]["uses"] == f"$/.github/workflows/{workflow}"
    assert "if" not in jobs["gnome-setup"]


_CHECK_IF = ("${{ !cancelled() && (contains(needs.*.result, 'failure') || "
             "contains(needs.*.result, 'cancelled')) }}")


def _pr_workflow() -> dict:
    return yaml.safe_load((ROOT / ".github/workflows/pr.yml").read_text())


@pytest.mark.parametrize("workflow", sorted(REQUIRED_CHECKS))
def test_a_required_check_reports_on_every_pr_and_merge_queue_entry(workflow):
    doc = yaml.safe_load((ROOT / ".github/workflows" / workflow).read_text())
    on = contract.triggers(doc)
    job_id, context, caller, check, filter_name = REQUIRED_CHECKS[workflow]
    # Merge queue: the workflow runs on every entry and its job is the context.
    if workflow in QUEUE_ENTRY:
        _assert_queue_entry_reports(workflow, context)
        on_queue = contract.triggers(yaml.safe_load(
            (ROOT / ".github/workflows" / QUEUE_ENTRY[workflow]).read_text()))
    else:
        on_queue = on
        job = doc["jobs"][job_id]
        assert job["name"] == context, "the job name is the required check context"
    assert "merge_group" in on_queue, f"{workflow} must run on merge_group"
    assert not {"paths", "paths-ignore"} & set(on_queue["merge_group"] or {}), (
        f"{workflow} filters merge_group at the workflow level; an entry "
        f"outside the filter never reports {context!r}")
    assert (on_queue["merge_group"] or {}).get("types") == ["checks_requested"]
    job = doc["jobs"][job_id]
    assert job.get("if") == QUEUE_IF[workflow]
    # Pull requests: pr.yml calls it; it never triggers on pull_request itself.
    assert "pull_request" not in on, f"{workflow} runs on pull_request; pr.yml calls it"
    assert "workflow_call" in on
    pr = _pr_workflow()
    pr_on = contract.triggers(pr)
    assert not {"paths", "paths-ignore"} & set(pr_on["pull_request"] or {}), (
        "pr.yml is path-filtered; a pull request outside it never reports")
    jobs = pr["jobs"]
    assert jobs[caller]["uses"] == f"$/.github/workflows/{workflow}"
    assert jobs[caller]["needs"] == "changes"
    assert f"needs.changes.outputs.{filter_name} != 'false'" in jobs[caller]["if"]
    assert jobs["changes"]["outputs"][filter_name]
    # The context is the check job: skipped (passing) unless the call failed.
    assert jobs[check]["name"] == context
    assert jobs[check]["needs"] == caller
    assert jobs[check]["if"] == _CHECK_IF
    assert contract.pr_check_filter(filter_name), (
        f".github/pr-filters.yml has an empty {filter_name!r} filter")
    decide = jobs["changes"]["steps"][-1]["run"]
    assert "scripts/ci-pr-changes.py" in decide and filter_name in decide


@pytest.mark.parametrize("event, actor, cancelled, result, runs", [
    ("merge_group", "x", False, "success", False),
    ("merge_group", "x", False, "failure", True),
    ("merge_group", "x", False, "cancelled", True),
    ("merge_group", "x", False, "skipped", True),
    # A cancelled queue run must not pass as "skipped".
    ("merge_group", "x", True, "cancelled", True),
    # A newer push cancelled this run; the newer run reports.
    ("pull_request", "x", True, "cancelled", False),
    ("pull_request", "x", False, "failure", True),
    ("push", "x", False, "failure", True),
    ("push", "github-merge-queue[bot]", False, "skipped", False),
])
def test_the_unit_tests_context_fails_unless_both_suites_succeed(
        event, actor, cancelled, result, runs):
    """The job runs, and then fails, exactly when a suite did not succeed.

    Skipped satisfies a required check, so a condition that is wrongly false
    merges untested code. Evaluated, not only pinned as text (#5969)."""
    expression = QUEUE_IF["test.yml"].removeprefix("${{ ").removesuffix(" }}")
    for old, new in (("needs.*.result", "results"), ("github.event_name", "event"),
                     ("github.actor", "actor"), ("&&", "and"), ("||", "or"),
                     ("!=", "<>"), ("!", " not "), ("<>", "!=")):
        expression = expression.replace(old, new)
    assert eval(expression, {  # noqa: S307 -- the pinned constant above
        "always": lambda: True, "cancelled": lambda: cancelled,
        "contains": lambda values, value: value in values,
        "results": [result], "event": event, "actor": actor}) is runs


def test_the_unit_tests_job_covers_both_suites():
    jobs = yaml.safe_load((ROOT / ".github/workflows/test.yml").read_text())["jobs"]
    gate, suites = jobs["unit-tests"], jobs["test-suites"]
    assert gate["needs"] == "test-suites"
    assert gate["steps"][-1]["run"].rstrip().endswith("exit 1")
    assert not gate.get("continue-on-error") and not suites.get("continue-on-error")
    assert suites["strategy"]["fail-fast"] is False
    assert suites["strategy"]["matrix"] == {"include": [
        {"suite": "bats"}, {"suite": "pytest", "shard": 1}, {"suite": "pytest", "shard": 2}]}
    runs = {step.get("name"): step for step in suites["steps"]}
    for name, suite in (("Run BATS tests", "bats"), ("Run pytest tests", "pytest")):
        assert runs[name]["if"].endswith(f"matrix.suite == '{suite}'"), name
    # Both shards run pytest; what is not pytest runs once.
    for name in ("Check generated artwork", "Setup Node.js for countme",
                 "Restore countme npm cache", "Test countme collector with D1",
                 "Save countme npm cache (main only)", "Test summary"):
        assert "matrix.shard == 1" in runs[name]["if"], name
    assert runs["Run pytest tests"]["env"]["PYTEST_SHARD"] == "${{ matrix.shard }}"
    assert '--shard="$PYTEST_SHARD/2"' in runs["Run pytest tests"]["run"]
    # One artifact per shard, or the second upload fails on the name.
    for name in ("Archive Python coverage", "Archive test failure summary"):
        assert "matrix.shard" in runs[name]["with"]["name"], name
    # Tests can skip when a tool is missing, so both suites get every tool.
    assert "if" not in runs["Install test dependencies"]


def _apt_packages(workflow, job):
    """The apt packages the job's "Install test dependencies" step names."""
    doc = yaml.safe_load((ROOT / ".github/workflows" / workflow).read_text())
    run = {s.get("name"): s for s in doc["jobs"][job]["steps"]}["Install test dependencies"]["run"]
    run = run.replace("\\\n", " ")
    listed = re.search(r"packages=\(([^)]*)\)", run)
    if listed:
        return set(listed[1].split())
    install = re.search(r"apt-get install((?: +\S+)+)", run)
    return {word for word in install[1].split() if not word.startswith("-")}


def test_the_randomized_lane_installs_every_apt_tool_of_the_unit_tests():
    """It runs the same suites from its own list, so a tool added to test.yml
    alone turns the nightly red as a false "order-dependent failure" (#4103)."""
    unit = _apt_packages("test.yml", "test-suites")
    assert "librsvg2-bin" in unit
    assert unit - _apt_packages("randomized-tests.yml", "shuffled") == set()


def test_called_workflows_do_not_share_the_callers_concurrency_group():
    """A merge-queue run is never cancelled by another; only a pull request's
    run would be superseded (kept for a manual or future call)."""
    for workflow in REQUIRED_CHECKS:
        doc = yaml.safe_load((ROOT / ".github/workflows" / workflow).read_text())
        group = doc["concurrency"]["group"]
        assert "github.workflow" not in group, f"{workflow}: {group}"
        assert doc["concurrency"]["cancel-in-progress"] == (
            "${{ github.event_name == 'pull_request' }}")


def test_the_pull_request_unit_tests_context_does_not_wait_for_the_coverage_upload():
    """A called workflow finishes with its last job. test.yml's coverage-upload
    waited over 30 minutes for a runner after the suites had passed, and held
    the required context on the pull request (run 51096604787)."""
    pr = _pr_workflow()["jobs"]
    queue = yaml.safe_load((ROOT / ".github/workflows/test.yml").read_text())["jobs"]
    upload = "$/.github/workflows/coverage-upload.yml"
    assert "github.event_name != 'pull_request'" in queue["coverage-upload"]["if"]
    assert "||" not in queue["coverage-upload"]["if"]
    assert pr["unit-tests-check"]["needs"] == "test"
    assert [job for job, spec in pr.items() if "coverage-upload" in str(spec.get("needs", ""))] == []
    # Coverage still goes up on both paths, from a red suite too.
    assert queue["coverage-upload"]["uses"] == pr["coverage-upload"]["uses"] == upload
    assert pr["coverage-upload"]["needs"] == "test"
    assert pr["coverage-upload"]["if"].startswith("!cancelled() && needs.test.result != 'skipped'")


def test_lint_skips_only_prose():
    """The lint filter keeps the old paths-ignore: a PR is irrelevant only
    when every file is Markdown, under docs/, or LICENSE."""
    doc = yaml.safe_load((ROOT / ".github/pr-filters.yml").read_text())
    assert "lint" in doc["every-filters"]
    assert contract.pr_check_filter("lint") == [
        "!**/*.md", "!docs/**", "!LICENSE"]


def _queue_table() -> dict[str, set[str]]:
    """workflow file -> contexts, from docs/BRANCH-PROTECTION.md's queue table."""
    text = (ROOT / "docs/BRANCH-PROTECTION.md").read_text()
    section = text.split("## Checks that run in the merge queue\n", 1)[1].split("\n## ", 1)[0]
    table: dict[str, set[str]] = {}
    for workflow, context in re.findall(
            r"^\| `([^`]+\.ya?ml)` \| `([^`]+)` \| (?:yes|to add) \|$", section, re.MULTILINE):
        table.setdefault(workflow, set()).add(context)
    return table


def _queue_workflows(directory: Path) -> dict[str, set[str]]:
    """workflow file -> contexts of its jobs, for each merge_group workflow."""
    found = {}
    for path in sorted([*directory.glob("*.yml"), *directory.glob("*.yaml")]):
        doc = yaml.safe_load(path.read_text())
        if "merge_group" in contract.triggers(doc):
            found[path.name] = {job.get("name", job_id) for job_id, job in doc["jobs"].items()}
    return found


def _queue_table_errors(workflows, table) -> list[str]:
    errors = [f"{w} runs on merge_group and has no row" for w in sorted(set(workflows) - set(table))]
    errors += [f"{w} has a row and does not run on merge_group" for w in sorted(set(table) - set(workflows))]
    errors += [f"{w} has no job named {c!r}" for w in sorted(set(table) & set(workflows))
               for c in sorted(table[w] - workflows[w])]
    return errors


def test_every_merge_queue_workflow_has_a_documented_context():
    """A queue check nobody requires fails without stopping a merge: `Ratchet`
    failed 66 queue runs in a week and all 66 merged (tunaOS#5967)."""
    table = _queue_table()
    assert not _queue_table_errors(_queue_workflows(ROOT / ".github/workflows"), table)
    for workflow, (_, context, *_) in REQUIRED_CHECKS.items():
        assert context in table[QUEUE_ENTRY.get(workflow, workflow)]


def test_an_undocumented_merge_queue_workflow_is_reported(tmp_path):
    """Guard the check above: a new queue workflow, a dropped trigger and a
    renamed job each have to be named."""
    (tmp_path / "new.yml").write_text(
        "on:\n  merge_group:\njobs:\n  a:\n    name: New\n    steps: []\n")
    (tmp_path / "ratchet.yml").write_text(
        "on:\n  merge_group:\njobs:\n  a:\n    name: Renamed\n    steps: []\n")
    (tmp_path / "lint.yml").write_text("on:\n  push:\njobs:\n  lint:\n    steps: []\n")
    assert _queue_table_errors(
        _queue_workflows(tmp_path), {"ratchet.yml": {"Ratchet"}, "lint.yml": {"Lint"}},
    ) == ["new.yml runs on merge_group and has no row",
          "lint.yml has a row and does not run on merge_group",
          "ratchet.yml has no job named 'Ratchet'"]


def test_the_filter_match_helper_can_say_no():
    """Guard the helper: one that returned True for everything would make the
    assertion above vacuously true (tunaOS#1730)."""
    assert not _filter_matches(".github/workflows/x.yml", ["scripts/**"])
    assert _filter_matches(".github/workflows/x.yml", [".github/**"])
    assert _filter_matches(".github/workflows/x.yml", [".github/workflows/**"])
