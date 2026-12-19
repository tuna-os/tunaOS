"""scripts/ci-pr-changes.py decides whether a cluster check runs on a PR.

The required checks run on the tuna-os cluster (.tekton/) and always start;
this script is what skips them. A wrong `false` merges an untested change, so
the glob semantics must match the paths-filter job it replaced (picomatch:
`**/` also matches no directory) and anything undecidable must run.
"""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("ci_pr_changes", ROOT / "scripts/ci-pr-changes.py")
assert _spec and _spec.loader
changes = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(changes)

pytest.importorskip("yaml")
FILTERS = changes.load_filters(ROOT / ".github/pr-filters.yml")


def _relevant(name: str, *paths: str) -> bool:
    patterns, every = FILTERS[name]
    return changes.relevant(patterns, list(paths), every)


def test_the_three_required_checks_have_filters():
    assert {"lint", "test", "gnome-setup"} <= set(FILTERS)
    assert FILTERS["lint"][1] is True, "lint is an every-filter"
    assert FILTERS["test"][1] is False


@pytest.mark.parametrize("paths, expected", [
    (["README.md"], False),            # `**/*.md` matches a top-level file too
    (["docs/x/y.md", "LICENSE"], False),
    (["docs/CI_SPEC.md"], False),
    (["README.md", "scripts/x.sh"], True),
    (["docs/iso-builder.config.json"], False),
    ([".tekton/lint.yaml"], True),
])
def test_lint_skips_only_prose(paths, expected):
    assert _relevant("lint", *paths) is expected


@pytest.mark.parametrize("paths, expected", [
    (["README.md"], False),
    (["docs/CI_SPEC.md"], True),
    (["Containerfile.arch"], True),
    ([".github/workflows/test.yml"], True),
    ([".tekton/unit-tests.yaml"], True),
    (["installer-medium/frontends/gnome-setup/patches/0001-x.patch"], True),
])
def test_unit_test_filter(paths, expected):
    assert _relevant("test", *paths) is expected


@pytest.mark.parametrize("paths, expected", [
    (["installer-medium/frontends/gnome-setup/patches/0001-x.patch"], True),
    (["installer-medium/Containerfile.live"], True),
    ([".tekton/gnome-setup.yaml"], True),
    (["installer-medium/frontends/kde/build.sh"], False),
    (["scripts/x.sh"], False),
])
def test_gnome_setup_filter(paths, expected):
    assert _relevant("gnome-setup", *paths) is expected


def test_undecidable_runs_the_check(tmp_path):
    """A missing filter file or an unknown base prints `true`."""
    script = ROOT / "scripts/ci-pr-changes.py"
    for args in (["test", "--base", "HEAD", "--filters", str(tmp_path / "none.yml")],
                 ["test", "--base", "0" * 40]):
        out = subprocess.run(["python3", str(script), *args], cwd=ROOT,
                             capture_output=True, text=True, check=True).stdout
        assert out.strip() == "true", args
