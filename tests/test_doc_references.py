"""Check changed Markdown references and whole-tree docs reachability.

Ruling on tuna-os/tromso#467, item (3). Only the ``*.md`` files that the
change modifies (``git diff --name-only <base>...HEAD -- '*.md'``) are
checked for unresolved references.

Check 1: each relative Markdown link ``[text](path)`` or
         ``[text](path#anchor)`` resolves from the directory of the file
         that holds it.
Check 2: each backticked token that starts with a top-level entry of this
         repository (for example ``scripts/foo.sh``) resolves from the
         repository root. A pytest node id (``tests/test_x.py::test_y``)
         resolves when the file defines ``test_y``.
Reachability (tuna-os/brussels#309): each tracked Markdown page under
         ``docs/`` needs a relative link from another tracked Markdown
         file to the page or its parent directory. Fixtures are excluded.

Exceptions go in ``tests/doc_references_allowlist.txt``. The only network
call is in CI: a depth-1 checkout is deepened by one commit to reach the
base.

Run both checks on a Markdown-only PR::

    python3 tests/test_doc_references.py [--base origin/main]

Environment: ``DOC_REFS_BASE`` names the base ref for the pytest run.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
ALLOWLIST = Path(__file__).resolve().parent / "doc_references_allowlist.txt"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "doc_references"

LINK_RE = re.compile(r"(?<!!)\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)|!\[[^\]]*\]\(\s*<?([^)\s>]+)>?")
TICK_RE = re.compile(r"`([^`\n]+)`")
FENCE_RE = re.compile(r"^\s*(```|~~~)")
SKIP_SCHEMES = ("http://", "https://", "mailto:", "tel:", "ftp://", "data:")
PLACEHOLDER_CHARS = set("<>{}$*?|\\ ~=,;()[]\"'")


def load_allowlist(path: Path = ALLOWLIST) -> list[tuple[str, str]]:
    """Return (markdown-file-or-*, reference) pairs. Each needs a reason."""
    entries = []
    if not path.exists():
        return entries
    for n, raw in enumerate(path.read_text().splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split(" :: ")]
        if len(parts) != 3 or not all(parts):
            raise ValueError(f"{path}:{n}: want 'file :: reference :: reason'")
        entries.append((parts[0], parts[1]))
    return entries


def _allowed(allow, rel_md: str, ref: str) -> bool:
    return any(f in ("*", rel_md) and r == ref for f, r in allow)


def _markdown_lines(md: Path) -> Iterator[tuple[int, str]]:
    in_fence = False
    for lineno, line in enumerate(md.read_text(errors="replace").splitlines(), 1):
        if FENCE_RE.match(line):
            in_fence = not in_fence
        elif not in_fence:
            yield lineno, line


def _local_links(line: str, *, include_images: bool = True) -> Iterator[tuple[str, str]]:
    for match in LINK_RE.finditer(TICK_RE.sub("", line)):
        target = match.group(1) or (match.group(2) if include_images else None)
        if not target or target.startswith(SKIP_SCHEMES):
            continue
        path = target.split("#", 1)[0].split("?", 1)[0]
        if path and not re.match(r"^[a-z][a-z0-9+.-]*:", path, re.I):
            yield target, path


def check_file(md: Path, root: Path, allow=()) -> list[str]:
    """Return 'file:line: kind reference' strings for unresolved references."""
    rel_md = md.relative_to(root).as_posix()
    errors = []
    for lineno, line in _markdown_lines(md):
        # Check 2 first on the raw line; then strip code spans for Check 1.
        for m in TICK_RE.finditer(line):
            tok = m.group(1).strip().rstrip(".,:;")
            tok = re.sub(r":\d+(-\d+)?$", "", tok).split("#", 1)[0]
            if "/" not in tok or tok.startswith(("/", "./", "../")):
                continue
            if tok.startswith(SKIP_SCHEMES) or set(tok) & PLACEHOLDER_CHARS:
                continue
            top = tok.split("/", 1)[0]
            if not (root / top).exists():
                continue
            if _allowed(allow, rel_md, tok):
                continue
            # A pytest node id, `tests/test_x.py::test_y`: the file must exist
            # and define the first name after `::`.
            path, _, node = tok.partition("::")
            if not (root / path).exists():
                errors.append(f"{rel_md}:{lineno}: missing path `{tok}`")
            elif node and path.endswith(".py"):
                name = re.split(r"[:\[]", node, maxsplit=1)[0]
                src = (root / path).read_text(errors="replace")
                if not re.search(rf"^\s*(?:async\s+)?(?:def|class)\s+{re.escape(name)}\b", src, re.MULTILINE):
                    errors.append(f"{rel_md}:{lineno}: missing test `{tok}`")
        for target, path in _local_links(line):
            base = root if path.startswith("/") else md.parent
            if not (base / path.lstrip("/")).exists() and not _allowed(
                allow, rel_md, target
            ):
                errors.append(f"{rel_md}:{lineno}: broken link ({target})")
    return errors


def check_reachability(root: Path, allow=()) -> list[str]:
    """Return tracked docs without a link from another tracked page."""
    out = subprocess.run(
        ["git", "ls-files", "-z", "--", "*.md"],
        cwd=root, capture_output=True, text=True, check=True,
    ).stdout
    root = root.resolve()
    fixtures = root / "tests" / "fixtures"
    doc_dir = root / "docs"
    pages = []
    inbound: dict[Path, set[Path]] = defaultdict(set)
    for name in filter(None, out.split("\0")):
        md = root / name
        if fixtures in md.parents or not md.is_file():
            continue
        if doc_dir in md.parents:
            pages.append(md)
        for _, line in _markdown_lines(md):
            for _, path in _local_links(line, include_images=False):
                if path.startswith("/"):
                    continue
                target = md.parent / path
                if target.exists():
                    inbound[target.resolve()].add(md)

    errors = []
    for page in pages:
        rel_page = page.relative_to(root).as_posix()
        sources = inbound[page] | inbound[page.parent]
        if not sources - {page} and (rel_page, "unlinked") not in allow:
            errors.append(f"{rel_page}: unlinked doc (link to this page or its directory)")
    return errors


def changed_markdown(base: str, root: Path = REPO) -> list[Path]:
    out = subprocess.run(
        ["git", "diff", "--name-only", "--diff-filter=d", f"{base}...HEAD", "--", "*.md"],
        cwd=root, capture_output=True, text=True, check=True,
    ).stdout
    return [root / p for p in out.splitlines() if p.strip()]


def check_changed_references(base: str, allow) -> list[str]:
    errors = []
    for md in changed_markdown(base):
        if md.exists() and FIXTURES not in md.parents:
            errors += check_file(md, REPO, allow)
    return errors


def run(base: str) -> list[str]:
    allow = load_allowlist()
    return check_changed_references(base, allow) + check_reachability(REPO, allow)


def _git_ok(*args: str) -> bool:
    return subprocess.run(["git", *args], cwd=REPO, capture_output=True).returncode == 0


def _ci_first_parent() -> str | None:
    """The commit CI tests, minus its own change: ``HEAD^1``.

    actions/checkout makes a depth-1 clone with no ``origin/main``. On a pull
    request HEAD is GitHub's merge of the PR into its base, and on a merge-queue
    entry or a push to main HEAD sits on the base branch; either way its first
    parent is the base, so ``HEAD^1...HEAD`` is exactly the change under test.
    Deepen the clone by one commit to reach it.
    """
    if _git_ok("rev-parse", "--verify", "-q", "HEAD^1"):
        return "HEAD^1"
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO,
                          capture_output=True, text=True).stdout.strip()
    if head and _git_ok("fetch", "--no-tags", "--quiet", "--depth=2", "origin", head):
        if _git_ok("rev-parse", "--verify", "-q", "HEAD^1"):
            return "HEAD^1"
    return None


def _resolve_base() -> str | None:
    cands = [os.environ.get("DOC_REFS_BASE"), "upstream/main", "origin/main"]
    for c in filter(None, cands):
        if _git_ok("rev-parse", "--verify", "-q", c):
            return c
    if os.environ.get("CI"):
        return _ci_first_parent()
    return None


# --- tests -------------------------------------------------------------

def test_fixture_that_must_fail_fails():
    errors = check_file(FIXTURES / "bad" / "sub" / "broken.md", FIXTURES / "bad")
    assert any("broken link (missing.md)" in e for e in errors), errors
    assert any("missing path `scripts/nope.sh`" in e for e in errors), errors
    assert any("`scripts/other.py::test_gone`" in e for e in errors), errors
    assert not any("test_here" in e for e in errors), errors
    assert all(":" in e.split(" ")[0] for e in errors)  # file:line named


def test_fixture_that_must_pass_passes():
    assert check_file(FIXTURES / "good" / "ok.md", FIXTURES / "good") == []


def test_allowlist_suppresses_with_reason():
    bad = FIXTURES / "bad" / "sub" / "broken.md"
    allow = [("sub/broken.md", "missing.md"), ("*", "scripts/nope.sh"),
             ("*", "scripts/other.py::test_gone")]
    assert check_file(bad, FIXTURES / "bad", allow) == []


def test_allowlist_entries_have_reasons(tmp_path):
    load_allowlist()  # raises if a repo entry lacks a reason
    p = tmp_path / "a.txt"
    p.write_text("a.md :: x.md\n")
    with pytest.raises(ValueError):
        load_allowlist(p)


def test_reachability_fixture(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURES / "reachability", repo)
    fixture_source = repo / "tests" / "fixtures" / "ignored.md"
    fixture_source.parent.mkdir(parents=True)
    fixture_source.write_text("[Orphan](../../docs/orphan.md)\n")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    (repo / "untracked.md").write_text("[Orphan](docs/orphan.md)\n")

    def unlinked_pages(allow=()):
        return [error.split(":", 1)[0] for error in check_reachability(repo, allow)]

    assert unlinked_pages() == ["docs/orphan.md"]

    allowlist = tmp_path / "allowlist.txt"
    allowlist.write_text("docs/orphan.md :: unlinked :: archive fixture\n")
    allow = load_allowlist(allowlist)
    assert unlinked_pages(allow) == []

    index = repo / "README.md"
    index.write_text(index.read_text().replace("[Agents](docs/agents/)\n", ""))
    assert unlinked_pages(allow) == ["docs/agents/topic.md"]


def test_changed_markdown_resolves_references():
    base = _resolve_base()
    if base is None:
        # No base ref means a bare local clone. In CI, where the first
        # parent is fetched when no base branch is present, that is a broken
        # checkout (fail); locally there is nothing to diff (no skip: the
        # python-skips ratchet counts every skip marker).
        assert not os.environ.get("CI"), "no base ref to diff against in CI"
        return
    errors = check_changed_references(base, load_allowlist())
    assert not errors, "unresolved doc references:\n" + "\n".join(errors)


def test_all_docs_are_reachable():
    errors = check_reachability(REPO, load_allowlist())
    assert not errors, "unlinked docs:\n" + "\n".join(errors)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=None)
    args = ap.parse_args()
    b = args.base or _resolve_base()
    if b is None:
        sys.exit("no base ref found; pass --base")
    errs = run(b)
    print("\n".join(errs) if errs else "doc references and reachability OK")
    sys.exit(1 if errs else 0)
