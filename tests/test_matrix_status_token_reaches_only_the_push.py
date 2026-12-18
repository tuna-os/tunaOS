"""The Matrix Status refresh gives its bot token to the push step only.

The publish job of matrix-status.yml pushes `automation/matrix-status` and
opens the refresh PR with the organisation's bot token, so the PR's required
checks run and auto-merge lands it. Two facts keep that token and that PR
narrow:

* The checkout stores no token. `actions/checkout` with a `token:` and
  `persist-credentials: true` writes the token to `.git/config`, where every
  later step of the job can read it. The steps between the checkout and the
  push install a package from PyPI and run the generators. None of them
  writes to the repository.
* Only a run on the default branch publishes. The pushed branch is cut from the
  checked-out ref (`git checkout -b`), so a manual run on another branch
  would carry that branch's commits into a PR named "docs: refresh matrix
  status" with auto-merge armed.

Falsification: structural. With `token:` or `persist-credentials: true` back
on the publish checkout, the first test fails. A bot secret in any other step
fails the second. Without `gh auth setup-git` before the push the third
fails, and without the default-branch condition the fourth.
"""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "matrix-status.yml"
BOT_SECRETS = ("BST_BOT_TOKEN", "BOT_TOKEN")
# The form the repository already uses for publish steps
# (weekly-desktop-screenshots.yml, installer-smoke.yml, scorecard.yml). It
# follows a fork's default branch, which a literal refs/heads/main does not.
DEFAULT_BRANCH = "github.event.repository.default_branch == github.ref_name"


def _publish_steps() -> list[dict]:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["publish"]["steps"]


def _push_step() -> dict:
    steps = [s for s in _publish_steps() if "git push" in str(s.get("run", ""))]
    assert len(steps) == 1, [s.get("name") for s in steps]
    return steps[0]


def test_the_publish_checkout_stores_no_token():
    checkouts = [
        s for s in _publish_steps() if str(s.get("uses", "")).startswith("actions/checkout@")
    ]
    assert checkouts, "the publish job has no checkout"
    for step in checkouts:
        options = step.get("with") or {}
        assert options.get("persist-credentials") is False, options
        assert "token" not in options, options


def test_only_the_push_step_reads_a_bot_secret():
    push = _push_step()
    readers = [
        step.get("name") or step.get("uses")
        for step in _publish_steps()
        if any(secret in yaml.safe_dump(step) for secret in BOT_SECRETS)
    ]
    assert readers == [push["name"]], readers


def test_the_push_step_gives_git_its_own_credential():
    push = _push_step()
    assert any(secret in str(push["env"]["GH_TOKEN"]) for secret in BOT_SECRETS), push["env"]
    run = push["run"]
    assert "gh auth setup-git" in run, "git has no credential for the push"
    assert run.index("gh auth setup-git") < run.index("git push")


def test_only_a_run_on_the_default_branch_publishes():
    assert DEFAULT_BRANCH in str(_push_step().get("if", ""))
