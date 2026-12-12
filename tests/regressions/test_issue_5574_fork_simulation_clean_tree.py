"""tunaOS#5574: fork simulation must commit its act uses: rewrite before running.

PR #5272 rewrote same-repository ``uses: $/...`` references to ``./...`` in
``scripts/run-fork-simulation.sh``'s throwaway clone so ``act`` could load
``matrix-status.yml``, but only staged ``.github/workflows/${workflow}``.
Every other modified workflow and composite action stayed unstaged in the
working tree, which ``act`` copies into the job container. In scheduled run
47928623278 (2026-12-07), ``just-fix.yml`` ran ``git status --porcelain`` for
``same-repo-contributor`` and ``renovate``, reported those uncommitted
rewrites as formatting drift, and failed both personas.

This test runs ``scripts/run-fork-simulation.sh`` against a throwaway git
repository containing ``uses: $/...`` references and a stub ``act`` that
executes ``just-fix.yml``'s dirty-tree check (``git add -A -N && git status
--porcelain``). Every persona must pass with a clean tree before formatting
and a synthetic PR diff (``HEAD^..HEAD``) limited to the simulated workflow
and probe script.

Falsification: behavioural. Reverting the commit step in
``scripts/run-fork-simulation.sh`` leaves the ``$/`` -> ``./`` rewrites
unstaged, causing ``just-fix.yml``'s clean-tree check to fail for
``same-repo-contributor`` and ``renovate``.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUN_SCRIPT = ROOT / "scripts" / "run-fork-simulation.sh"
SIM_SCRIPT = ROOT / "scripts" / "fork-simulation.py"
FIXTURE_SCRIPT = ROOT / "scripts" / "fork-simulation-gh"

FAKE_ACT = r"""#!/usr/bin/env python3
import json
import os
import re
import subprocess
import sys
from pathlib import Path

args = sys.argv[1:]
workflow_path = args[args.index("--workflows") + 1]
event_path = args[args.index("--eventpath") + 1]
container_opts = args[args.index("--container-options") + 1]

match = re.search(r"--volume=([^:\s]+):/run/fork-simulation-audit", container_opts)
assert match, f"missing audit mount in {container_opts!r}"
audit_dir = Path(match.group(1))

workflow = Path(workflow_path).name
event = json.loads(Path(event_path).read_text(encoding="utf-8"))
persona = event["pull_request"]["head"]["ref"].split("/", 1)[1]
repo = event["repository"]["full_name"]

# Every $/ reference must have been rewritten for act.
for directory in (Path(".github/workflows"), Path(".github/actions")):
    for yml in directory.rglob("*.y*ml"):
        assert "uses: $/" not in yml.read_text(encoding="utf-8"), f"unrewritten $/ in {yml}"

# The synthetic PR diff itself should touch only the simulated workflow (and
# probe script for just-fix.yml:first-time-external), not unrelated actions.
changed = subprocess.check_output(
    ["git", "diff", "--name-only", "HEAD^", "HEAD"], text=True
).splitlines()
expected_changed = {f".github/workflows/{workflow}"}
if f"{workflow}:{persona}" == "just-fix.yml:first-time-external":
    expected_changed.add("fork-simulation-probe.sh")
assert set(changed) == expected_changed, (
    f"unexpected synthetic PR diff for {workflow}:{persona}: {changed}"
)

api_log = audit_dir / "api.log"
if f"{workflow}:{persona}" == "pr-nudges.yml:same-repo-contributor":
    api_log.write_text(
        f"GET\trepos/{repo}/pulls/1/files\n"
        f"GET\trepos/{repo}/issues/1/comments\n"
        f"POST\trepos/{repo}/issues/1/comments\n",
        encoding="utf-8",
    )
elif f"{workflow}:{persona}" == "drop-bot-review-requests.yml:renovate":
    api_log.write_text(
        f"GET\trepos/{repo}/pulls/1\n"
        f"DELETE\trepos/{repo}/pulls/1/requested_reviewers\n",
        encoding="utf-8",
    )

if workflow == "just-fix.yml":
    # Simulate `just fix` reformatting an unformatted shell probe if present.
    probe = Path("fork-simulation-probe.sh")
    if probe.is_file():
        probe.write_text("#!/usr/bin/env bash\nif true; then echo probe; fi\n", encoding="utf-8")

    # Mirror just-fix.yml's "Report formatting changes" step.
    subprocess.run(["git", "add", "-A", "-N"], check=True)
    porcelain = subprocess.check_output(["git", "status", "--porcelain"], text=True)
    if porcelain.strip():
        diff = subprocess.check_output(["git", "--no-pager", "diff"], text=True)
        (audit_dir / "summary.md").write_text(
            f"### Formatting changes needed\n\n```diff\n{diff}```\n",
            encoding="utf-8",
        )
        print("### Formatting changes needed")
        sys.exit(1)
"""


def _init_workspace(ws: Path) -> None:
    (ws / "scripts").mkdir(parents=True)
    shutil.copy2(RUN_SCRIPT, ws / "scripts" / "run-fork-simulation.sh")
    shutil.copy2(SIM_SCRIPT, ws / "scripts" / "fork-simulation.py")
    shutil.copy2(FIXTURE_SCRIPT, ws / "scripts" / "fork-simulation-gh")

    workflows = ws / ".github" / "workflows"
    actions = ws / ".github" / "actions"
    (actions / "prepare-config").mkdir(parents=True)
    (actions / "setup-tunaos").mkdir(parents=True)
    workflows.mkdir(parents=True)

    (actions / "prepare-config" / "action.yml").write_text(
        "name: prepare-config\nruns:\n  using: composite\n  steps: []\n",
        encoding="utf-8",
    )
    (actions / "setup-tunaos" / "action.yml").write_text(
        "name: setup-tunaos\nruns:\n  using: composite\n  steps:\n    - uses: $/.github/actions/prepare-config\n",
        encoding="utf-8",
    )
    for name in ("drop-bot-review-requests.yml", "just-fix.yml", "pr-nudges.yml"):
        (workflows / name).write_text(
            f"name: {name}\non:\n  pull_request:\njobs:\n  test:\n    runs-on: ubuntu-latest\n    permissions:\n      contents: read\n    steps: []\n",
            encoding="utf-8",
        )
    (workflows / "matrix-status.yml").write_text(
        "name: Matrix Status\non:\n  pull_request:\njobs:\n  regenerate:\n    runs-on: ubuntu-latest\n    permissions:\n      contents: read\n    steps:\n      - uses: $/.github/actions/prepare-config\n",
        encoding="utf-8",
    )

    subprocess.run(["git", "init", "--quiet"], cwd=ws, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=ws, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=ws, check=True)
    subprocess.run(["git", "add", "-A"], cwd=ws, check=True)
    subprocess.run(["git", "commit", "--quiet", "-m", "init"], cwd=ws, check=True)


def test_fork_simulation_commits_uses_rewrite_for_clean_tree(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    _init_workspace(ws)

    bindir = tmp_path / "bin"
    bindir.mkdir()
    act = bindir / "act"
    act.write_text(FAKE_ACT, encoding="utf-8")
    act.chmod(0o755)

    runner_temp = tmp_path / "runner_temp"
    runner_temp.mkdir()
    results = tmp_path / "results.tsv"

    env = {
        **os.environ,
        "PATH": f"{bindir}:{os.environ['PATH']}",
        "GITHUB_WORKSPACE": str(ws),
        "RUNNER_TEMP": str(runner_temp),
        "SIMULATION_GITHUB_TOKEN": "synthetic-token",
        "REPOSITORY": "tuna-os/tunaos",
        "ACT_IMAGE": "ghcr.io/catthehacker/ubuntu:act-22.04@sha256:0000",
        "RESULTS_FILE": str(results),
    }

    proc = subprocess.run(
        [
            str(ws / "scripts" / "run-fork-simulation.sh"),
            "first-time-external",
            "same-repo-contributor",
            "renovate",
        ],
        cwd=ws,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"

    rows = [line.split("\t") for line in results.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 12, rows
    failed = [row for row in rows if row[2] != "pass"]
    assert not failed, f"unexpected simulation failures: {failed}\nstdout:\n{proc.stdout}"
