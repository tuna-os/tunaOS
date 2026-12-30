"""One file per failure: two PRs that each add one never conflict (tunaOS#5968).

``docs/ci-troubleshooting/failure-catalog.md`` used to be one 400 KB table that
most fixes edited at the same place. Of the 26 open PRs that conflicted with
``main`` on 2026-12-22, 12 conflicted in that file, and in five it was the only
conflicting file. Each failure is now a file in
``docs/ci-troubleshooting/failures/``, and ``failure-catalog.md`` is a short
pointer that a new failure never edits.

These tests hold the layout, not the wording of any entry:

* two branches that each add a failure file merge in either order (git
  ``merge-tree``), and the old one-table layout does conflict, so the check can
  fail;
* every entry has front matter and its symptom is in its own file, so
  ``grep -rn "<symptom>" docs/ci-troubleshooting/`` finds it;
* every pre-migration row number resolves to exactly one file;
* the index is printed by ``scripts/failure-catalog.py`` and never committed.

Falsification: behavioural for the merge test (it runs ``git merge-tree`` on
real branches) and for the checker tests (they feed it broken entries).
Structural for the row range: delete a row file and
``test_every_pre_migration_row_number_has_one_file`` fails.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "ci-troubleshooting"
FAILURES = DOCS / "failures"
POINTER = DOCS / "failure-catalog.md"
SCRIPT = ROOT / "scripts" / "failure-catalog.py"

# The row numbers of the table that failure-catalog.md held before it was split
# (80d5a6bc's successor, 02d7f11d1). Rows 108, 110, 111, 113, 140, 141, 156,
# 158, 159 and 202-240 were removed from the table before the split.
_PRE_MIGRATION_ROWS = (
    "1-107,109,112,114-139,142-155,157,160-163,172-201,241-308"
)


def _expand(spec: str) -> set[int]:
    rows: set[int] = set()
    for part in spec.split(","):
        low, _, high = part.partition("-")
        rows.update(range(int(low), int(high or low) + 1))
    return rows


def _tool():
    spec = importlib.util.spec_from_file_location("failure_catalog_tool", SCRIPT)
    assert spec and spec.loader, f"{SCRIPT} is missing"
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
         "-c", "commit.gpgsign=false", *args],
        cwd=repo, capture_output=True, text=True, check=check,
    )


def _entry(symptom: str) -> str:
    return (
        f'---\nsymptom: "{symptom}"\narea: "build"\n---\n\n# {symptom}\n\n'
        f"**Symptom:** {symptom}\n\n**Measured cause:** c\n\n**Fix:** f\n"
    )


def _merge_clean(repo: Path, ours: str, theirs: str) -> bool:
    return _git(repo, "merge-tree", "--write-tree", ours, theirs, check=False).returncode == 0


@pytest.fixture()
def catalog_repo(tmp_path: Path) -> Path:
    """A repository holding the real docs/ci-troubleshooting/ tree."""
    repo = tmp_path / "repo"
    shutil.copytree(DOCS, repo / "docs" / "ci-troubleshooting")
    _git(tmp_path, "init", "-q", "-b", "main", str(repo))
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    return repo


def test_two_branches_that_each_add_a_failure_merge_in_either_order(catalog_repo: Path) -> None:
    failures = catalog_repo / "docs" / "ci-troubleshooting" / "failures"
    assert failures.is_dir() and any(failures.glob("*.md")), "the failures/ layout is missing"
    for name, symptom in (("a", "first symptom"), ("b", "second symptom")):
        _git(catalog_repo, "checkout", "-q", "-b", name, "main")
        (failures / f"2026-12-22-{name}.md").write_text(_entry(symptom))
        _git(catalog_repo, "add", "-A")
        _git(catalog_repo, "commit", "-q", "-m", name)
    assert _merge_clean(catalog_repo, "a", "b")
    assert _merge_clean(catalog_repo, "b", "a")


def test_the_gate_can_fail_on_the_old_one_table_layout(tmp_path: Path) -> None:
    """Control: two rows added at the top of one table conflict."""
    repo = tmp_path / "repo"
    _git(tmp_path, "init", "-q", "-b", "main", str(repo))
    table = repo / "failure-catalog.md"
    table.write_text("| Symptom | Cause | Fix |\n|---|---|---|\n| old | c | f |\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    for name in ("a", "b"):
        _git(repo, "checkout", "-q", "-b", name, "main")
        text = table.read_text().replace("|---|---|---|\n", f"|---|---|---|\n| {name} | c | f |\n")
        table.write_text(text)
        _git(repo, "commit", "-q", "-am", name)
    assert not _merge_clean(repo, "a", "b")


def test_the_pointer_is_short_and_holds_no_row() -> None:
    text = POINTER.read_text()
    assert len(text) < 6000, "failure-catalog.md must stay a pointer, not grow a table again"
    assert not any(line.startswith("| ") for line in text.splitlines())
    assert "failures/" in text and "scripts/failure-catalog.py" in text


def test_every_entry_passes_the_checker() -> None:
    tool = _tool()
    entries = tool.load_entries(FAILURES)
    assert len(entries) > 300
    assert tool.problems(entries) == []


def test_no_entry_keeps_the_tables_escaped_pipe() -> None:
    # In the old table "\\|" meant a literal "|". Outside a table it renders and
    # greps as backslash plus pipe, so a copied command breaks and
    # grep -rn "|| true" misses the entry.
    escaped = [p.name for p in sorted(FAILURES.glob("*.md")) if "\\|" in p.read_text()]
    assert escaped == []


def test_the_checker_script_is_executable() -> None:
    # Its shebang and docstring tell people to run scripts/failure-catalog.py.
    assert os.access(SCRIPT, os.X_OK)


def test_every_pre_migration_row_number_has_one_file() -> None:
    tool = _tool()
    by_row: dict[int, list[Path]] = {}
    for entry in tool.load_entries(FAILURES):
        row = entry.meta.get("legacy_row")
        if row is not None:
            by_row.setdefault(int(row), []).append(entry.path)
    assert set(by_row) == _expand(_PRE_MIGRATION_ROWS)
    assert all(len(paths) == 1 for paths in by_row.values())


def test_a_symptom_is_found_by_grep_under_the_playbook_directory() -> None:
    tool = _tool()
    for entry in tool.load_entries(FAILURES):
        assert entry.meta["symptom"] in entry.path.read_text(), entry.path.name
    row = next(e for e in tool.load_entries(FAILURES) if e.meta.get("legacy_row") == 246)
    needle = row.meta["symptom"][:40]
    found = subprocess.run(
        ["grep", "-rlF", needle, str(DOCS)], capture_output=True, text=True
    ).stdout.split()
    assert str(row.path) in found


def test_the_checker_rejects_a_broken_entry(tmp_path: Path) -> None:
    tool = _tool()
    (tmp_path / "ok.md").write_text(_entry("fine"))
    assert tool.problems(tool.load_entries(tmp_path)) == []

    (tmp_path / "no-front-matter.md").write_text("# a failure\n")
    (tmp_path / "no-symptom.md").write_text('---\narea: "build"\n---\nbody\n')
    (tmp_path / "symptom-not-in-body.md").write_text('---\nsymptom: "x"\narea: "build"\n---\ny\n')
    for name in ("dup1.md", "dup2.md"):
        (tmp_path / name).write_text(_entry("dup").replace("---\n\n#", "legacy_row: 7\n---\n\n#", 1))
    broken = {line.split(":", 1)[0].rsplit("/", 1)[-1] for line in tool.problems(tool.load_entries(tmp_path))}
    assert {"no-front-matter.md", "no-symptom.md", "symptom-not-in-body.md"} <= broken
    assert {"dup1.md", "dup2.md"} & broken


def test_a_committed_index_is_refused(tmp_path: Path) -> None:
    """A committed index would move the conflict from the table to the index."""
    tool = _tool()
    (tmp_path / "ok.md").write_text(_entry("fine"))
    (tmp_path / "index.md").write_text("# index\n")
    assert any("index" in line for line in tool.problems(tool.load_entries(tmp_path)))


def test_the_index_is_printed_from_the_files_and_lists_each_one() -> None:
    tool = _tool()
    entries = tool.load_entries(FAILURES)
    text = tool.render_index(entries)
    for entry in entries:
        assert entry.path.name in text
    assert not list(FAILURES.glob("index*")) and not list(FAILURES.glob("INDEX*"))


def test_a_row_number_resolves_to_its_file() -> None:
    tool = _tool()
    path = tool.find_row(tool.load_entries(FAILURES), 246)
    assert path is not None and path.name.startswith("row-246-")
    assert tool.find_row(tool.load_entries(FAILURES), 99999) is None
