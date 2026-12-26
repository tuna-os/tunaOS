"""The pytest shards of test.yml cover every test file once (#5969).

A file that no shard collects is a test that stops running while the required
check stays green. So the split is checked on the real tree and through pytest.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import pytest_shard

ROOT = Path(__file__).resolve().parents[1]
PATTERNS = ["test_*.py", "*_test.py"]


@pytest.mark.parametrize("count", [2, 3])
def test_the_shards_are_disjoint_and_cover_the_whole_tree(count):
    every = {p.relative_to(ROOT).as_posix()
             for pattern in PATTERNS for p in (ROOT / "tests").rglob(pattern)}
    shards = pytest_shard.split(ROOT, PATTERNS, count)
    assert len(shards) == count
    assert sum(len(s) for s in shards) == len(every), "a file is in two shards"
    assert set().union(*shards) == every


def test_the_committed_durations_balance_the_two_shards():
    weights = pytest_shard.durations()
    totals = [sum(weights.get(f, pytest_shard.DEFAULT_SECONDS) for f in shard)
              for shard in pytest_shard.split(ROOT, PATTERNS, 2)]
    assert max(totals) < 1.1 * min(totals), totals


def test_every_timed_file_still_exists():
    assert not [f for f in pytest_shard.durations() if not (ROOT / f).is_file()]


def _collect(tree, *args):
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider",
         "-p", "scripts.pytest_shard", "--rootdir", str(tree), *args, "tests"],
        check=False, cwd=tree, env=os.environ | {"PYTHONPATH": str(ROOT)},
        capture_output=True, text=True, timeout=120)
    return result, {line for line in result.stdout.splitlines() if "::" in line}


def test_pytest_collects_each_file_in_exactly_one_shard(tmp_path):
    """New files have no recorded duration and are still assigned."""
    for name in ("test_a.py", "b_test.py", "sub/test_c.py", "sub/test_a.py", "test_d.py"):
        path = tmp_path / "tests" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("def test_it():\n    pass\n")
    (tmp_path / "pytest.ini").write_text("[pytest]\naddopts = --import-mode=importlib\n")
    _, whole = _collect(tmp_path)
    _, first = _collect(tmp_path, "--shard=1/2")
    _, second = _collect(tmp_path, "--shard=2/2")
    assert len(whole) == 5
    assert first and second and not first & second
    assert first | second == whole


@pytest.mark.parametrize("value", ["0/2", "3/2", "1", "a/b", "1/0"])
def test_a_malformed_shard_is_refused(tmp_path, value):
    (tmp_path / "tests").mkdir()
    result, _ = _collect(tmp_path, f"--shard={value}")
    assert result.returncode == pytest.ExitCode.USAGE_ERROR, result.stdout + result.stderr
