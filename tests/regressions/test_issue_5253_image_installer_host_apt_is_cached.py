"""#5253: image-installer.yml keeps its host .deb files in a cache that apt really reads.

Prepare host timed out at 25 min on a slow Ubuntu mirror before the test began
(runs 46714406289, 46703632252). The fix only works when the path apt writes
is the path actions/cache restores and saves.

Falsification: behavioural — parse image-installer.yml and compare the path
apt writes .deb files to with the actions/cache path; the unfixed workflow has
no cache step, and a cache pointed at a directory apt does not use fails too.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

WORKFLOW = Path(__file__).resolve().parents[2] / ".github/workflows/image-installer.yml"


def steps():
    jobs = yaml.safe_load(WORKFLOW.read_text())["jobs"]
    for job in jobs.values():
        names = [step.get("name") for step in job.get("steps", [])]
        if "Prepare host" in names:
            return job["steps"]
    raise AssertionError("no job has a Prepare host step")


def by_name(all_steps, name):
    return next(step for step in all_steps if step.get("name") == name)


def test_apt_writes_where_the_cache_restores_and_saves():
    all_steps = steps()
    names = [step.get("name") for step in all_steps]
    restore = by_name(all_steps, "Restore host apt cache")
    save = by_name(all_steps, "Save host apt cache")
    prepare = by_name(all_steps, "Prepare host")

    assert names.index("Restore host apt cache") < names.index("Prepare host") < names.index("Save host apt cache")
    assert restore["uses"].startswith("actions/cache/restore@")
    assert save["uses"].startswith("actions/cache/save@")
    assert restore["with"]["path"] == save["with"]["path"]

    cache_dir = restore["with"]["path"].rsplit("/", 1)[0].replace("~", "$HOME")
    archives = re.search(r'Dir::Cache::archives \\"([^"\\]+)\\"', prepare["run"])
    assert archives, "Prepare host does not point apt at the cached directory"
    assert archives.group(1) == cache_dir
    first_install = prepare["run"].index("apt-get install")
    assert prepare["run"].index("Dir::Cache::archives") < first_install


def test_a_lost_save_race_does_not_fail_the_cell():
    save = by_name(steps(), "Save host apt cache")
    assert save.get("continue-on-error") is True
