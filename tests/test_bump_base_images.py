"""Provable base images bump without Renovate's PR limit (tunaOS#6085).

The script runs against a fake registry, and the workflow's shell steps run
against a stub `gh` and a local git remote.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from test_renovate_gated_automerge import _provable_variants  # noqa: E402

SPEC = importlib.util.spec_from_file_location("bump_base_images", ROOT / "scripts/bump-base-images.py")
bump = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bump)

WORKFLOW = ROOT / ".github/workflows/bump-base-images.yml"
OLD, NEW = "sha256:" + "a" * 64, "sha256:" + "b" * 64
IMAGE = "quay.io/o/image:10"


class FakeRegistry:
    def __init__(self, digest=NEW, architectures=("amd64", "arm64"), index=True):
        self.digest, self.architectures, self.index = digest, architectures, index

    def get(self, registry, path, repo):
        if path.startswith("blobs/"):
            return {}, json.dumps({"architecture": self.architectures[0]}).encode()
        document = {"config": {"digest": "sha256:c"}}
        if self.index:
            document = {"manifests": [{"platform": {"os": "linux", "architecture": a}}
                                      for a in self.architectures]}
        return {"Docker-Content-Digest": self.digest}, json.dumps(document).encode()


def _repo(tmp_path: Path, *, built: bool = True, extra: str = "", platforms=("linux/amd64", "linux/arm64")) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "tunaos.toml").write_text(
        f'[variants.one]\nbase_image = "{IMAGE}@{OLD}"\nplatforms = {json.dumps(list(platforms))}\n'
        f'[[variants.one.flavors]]\nid = "tuna"\nbuild_image = {str(built).lower()}\n')
    (root / "Containerfile.one").write_text(f'ARG BASE_IMAGE="{IMAGE}@{OLD}"\n')
    if extra:
        (root / extra).parent.mkdir(parents=True, exist_ok=True)
        (root / extra).write_text(f"FROM {IMAGE}@{OLD}\n")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    return root


def test_the_repository_selects_the_gated_variants() -> None:
    assert set(bump.provable(ROOT)) == _provable_variants()


def test_a_stale_pin_is_listed_and_moved_everywhere(tmp_path: Path) -> None:
    root = _repo(tmp_path, extra="docs/note.md")
    assert bump.stale(root, FakeRegistry()) == (["one"], [])
    assert bump.update(root, "one", FakeRegistry())
    for name in ("tunaos.toml", "Containerfile.one"):
        assert f"{IMAGE}@{NEW}" in (root / name).read_text()
    assert OLD in (root / "docs/note.md").read_text()


def test_a_current_pin_is_left_alone(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    assert bump.stale(root, FakeRegistry(digest=OLD)) == ([], [])
    assert not bump.update(root, "one", FakeRegistry(digest=OLD))


@pytest.mark.parametrize("options", [{"built": False}, {"extra": "snapper/Containerfile"}])
def test_an_unprovable_variant_is_refused(tmp_path: Path, options: dict) -> None:
    root = _repo(tmp_path, **options)
    assert bump.stale(root, FakeRegistry()) == ([], [])
    with pytest.raises(ValueError, match="not provable"):
        bump.update(root, "one", FakeRegistry())


@pytest.mark.parametrize("registry", [
    FakeRegistry(architectures=("amd64",)),
    FakeRegistry(architectures=("amd64",), index=False),
    FakeRegistry(digest=""),
])
def test_a_tag_that_lacks_a_platform_or_digest_is_refused(tmp_path: Path, registry) -> None:
    root = _repo(tmp_path)
    with pytest.raises(ValueError):
        bump.update(root, "one", registry)
    assert OLD in (root / "tunaos.toml").read_text()


def test_a_single_manifest_of_the_only_platform_is_accepted(tmp_path: Path) -> None:
    root = _repo(tmp_path, platforms=("linux/amd64",))
    assert bump.update(root, "one", FakeRegistry(architectures=("amd64",), index=False))


def test_one_unreadable_image_does_not_hide_the_others(tmp_path: Path) -> None:
    class OneDown(FakeRegistry):
        def get(self, registry, path, repo):
            if repo == "o/image":
                raise OSError("registry down")
            return super().get(registry, path, repo)

    root = _repo(tmp_path)
    with (root / "tunaos.toml").open("a") as config:
        config.write(f'[variants.two]\nbase_image = "quay.io/o/other:10@{OLD}"\nplatforms = ["linux/amd64"]\n'
                     '[[variants.two.flavors]]\nid = "tuna"\nbuild_image = true\n')
    names, errors = bump.stale(root, OneDown())
    assert names == ["two"]
    assert [str(e) for e in errors] == ["registry down"]


@pytest.mark.parametrize(("registry", "status"), [
    (FakeRegistry(digest=OLD), 0),
    (FakeRegistry(architectures=("amd64",)), 1),
])
def test_list_exits_nonzero_when_a_tag_cannot_be_checked(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, registry, status: int) -> None:
    monkeypatch.setattr(bump, "ROOT", _repo(tmp_path))
    monkeypatch.setattr(bump.age, "Registry", lambda: registry)
    monkeypatch.setattr(sys, "argv", ["bump-base-images.py", "--list"])
    assert bump.main() == status


# --- the workflow ---

def _job() -> dict:
    (job,) = yaml.safe_load(WORKFLOW.read_text())["jobs"].values()
    return job


def _push_step() -> dict:
    (step,) = [s for s in _job()["steps"] if "git push" in s.get("run", "")]
    return step


def test_only_the_push_step_reads_a_token() -> None:
    document = yaml.safe_load(WORKFLOW.read_text())
    assert document["permissions"] == {}
    assert _job()["permissions"] == {"contents": "write", "pull-requests": "write"}
    (checkout,) = [s for s in _job()["steps"] if str(s.get("uses", "")).startswith("actions/checkout@")]
    assert checkout["with"] == {"persist-credentials": False}
    push = _push_step()
    readers = [s for s in _job()["steps"] if "secrets." in yaml.safe_dump(s) or "github.token" in yaml.safe_dump(s)]
    assert readers == [push]
    assert push["if"] == "github.event.repository.default_branch == github.ref_name"
    assert push["run"].index("gh auth setup-git") < push["run"].index("git push")
    assert "scripts/" not in push["run"], "no repository code runs with the token"
    assert "gh pr merge" not in push["run"], "only the gate arms auto-merge"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, text=True, capture_output=True).stdout.strip()


BRANCH = "automation/base-image-one"
RENOVATE = "renovate/base-image-one"
BOT = "41898282+github-actions[bot]@users.noreply.github.com"


def _pr(number: int = 7, *, branch: str = BRANCH, digest: str = NEW, fork: bool = False,
        title: str = "chore(deps): update one base image", authors: tuple = (BOT,)) -> dict:
    return {"number": number, "headRefName": branch, "isCrossRepository": fork, "title": title,
            "commits": [{"authors": [{"email": email}]} for email in authors],
            "diff": f'-base_image = "{IMAGE}@{OLD}"\n+base_image = "{IMAGE}@{digest}"\n'}


def _publish(tmp_path: Path, root: Path, *, open_prs: tuple = (), closed_prs: tuple = ()) -> str:
    """Run the push step with a stub `gh`; return the gh calls that write.

    The stub applies `--jq` as `gh` does, so the step's own filters are tested.
    As for `gh pr list`, the closed state holds the merged PRs too, and a PR
    keeps its diff after its branch is deleted.
    """
    log = tmp_path / "gh.log"
    log.write_text("")
    stub = tmp_path / "bin"
    stub.mkdir(exist_ok=True)
    (tmp_path / "open.json").write_text(json.dumps(list(open_prs)))
    (tmp_path / "closed.json").write_text(json.dumps(list(closed_prs)))
    for pr in (*open_prs, *closed_prs):
        (tmp_path / f"{pr['number']}.diff").write_text(pr["diff"])
        (tmp_path / f"{pr['number']}.json").write_text(json.dumps(pr))
    (stub / "gh").write_text(
        "#!/usr/bin/env bash\n"
        "set -eu\n"
        "filter=. head=\n"
        "args=(\"$@\")\n"
        "for ((i = 0; i < $#; i++)); do\n"
        '  [[ ${args[i]} == --jq ]] && filter=${args[i+1]}\n'
        '  [[ ${args[i]} == --head ]] && head=${args[i+1]}\n'
        "done\n"
        "list() { jq --arg h \"$head\" 'map(select(.headRefName == $h))' \"$1\" | jq -r \"$filter\"; }\n"
        'case "$*" in\n'
        f'  "pr list"*"--state open"*) list {tmp_path}/open.json ;;\n'
        f'  "pr list"*"--state closed"*) list {tmp_path}/closed.json ;;\n'
        f'  "pr diff"*) cat {tmp_path}/"$3".diff ;;\n'
        f'  "pr view"*) jq -r "$filter" {tmp_path}/"$3".json ;;\n'
        f'  "pr create"*) echo "$*" >>{log} ;;\n'
        '  "auth setup-git") ;;\n'
        "  *) exit 9 ;;\n"
        "esac\n")
    (stub / "gh").chmod(0o755)
    env = {**os.environ, "PATH": f"{stub}:{os.environ['PATH']}", "RUNNER_TEMP": str(tmp_path),
           "GITHUB_SHA": _git(root, "rev-parse", "main"), "HAS_BOT_TOKEN": "yes", "DEFAULT_BRANCH": "main"}
    result = subprocess.run(["bash", "-c", _push_step()["run"]], cwd=root, env=env, text=True,
                            capture_output=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    _git(root, "checkout", "-q", "main")
    return log.read_text()


def _patch(tmp_path: Path, root: Path, digest: str = NEW) -> None:
    assert bump.update(root, "one", FakeRegistry(digest=digest))
    (tmp_path / "bumps").mkdir(exist_ok=True)
    (tmp_path / "bumps/one.patch").write_text(_git(root, "diff") + "\n")
    _git(root, "checkout", "-q", "--", ".")


@pytest.fixture
def checkout(tmp_path: Path) -> tuple[Path, Path]:
    """A repository with a patch to publish, and its remote."""
    root = _repo(tmp_path)
    remote = tmp_path / "remote.git"
    _git(tmp_path, "init", "-q", "--bare", str(remote))
    for args in (("checkout", "-q", "-b", "main"), ("config", "user.name", "t"),
                 ("config", "user.email", "t@example.invalid"), ("commit", "-qm", "base"),
                 ("remote", "add", "origin", str(remote))):
        _git(root, *args)
    _patch(tmp_path, root)
    return root, remote


def _branches(remote: Path) -> str:
    return _git(remote, "branch", "--list", BRANCH)


def test_the_push_step_publishes_once_per_digest(tmp_path: Path, checkout, monkeypatch: pytest.MonkeyPatch) -> None:
    root, remote = checkout
    assert f"--head {BRANCH}" in _publish(tmp_path, root)
    head = _git(remote, "rev-parse", BRANCH)
    assert NEW in _git(remote, "show", f"{BRANCH}:tunaos.toml")

    # The same digest again: no push, and no second PR. The later commit date
    # gives a push away.
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2001-01-01T00:00:00Z")
    assert _publish(tmp_path, root, open_prs=(_pr(),)) == ""
    # A fork's branch of the same name is not this repository's PR.
    fork = _pr(number=9, fork=True)
    assert "pr create" in _publish(tmp_path, root, open_prs=(fork,))
    assert "pr create" in _publish(tmp_path, root, closed_prs=(fork,))
    assert _publish(tmp_path, root, open_prs=(fork, _pr())) == ""
    assert "pr create" in _publish(tmp_path, root), "the PR was never opened"
    assert _git(remote, "rev-parse", BRANCH) == head


@pytest.mark.parametrize("branch_deleted", [False, True])
@pytest.mark.parametrize("branch", [BRANCH, RENOVATE])
def test_a_digest_of_a_closed_or_merged_pr_is_not_proposed_again(
        tmp_path: Path, checkout, branch: str, branch_deleted: bool) -> None:
    root, remote = checkout
    _publish(tmp_path, root)
    if branch_deleted:
        _git(remote, "branch", "-q", "-D", BRANCH)
    before = _branches(remote)
    assert _publish(tmp_path, root, closed_prs=(_pr(branch=branch),)) == ""
    assert _branches(remote) == before


def test_a_newer_digest_is_proposed_after_a_close(tmp_path: Path, checkout) -> None:
    root, remote = checkout
    newer = "sha256:" + "d" * 64
    _patch(tmp_path, root, newer)
    closed = (_pr(), _pr(8, branch=RENOVATE))
    assert "pr create" in _publish(tmp_path, root, closed_prs=closed)
    assert newer in _git(remote, "show", f"{BRANCH}:tunaos.toml")


def test_a_pr_that_renovate_closed_itself_is_no_rejection(tmp_path: Path, checkout) -> None:
    root, _ = checkout
    closed = _pr(branch=RENOVATE, title="chore(deps): update base image - autoclosed")
    assert "pr create" in _publish(tmp_path, root, closed_prs=(closed,))


def test_an_open_pr_with_the_commits_of_a_person_is_not_overwritten(tmp_path: Path, checkout) -> None:
    root, remote = checkout
    _publish(tmp_path, root)
    head = _git(remote, "rev-parse", BRANCH)
    newer = "sha256:" + "d" * 64
    _patch(tmp_path, root, newer)
    edited = _pr(authors=(BOT, "person@example.invalid"))
    assert _publish(tmp_path, root, open_prs=(edited,)) == ""
    assert _git(remote, "rev-parse", BRANCH) == head
    assert _publish(tmp_path, root, open_prs=(_pr(),)) == ""
    assert newer in _git(remote, "show", f"{BRANCH}:tunaos.toml"), "the bot's own PR is updated"


@pytest.mark.parametrize("status", [0, 1])
def test_a_tag_that_cannot_be_checked_fails_the_run(tmp_path: Path, status: int) -> None:
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts/bump-base-images.py").write_text(f"raise SystemExit({status})\n")
    (step,) = [s for s in _job()["steps"] if s.get("id") == "patches"]
    output = tmp_path / "output"
    env = {**os.environ, "RUNNER_TEMP": str(tmp_path), "GITHUB_OUTPUT": str(output)}
    subprocess.run(["bash", "-c", step["run"]], cwd=tmp_path, env=env, check=True)
    assert output.read_text() == f"failed={'true' if status else 'false'}\n"
