"""Some Renovate updates merge only after the workflow that proves them passes.

The Icefish flake.lock refresh is proven by Build Icefish (every flavor's VM
tests) and the canonical/ubuntu-core-desktop pin by the Build Snapper boot
gate. A variant base image is proven by the variant's cell in Tuna PR images
(tunaOS#6085). None of these is a required check, so Renovate's platform
automerge would merge on the required checks alone. renovate.json therefore
holds them (`automerge: false`) and renovate-gated-automerge.yml arms auto-merge after the
proving workflow succeeds on the PR's head.

Falsification: drop the nix manager or its lockFileMaintenance hold, let the
UCD pin automerge, rename a proving workflow, take flake.lock or the pin file
out of that workflow's pull_request paths, stop matching the head commit, or
gate the base image of a variant that no pull request builds, and a test below
fails.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from lib.tunaos_config import parse  # noqa: E402

WORKFLOWS = ROOT / ".github" / "workflows"
SETTINGS = json.loads((ROOT / "renovate.json").read_text(encoding="utf-8"))
RULES = SETTINGS["packageRules"]
GATE_TEXT = (WORKFLOWS / "renovate-gated-automerge.yml").read_text(encoding="utf-8")
GATE = yaml.safe_load(GATE_TEXT)
UCD = "canonical/ubuntu-core-desktop"
PIN_SITES = ("build-snapper.yml",)


def _on(document: dict) -> dict:
    return document.get("on", document.get(True))


def _workflow(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def _ucd_manager() -> dict:
    found = [m for m in SETTINGS["customManagers"] if "git-refs" in "".join(m["matchStrings"])
             and any("build-snapper" in p for p in m["managerFilePatterns"])]
    assert len(found) == 1
    return found[0]


def test_the_flake_lock_is_maintained_and_held_for_the_gate() -> None:
    assert SETTINGS["nix"]["enabled"] is True
    (lock,) = [r for r in RULES if r.get("matchManagers") == ["nix"]
               and r.get("matchUpdateTypes") == ["lockFileMaintenance"]]
    assert lock["automerge"] is False
    assert "schedule" not in lock, "the preset's weekly lock-file schedule applies"
    (inputs,) = [r for r in RULES if r.get("matchManagers") == ["nix"] and r.get("enabled") is False]
    assert "lockFileMaintenance" not in inputs["matchUpdateTypes"]
    assert "digest" in inputs["matchUpdateTypes"]


def test_the_ucd_pin_of_snapper_is_tracked() -> None:
    manager = _ucd_manager()
    pattern = re.compile(manager["matchStrings"][0].replace("(?<", "(?P<"))
    for site in PIN_SITES:
        assert any(re.search(p.strip("/"), f".github/workflows/{site}") for p in manager["managerFilePatterns"])
        matches = [m.groupdict() for m in pattern.finditer((WORKFLOWS / site).read_text(encoding="utf-8"))]
        assert len(matches) == 1, site
        assert matches[0]["depName"] == UCD
        assert re.fullmatch(r"[0-9a-f]{40}", matches[0]["currentDigest"])


def test_the_ucd_pin_never_automerges_on_its_own() -> None:
    (rule,) = [r for r in RULES if r.get("matchDepNames") == [UCD]]
    assert rule["automerge"] is False
    blanket = next(i for i, r in enumerate(RULES) if r.get("automerge") is True and "digest" in r.get("matchUpdateTypes", []))
    assert RULES.index(rule) > blanket, "a later rule wins; the hold must follow the blanket automerge"


def test_the_gate_listens_to_the_proving_workflows_by_their_names() -> None:
    names = set(_on(GATE)["workflow_run"]["workflows"])
    actual = {_workflow(f)["name"] for f in ("build-icefish.yml", "build-snapper.yml", "tuna-pr-images.yml")}
    assert names == actual


def test_the_proving_workflows_run_on_the_pull_requests_they_gate() -> None:
    assert "flake.lock" in _on(_workflow("build-icefish.yml"))["pull_request"]["paths"]
    assert ".github/workflows/build-snapper.yml" in _on(_workflow("build-snapper.yml"))["pull_request"]["paths"]
    assert "tunaos.toml" in _on(_workflow("tuna-pr-images.yml"))["pull_request"]["paths"]


def test_the_gate_arms_only_the_tested_head_and_disarms_on_a_push() -> None:
    arm = GATE["jobs"]["arm"]
    assert "conclusion == 'success'" in arm["if"]
    assert "head_repository.full_name == github.repository" in arm["if"]
    script = "\n".join(step.get("run", "") for step in arm["steps"])
    assert "--match-head-commit" in script
    assert "app/renovate" in script
    disarm = GATE["jobs"]["disarm"]
    assert "--disable-auto" in "\n".join(step.get("run", "") for step in disarm["steps"])
    assert "pull_request" not in _on(GATE), "a fork PR must not reach a job with a write token"
    branches = set(_on(GATE)["push"]["branches"])
    armed = json.loads(re.search(r"fromJSON\('(\[[^']+\])'\)", arm["if"])[1])
    assert len(armed) == len(set(armed))
    assert set(armed) == branches, "arm and disarm act on the same branches"


def test_the_gated_branches_are_the_ones_renovate_opens() -> None:
    branches = set(_on(GATE)["push"]["branches"])
    (lock,) = [r for r in RULES if r.get("matchUpdateTypes") == ["lockFileMaintenance"]]
    assert f"renovate/{lock['branchTopic']}" in branches
    # Renovate's default branch for a digest update: <depNameSanitized>-digest.
    assert "renovate/" + UCD.replace("/", "-") + "-digest" in branches


def test_the_gate_never_checks_out_code() -> None:
    assert "actions/checkout" not in GATE_TEXT
    assert "download-artifact" not in GATE_TEXT


# --- Variant base images (tunaOS#6085) ---

CONFIG = parse((ROOT / "tunaos.toml").read_text(encoding="utf-8"))
BASE_PREFIX = "renovate/base-image-"
AUTOMATION_PREFIX = "automation/base-image-"
OLD, NEW = "a" * 64, "b" * 64
HEAD = "c" * 40
PIN = 'base_image = "quay.io/almalinuxorg/almalinux-bootc:10@sha256:{}"'


def _files_that_pin(reference: str) -> set[str]:
    """Files whose pin of this image and tag moves in the variant's Renovate PR."""
    listed = subprocess.run(
        ["git", "grep", "-lF", f"{reference}@sha256:", "--", ".",
         ":!.github/workflows", ":!installer-medium", ":!tests", ":!docs", ":!.spektacular"],
        cwd=ROOT, text=True, capture_output=True, check=True,
    )
    return set(listed.stdout.split())


def _provable_variants() -> set[str]:
    """Pinned variants whose whole base image PR is proven by their Tuna cell."""
    provable = set()
    for name, variant in CONFIG["variants"].items():
        reference, _, digest = variant["base_image"].partition("@")
        if not digest:
            continue
        # A held flavor selects no cell, and the run is green without a build.
        built = any(f["id"] == "tuna" and f.get("build_image") for f in variant["flavors"])
        # Another file (snapper/, toolchain/, an observation) needs another proof.
        local = all(re.fullmatch(r"tunaos\.toml|Containerfile\.\w+", f) for f in _files_that_pin(reference))
        if built and local:
            provable.add(name)
    return provable


def test_exactly_the_provable_base_images_are_gated() -> None:
    """On failure: add or remove the variant's branch in both lists of the workflow."""
    gated = {b.removeprefix(BASE_PREFIX) for b in _on(GATE)["push"]["branches"] if b.startswith(BASE_PREFIX)}
    assert gated == _provable_variants()
    assert gated, "no base image is gated"
    branches = _on(GATE)["push"]["branches"]
    bumped = {b.removeprefix(AUTOMATION_PREFIX) for b in branches if b.startswith(AUTOMATION_PREFIX)}
    assert bumped == gated, "bump-base-images.yml opens a branch for each provable variant"


def _arm(tmp_path: Path, files: list[str], diff: str, *, workflow: str = "Tuna PR images",
         branch: str = BASE_PREFIX + "albacore", head: str = HEAD, author: str = "app/renovate",
         cross: bool = False, fork_first: bool = False, closed: tuple = (), bot_token: str = "yes") -> bool:
    """Run the arm step with a stub `gh`; return whether it armed the PR."""
    prs = [{"number": 7, "headRefOid": head, "author": {"login": author}, "isCrossRepository": cross}]
    if fork_first:
        prs.insert(0, {"number": 9, "headRefOid": "e" * 40, "author": {"login": "someone"},
                       "isCrossRepository": True})
    (tmp_path / "pr.json").write_text(json.dumps(prs))
    (tmp_path / "closed.json").write_text(json.dumps([pr for pr, _ in closed]))
    for pr, closed_diff in closed:
        (tmp_path / f"{pr['number']}.diff").write_text(closed_diff)
    (tmp_path / "files").write_text("".join(f"{f}\n" for f in files))
    (tmp_path / "diff").write_text(diff)
    log = tmp_path / "merge.log"
    gh = tmp_path / "gh"
    gh.write_text(
        "#!/usr/bin/env bash\n"
        'case "$*" in\n'
        # As `gh`: the closed PRs of that head, through the step's own --jq.
        f'  "pr list"*"--state closed"*) jq --arg h "$4" \'map(select(.headRefName == $h))\' {tmp_path}/closed.json'
        ' | jq -r "${@: -1}" ;;\n'
        f'  "pr list"*) cat {tmp_path}/pr.json ;;\n'
        f'  "pr diff 7") cat {tmp_path}/diff ;;\n'
        f'  "pr diff"*) cat {tmp_path}/"$3".diff ;;\n'
        f'  "pr merge"*) echo "$*" >>{log} ;;\n'
        f'  api\\ *) cat {tmp_path}/files ;;\n'
        "  *) exit 9 ;;\n"
        "esac\n"
    )
    gh.chmod(0o755)
    (step,) = GATE["jobs"]["arm"]["steps"]
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "GH_REPO": "o/r", "WORKFLOW": workflow,
           "BRANCH": branch, "SHA": HEAD, "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md"),
           "HAS_BOT_TOKEN": bot_token}
    result = subprocess.run(["bash", "-c", step["run"]], env=env, text=True, capture_output=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    return log.exists() and f"--match-head-commit {HEAD}" in log.read_text()


def test_without_a_bot_token_the_pr_is_left_for_a_person(tmp_path: Path) -> None:
    # An entry the Actions token adds to the merge queue gets no check run, and
    # the head of the queue then holds every PR behind it.
    diff = BUMP
    assert _arm(tmp_path, ["tunaos.toml"], diff)
    (tmp_path / "merge.log").unlink()
    assert not _arm(tmp_path, ["tunaos.toml"], diff, bot_token="")


def test_the_arm_step_uses_the_bot_token() -> None:
    (step,) = GATE["jobs"]["arm"]["steps"]
    assert step["env"]["GH_TOKEN"].startswith("${{ secrets.BST_BOT_TOKEN || secrets.BOT_TOKEN")


def _diff(*pairs: tuple[str, str]) -> str:
    body = "".join(f"-{old}\n+{new}\n" for old, new in pairs)
    return f"diff --git a/tunaos.toml b/tunaos.toml\n--- a/tunaos.toml\n+++ b/tunaos.toml\n@@ -1 +1 @@\n{body}"


BUMP = _diff((PIN.format(OLD), PIN.format(NEW)))


@pytest.mark.parametrize("files", [["tunaos.toml"], ["Containerfile.arch", "tunaos.toml"]])
def test_a_digest_bump_with_a_green_build_is_armed(tmp_path: Path, files: list[str]) -> None:
    assert _arm(tmp_path, files, BUMP)


@pytest.mark.parametrize("files", [
    ["Containerfile.arch"], ["snapper/Containerfile", "tunaos.toml"], ["build_scripts/lib.sh", "tunaos.toml"],
])
def test_other_files_are_not_armed(tmp_path: Path, files: list[str]) -> None:
    assert not _arm(tmp_path, files, BUMP)


@pytest.mark.parametrize("diff", [
    _diff((PIN.format(OLD), PIN.format(NEW).replace(":10@", ":9@"))),
    _diff((PIN.format(OLD), PIN.format(NEW)), ("soak_days = 7", "soak_days = 0")),
    _diff((f'evidence = "sha256:{OLD}"', f'evidence = "sha256:{NEW}"')),
    BUMP + '+remove = ["sudo"]\n',
    "",
])
def test_a_change_other_than_the_digest_is_not_armed(tmp_path: Path, diff: str) -> None:
    assert not _arm(tmp_path, ["tunaos.toml"], diff)


@pytest.mark.parametrize("change", [
    {"head": "d" * 40}, {"author": "someone"}, {"workflow": "Build Snapper"},
    {"branch": "renovate/icefish-flake-lock"},
])
def test_a_wrong_head_author_workflow_or_branch_is_not_armed(tmp_path: Path, change: dict[str, str]) -> None:
    assert not _arm(tmp_path, ["tunaos.toml"], BUMP, **change)


def test_a_bump_workflow_branch_is_armed_for_any_author_of_this_repository(tmp_path: Path) -> None:
    assert _arm(tmp_path, ["tunaos.toml"], BUMP, branch=AUTOMATION_PREFIX + "albacore", author="bot")


@pytest.mark.parametrize("change", [
    {"cross": True}, {"head": "d" * 40}, {"workflow": "Build Snapper"}, {"workflow": "Build Icefish"},
])
def test_a_wrong_bump_workflow_pr_is_not_armed(tmp_path: Path, change: dict) -> None:
    files = ["flake.lock"] if change.get("workflow") == "Build Icefish" else ["tunaos.toml"]
    assert not _arm(tmp_path, files, BUMP, branch=AUTOMATION_PREFIX + "albacore", author="bot", **change)


def test_a_bump_workflow_pr_with_other_changes_is_not_armed(tmp_path: Path) -> None:
    diff = BUMP + '+remove = ["sudo"]\n'
    assert not _arm(tmp_path, ["tunaos.toml"], diff, branch=AUTOMATION_PREFIX + "albacore", author="bot")


@pytest.mark.parametrize("branch", [BASE_PREFIX + "albacore", AUTOMATION_PREFIX + "albacore"])
def test_a_fork_pr_of_the_same_branch_name_does_not_block_arming(tmp_path: Path, branch: str) -> None:
    assert _arm(tmp_path, ["tunaos.toml"], BUMP, branch=branch, fork_first=True)


def test_a_fork_pr_of_the_same_branch_name_does_not_block_disarming(tmp_path: Path) -> None:
    (tmp_path / "pr.json").write_text(json.dumps([
        {"number": 9, "autoMergeRequest": None, "isCrossRepository": True},
        {"number": 7, "autoMergeRequest": {}, "isCrossRepository": False}]))
    log = tmp_path / "merge.log"
    gh = tmp_path / "gh"
    gh.write_text(
        "#!/usr/bin/env bash\n"
        'case "$1 $2" in\n'
        f'  "pr list") cat {tmp_path}/pr.json ;;\n'
        f'  "pr merge") echo "$*" >>{log} ;;\n'
        "  *) exit 9 ;;\n"
        "esac\n"
    )
    gh.chmod(0o755)
    (step,) = GATE["jobs"]["disarm"]["steps"]
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "BRANCH": AUTOMATION_PREFIX + "albacore",
           "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md")}
    subprocess.run(["bash", "-c", step["run"]], env=env, check=True)
    assert log.read_text() == "pr merge 7 --disable-auto\n"


def _closed(branch: str, *, digest: str = NEW, title: str = "chore(deps): update", fork: bool = False) -> tuple:
    pr = {"number": 8, "headRefName": branch, "title": title, "isCrossRepository": fork}
    return pr, _diff((PIN.format(OLD), PIN.format(digest)))


@pytest.mark.parametrize("closed_prefix", [BASE_PREFIX, AUTOMATION_PREFIX])
@pytest.mark.parametrize("prefix", [BASE_PREFIX, AUTOMATION_PREFIX])
def test_a_digest_of_a_closed_or_merged_pr_is_not_armed(tmp_path: Path, prefix: str, closed_prefix: str) -> None:
    assert not _arm(tmp_path, ["tunaos.toml"], BUMP, branch=prefix + "albacore",
                    closed=(_closed(closed_prefix + "albacore"),))


@pytest.mark.parametrize("change", [
    {"digest": "d" * 64}, {"fork": True}, {"title": "chore(deps): update - autoclosed"},
])
def test_an_unrelated_closed_pr_does_not_block_arming(tmp_path: Path, change: dict) -> None:
    assert _arm(tmp_path, ["tunaos.toml"], BUMP, closed=(_closed(AUTOMATION_PREFIX + "albacore", **change),))
