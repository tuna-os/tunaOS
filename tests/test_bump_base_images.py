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
    assert bump.stale(root, FakeRegistry()) == ["one"]
    assert bump.update(root, "one", FakeRegistry())
    for name in ("tunaos.toml", "Containerfile.one"):
        assert f"{IMAGE}@{NEW}" in (root / name).read_text()
    assert OLD in (root / "docs/note.md").read_text()


def test_a_current_pin_is_left_alone(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    assert bump.stale(root, FakeRegistry(digest=OLD)) == []
    assert not bump.update(root, "one", FakeRegistry(digest=OLD))


@pytest.mark.parametrize("options", [{"built": False}, {"extra": "snapper/Containerfile"}])
def test_an_unprovable_variant_is_refused(tmp_path: Path, options: dict) -> None:
    root = _repo(tmp_path, **options)
    assert bump.stale(root, FakeRegistry()) == []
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
    assert bump.stale(root, OneDown()) == ["two"]


def test_it_fails_when_no_image_can_be_read(tmp_path: Path) -> None:
    class Down:
        def get(self, *_):
            raise OSError("registry down")

    with pytest.raises(OSError):
        bump.stale(_repo(tmp_path), Down())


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


def _pr(number: int = 7, head: str = "", fork: bool = False) -> dict:
    return {"number": number, "headRefOid": head, "isCrossRepository": fork}


def _publish(tmp_path: Path, root: Path, *, open_prs: tuple = (), closed_prs: tuple = ()) -> str:
    """Run the push step with a stub `gh`; return the gh calls that write.

    The stub applies `--jq` as `gh` does, so the step's own filter is tested.
    """
    log = tmp_path / "gh.log"
    log.write_text("")
    stub = tmp_path / "bin"
    stub.mkdir(exist_ok=True)
    (tmp_path / "open.json").write_text(json.dumps(list(open_prs)))
    (tmp_path / "closed.json").write_text(json.dumps(list(closed_prs)))
    (stub / "gh").write_text(
        "#!/usr/bin/env bash\n"
        "answer() {\n"
        '  file=$1; shift; filter=.\n'
        '  while (($#)); do [[ $1 == --jq ]] && filter=$2; shift; done\n'
        '  jq -r "$filter" "$file"\n'
        "}\n"
        'case "$*" in\n'
        f'  "pr list"*"--state open"*) answer {tmp_path}/open.json "$@" ;;\n'
        f'  "pr list"*"--state closed"*) answer {tmp_path}/closed.json "$@" ;;\n'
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


def test_the_push_step_publishes_once_per_digest(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _repo(tmp_path)
    remote = tmp_path / "remote.git"
    _git(tmp_path, "init", "-q", "--bare", str(remote))
    for args in (("checkout", "-q", "-b", "main"), ("config", "user.name", "t"),
                 ("config", "user.email", "t@example.invalid"), ("commit", "-qm", "base"),
                 ("remote", "add", "origin", str(remote))):
        _git(root, *args)
    (tmp_path / "bumps").mkdir()
    assert bump.update(root, "one", FakeRegistry())
    (tmp_path / "bumps/one.patch").write_text(_git(root, "diff") + "\n")
    _git(root, "checkout", "-q", "--", ".")
    branch = "automation/base-image-one"

    assert f"--head {branch}" in _publish(tmp_path, root)
    head = _git(remote, "rev-parse", branch)
    assert NEW in _git(remote, "show", f"{branch}:tunaos.toml")

    # The same digest again: no push, and no second PR. The later commit date
    # gives a push away.
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2001-01-01T00:00:00Z")
    assert _publish(tmp_path, root, open_prs=(_pr(),)) == ""
    assert _publish(tmp_path, root, closed_prs=(_pr(head=head),)) == "", "a person closed it"
    # A fork's branch of the same name is not this repository's PR.
    fork = _pr(number=9, head=head, fork=True)
    assert "pr create" in _publish(tmp_path, root, open_prs=(fork,))
    assert "pr create" in _publish(tmp_path, root, closed_prs=(fork,))
    assert _publish(tmp_path, root, open_prs=(fork, _pr())) == ""
    assert "pr create" in _publish(tmp_path, root), "the PR was never opened"
    assert _git(remote, "rev-parse", branch) == head
