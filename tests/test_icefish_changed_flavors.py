"""A pull request or a push builds only the Icefish flavors whose derivations change."""
from __future__ import annotations

import importlib.util
import json
import re
import subprocess
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("icefish_changed", ROOT / "scripts/icefish-changed-flavors.py")
script = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(script)
JOBS = yaml.safe_load((ROOT / ".github/workflows/build-icefish.yml").read_text())["jobs"]


def fake_nix(monkeypatch, trees):
    """trees: {tree name: {output name: derivation path}}; None breaks a tree."""
    def run(command, **_):
        assert command[:5] == ["nix", "eval", "--json", "--impure", "--expr"]
        tree = re.search(r'getFlake "path:[^"?]*/(\w+)[?"]', command[5]).group(1)
        if trees[tree] is None:
            raise subprocess.CalledProcessError(1, command)
        names = re.findall(r'n = "([\w-]+)"', command[5])
        return subprocess.CompletedProcess(command, 0, json.dumps([trees[tree].get(n) for n in names]))
    monkeypatch.setattr(script.subprocess, "run", run)


def test_both_trees_are_evaluated_with_the_same_date(monkeypatch, capsys):
    # Nix dates a path: flake by its newest mtime, and flake.nix stamps that
    # date into the images: trees checked out in different seconds differed.
    expressions = []

    def run(command, **_):
        expressions.append(command[5])
        return subprocess.CompletedProcess(command, 0, json.dumps(["a", "b", "c"]))

    monkeypatch.setattr(script.subprocess, "run", run)
    assert ask(capsys, ["base"]) == []
    urls = [re.search(r'getFlake "path:([^"]*)"', e).group(1) for e in expressions]
    assert len(urls) == 2
    assert {url.partition("?")[2] for url in urls} == {"lastModified=1"}


def test_the_gpu_test_of_niri_counts(monkeypatch, capsys):
    gl = re.search(r"checks\.x86_64-linux\.(niri-[\w-]+)\.driver",
                   (ROOT / "icefish/ci/niri-gpu.sh").read_text()).group(1)
    same = tree(base=1, niri=1)
    fake_nix(monkeypatch, {"base": same | {gl: "/nix/store/gl-1.drv"},
                           "head": same | {gl: "/nix/store/gl-2.drv"}})
    assert ask(capsys, ["base", "niri"]) == ["niri"]


def test_the_publishers_include_every_script_that_publishing_runs():
    for path in sorted((ROOT / "icefish/ci").glob("*.sh")):
        for used in re.findall(r"(?:\.\./)+([\w./-]+\.sh)", path.read_text()):
            assert any(used == p or used.startswith(f"{p}/") for p in script.PUBLISHERS), used


def tree(**flavors):
    return {f"{f}-{kind}": f"/nix/store/{kind}-{h}.drv" for f, h in flavors.items()
            for kind in ("image", "published-boot", "install-boot")} | {
        f"{f}-install-boot-gl": f"/nix/store/gl-{h}.drv" for f, h in flavors.items() if f == "niri"}


def ask(capsys, flavors):
    assert script.main(["--base", "base", "--head", "head", "--flavors", json.dumps(flavors)]) == 0
    return json.loads(capsys.readouterr().out)


def test_only_a_flavor_with_another_derivation_is_built(monkeypatch, capsys):
    fake_nix(monkeypatch, {"base": tree(base=1, gnome=1), "head": tree(base=1, gnome=2)})
    assert ask(capsys, ["base", "gnome"]) == ["gnome"]


def test_a_changed_test_alone_counts(monkeypatch, capsys):
    head = tree(base=1) | {"base-install-boot": "/nix/store/other.drv"}
    fake_nix(monkeypatch, {"base": tree(base=1), "head": head})
    assert ask(capsys, ["base"]) == ["base"]


def test_nothing_changes(monkeypatch, capsys):
    fake_nix(monkeypatch, {"base": tree(base=1), "head": tree(base=1)})
    assert ask(capsys, ["base"]) == []


def test_a_new_or_a_missing_flavor_is_built(monkeypatch, capsys):
    fake_nix(monkeypatch, {"base": tree(base=1), "head": tree(base=1, kde=1)})
    assert ask(capsys, ["base", "kde", "absent"]) == ["kde", "absent"]


@pytest.mark.parametrize("broken", ["base", "head"])
def test_a_failed_comparison_builds_everything(monkeypatch, capsys, broken):
    fake_nix(monkeypatch, {"base": tree(base=1), "head": tree(base=1), broken: None})
    assert ask(capsys, ["base", "gnome"]) == ["base", "gnome"]


def test_the_script_compares_all_that_the_build_job_builds():
    text = "\n".join(str(step.get("run", "")) for step in JOBS["build"]["steps"])
    for output, suffix in script.OUTPUTS:
        attribute = f"${{FLAVOR}}-{suffix}"
        assert (f".#{attribute}" if output == "packages" else f"{attribute}.driver") in text
    assert text.count("nix build") == len(script.OUTPUTS)


def test_only_queue_entries_pushes_and_the_building_pull_requests_are_narrowed():
    assert JOBS["changed"]["if"] == (
        "${{ github.event_name == 'merge_group' || github.event_name == 'push' "
        "|| (github.event_name == 'pull_request' && (github.head_ref == 'renovate/icefish-flake-lock' "
        "|| github.event.pull_request.head.repo.full_name != github.repository)) }}")
    assert "needs.resolve.outputs.flavors" in JOBS["build"]["strategy"]["matrix"]["flavor"]
    assert "!cancelled()" in JOBS["build"]["if"]


def test_a_push_compares_with_what_is_published():
    run = JOBS["changed"]["steps"][-1]["run"]
    assert '--published "$IMAGE"' in run


def test_the_gpu_job_runs_only_when_niri_is_selected():
    job = JOBS["niri-gpu"]
    assert "changed" in job["needs"]
    # A comparison that was skipped or failed must not skip niri.
    assert ("!(needs.changed.result == 'success' && !contains(needs.changed.outputs.flavors, '\"niri\"'))"
            in job["if"])


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


def commit(repo, path, text):
    (repo / path).parent.mkdir(parents=True, exist_ok=True)
    (repo / path).write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", text)
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path):
    path = tmp_path / "head"
    path.mkdir()
    git(path, "init", "-q")
    return path


def ask_published(monkeypatch, capsys, repo, published, builds):
    """published: {flavor: revision label}; builds: {tree name: derivations}."""
    real = subprocess.run

    def run(command, **kwargs):
        if command[0] == "git":
            return real(command, **kwargs)
        if command[0] == "skopeo":
            flavor = command[-1].rsplit(":", 1)[1]
            if flavor not in published:
                raise subprocess.CalledProcessError(1, command)
            labels = {"org.opencontainers.image.revision": published[flavor]}
            return subprocess.CompletedProcess(command, 0, json.dumps({"Labels": labels}))
        name = re.search(r'getFlake "path:[^"?]*/(\w+)[?"]', command[5]).group(1)
        names = re.findall(r'n = "([\w-]+)"', command[5])
        return subprocess.CompletedProcess(command, 0, json.dumps([builds[name].get(n) for n in names]))

    monkeypatch.setattr(script.subprocess, "run", run)
    assert script.main(["--published", "ghcr.io/o/icefish", "--head", str(repo),
                        "--flavors", '["base", "gnome"]']) == 0
    return json.loads(capsys.readouterr().out)


def test_a_push_compares_each_flavor_with_its_published_revision(monkeypatch, capsys, repo):
    # gnome's last publish failed, so its tag is one commit behind base's.
    old = commit(repo, "flake.nix", "1")
    new = commit(repo, "flake.nix", "2")
    commit(repo, "README.md", "3")
    builds = {old: tree(base=1, gnome=1), new: tree(base=2, gnome=2), "head": tree(base=2, gnome=2)}
    assert ask_published(monkeypatch, capsys, repo, {"base": new, "gnome": old}, builds) == ["gnome"]


@pytest.mark.parametrize("label", [None, "", "unknown", "f" * 40, "0" * 40 + "-dirty"])
def test_an_unreadable_published_revision_is_built(monkeypatch, capsys, repo, label):
    head = commit(repo, "flake.nix", "1")
    published = {"base": head} | ({} if label is None else {"gnome": label})
    builds = {head: tree(base=1, gnome=1), "head": tree(base=1, gnome=1)}
    assert ask_published(monkeypatch, capsys, repo, published, builds) == ["gnome"]


@pytest.mark.parametrize("path", script.PUBLISHERS)
def test_a_changed_publisher_since_the_published_revision_builds(monkeypatch, capsys, repo, path):
    old = commit(repo, "flake.nix", "1")
    new = commit(repo, path if Path(path).suffix else f"{path}/publish.sh", "2")
    builds = {new: tree(base=1, gnome=1), "head": tree(base=1, gnome=1)}
    assert ask_published(monkeypatch, capsys, repo, {"base": old, "gnome": new}, builds) == ["base"]
