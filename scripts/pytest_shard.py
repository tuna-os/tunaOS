"""Run one shard of the pytest suite: -p scripts.pytest_shard --shard=1/2 (#5969).

The split is by test file. Files are placed longest first on the shard with the
least work, using the seconds in tests/pytest-shard-durations.json. A file that
is not in that table, such as a new one, counts as DEFAULT_SECONDS. Every
runner computes the same split from the same checkout.

To refresh the table, run the suite with `--junitxml=report.xml -o
junit_family=xunit1`, add up the `time` of the test cases per `file`, and keep
the files that take 5 seconds or more.
"""
import json
from pathlib import Path

import pytest

DURATIONS = Path(__file__).resolve().parents[1] / "tests/pytest-shard-durations.json"
# About the mean of the files under the 5 second limit of the table.
DEFAULT_SECONDS = 0.5


def durations():
    return json.loads(DURATIONS.read_text())


def split(root, patterns, count):
    """Return `count` disjoint sets of test file paths, relative to `root`."""
    files = {path.relative_to(root).as_posix()
             for pattern in patterns for path in (root / "tests").rglob(pattern)}
    weights = durations()
    shards, totals = [set() for _ in range(count)], [0.0] * count
    for name in sorted(files, key=lambda f: (-weights.get(f, DEFAULT_SECONDS), f)):
        lightest = totals.index(min(totals))
        shards[lightest].add(name)
        totals[lightest] += weights.get(name, DEFAULT_SECONDS)
    return shards


def pytest_addoption(parser):
    parser.addoption("--shard", default=None, help="run one shard of the test files, as INDEX/COUNT")


def pytest_configure(config):
    value = config.getoption("--shard")
    if value is None:
        return
    try:
        index, count = (int(part) for part in value.split("/"))
    except ValueError:
        index = count = 0
    if not 1 <= index <= count:
        raise pytest.UsageError(f"--shard must be INDEX/COUNT with 1 <= INDEX <= COUNT, got {value!r}")
    shards = split(config.rootpath, config.getini("python_files"), count)
    config._tunaos_other_shards = set().union(*shards) - shards[index - 1]


def pytest_ignore_collect(collection_path, config):
    others = getattr(config, "_tunaos_other_shards", None)
    if (others and collection_path.is_relative_to(config.rootpath)
            and collection_path.relative_to(config.rootpath).as_posix() in others):
        return True
    # None, not False: False would override the other ignore rules.
    return None
