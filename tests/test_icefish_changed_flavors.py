"""A pull request builds only the Icefish flavors whose derivations change."""
from __future__ import annotations

import importlib.util
import json
import os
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
        tree = re.search(r'getFlake "path:[^"]*/(\w+)"', command[5]).group(1)
        if trees[tree] is None:
            raise subprocess.CalledProcessError(1, command)
        names = re.findall(r'n = "([\w-]+)"', command[5])
        return subprocess.CompletedProcess(command, 0, json.dumps([trees[tree].get(n) for n in names]))
    monkeypatch.setattr(script.subprocess, "run", run)


def tree(**flavors):
    return {f"{f}-{kind}": f"/nix/store/{kind}-{h}.drv" for f, h in flavors.items()
            for kind in ("image", "published-boot", "install-boot")}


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


def test_both_trees_get_the_same_file_times(monkeypatch, capsys, tmp_path):
    """flake.nix stamps the newest file time of a tree into the images."""
    seen = {}

    def run(command, **_):
        tree = Path(re.search(r'getFlake "path:([^"]+)"', command[5]).group(1))
        seen[tree.name] = {p.lstat().st_mtime for p in (tree, *tree.rglob("*"))}
        return subprocess.CompletedProcess(command, 0, json.dumps(["a", "b", "c"]))

    for name, when in (("base", 1_000_000_000), ("head", 1_000_000_007)):
        (tmp_path / name / "sub").mkdir(parents=True)
        (tmp_path / name / "sub" / "file").write_text("same")
        (tmp_path / name / "link").symlink_to("missing")
        for path in (tmp_path / name / "sub" / "file", tmp_path / name / "sub", tmp_path / name):
            os.utime(path, (when, when))
    monkeypatch.setattr(script.subprocess, "run", run)
    assert script.main(["--base", str(tmp_path / "base"), "--head", str(tmp_path / "head"),
                        "--flavors", '["base"]']) == 0
    assert json.loads(capsys.readouterr().out) == []
    assert seen == {"base": {script.MTIME}, "head": {script.MTIME}}


def test_the_script_compares_all_that_the_build_job_builds():
    text = "\n".join(str(step.get("run", "")) for step in JOBS["build"]["steps"])
    for output, suffix in script.OUTPUTS:
        attribute = f"${{FLAVOR}}-{suffix}"
        assert (f".#{attribute}" if output == "packages" else f"{attribute}.driver") in text
    assert text.count("nix build") == len(script.OUTPUTS)


def test_only_pull_requests_are_narrowed():
    assert JOBS["changed"]["if"] == "${{ github.event_name == 'pull_request' }}"
    assert "needs.resolve.outputs.flavors" in JOBS["build"]["strategy"]["matrix"]["flavor"]
    assert "!cancelled()" in JOBS["build"]["if"]
