"""The install rule of tunaos-packages#1037, option A (#5909)."""

import importlib.util
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("check_job_installs", ROOT / "scripts/check-job-installs.py")
checker = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(checker)


def findings(tmp_path, run, job="", top="permissions:\n  contents: read\n"):
    workflow = tmp_path / "w.yml"
    workflow.write_text(
        f"on: push\n{top}jobs:\n  j:\n    runs-on: x\n{textwrap.indent(job, '    ')}"
        f"    steps:\n      - run: |\n{textwrap.indent(run, ' ' * 10)}\n"
    )
    return checker.check_workflow(workflow, tmp_path)


WRITE = "permissions:\n  id-token: write\n"
SECRET = "env:\n  T: ${{ secrets.BOT_TOKEN }}\n"


@pytest.mark.parametrize("job", [WRITE, SECRET, "permissions: write-all\n"])
def test_privileged_job_needs_hashes_even_with_exact_pin(tmp_path, job):
    assert findings(tmp_path, "pip install a==1", job)
    assert findings(tmp_path, "npm install -g a@1.0.0", job)
    assert not findings(tmp_path, "python3 -m pip install --require-hashes \\\n  -r r.txt\nnpm ci", job)


def test_privilege_from_workflow_level_and_job_override(tmp_path):
    assert findings(tmp_path, "pip install a==1", top=WRITE)
    assert not findings(tmp_path, "pip install a==1", "permissions:\n  contents: read\n", top=WRITE)
    assert not findings(tmp_path, "pip install a==1", "env:\n  T: ${{ secrets.GITHUB_TOKEN }}\n")


@pytest.mark.parametrize("run", ["pip install a", "pip3 install a==1 b || true", "npm install -g a", "pip install a>=1"])
def test_unprivileged_job_needs_exact_versions(tmp_path, run):
    assert findings(tmp_path, run)


def test_unprivileged_exact_versions_and_pinned_files_pass(tmp_path):
    (tmp_path / "r.txt").write_text("# c\na==1\n")
    (tmp_path / "loose.txt").write_text("-r r.txt\nb\n")
    assert not findings(tmp_path, 'pip install "a==$V" -r r.txt\nnpm install -g a@${V}\necho "pip install x"\n# pip install y')
    assert findings(tmp_path, "pip install -r loose.txt")


def test_sites_named_in_5909_are_clean():
    for name in ("reusable-build-artifacts.yml", "matrix-status.yml"):
        assert checker.check_workflow(ROOT / ".github/workflows" / name, ROOT) == []


def test_every_workflow_follows_the_rule():
    workflows = sorted((ROOT / ".github/workflows").glob("*.y*ml"))
    assert workflows
    assert [f for path in workflows for f in checker.check_workflow(path, ROOT)] == []
