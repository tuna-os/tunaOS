"""tunaOS#5661: a merged installer page never reached the Snapper medium.

The snapper:gnome image carries the installer payload itself
(`live_payload = "image"`), and image-installer.yml only pulls the published
image. build-snapper.yml did not trigger on installer-medium/, so the merge of
gnome-setup patch 0012 (the user page) built no new image, and image-installer
run 51432517807 tested an image without the page. The test holds that both
path filters cover the installer-medium inputs of the Snapper image. It derives
the COPY sources from snapper/Containerfile, so a new COPY needs a trigger too.

Falsification: structural. Remove the installer-medium/ lines from the `paths`
of either event in build-snapper.yml and the cases of that event fail.
"""
import re
import shlex
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/build-snapper.yml"
CONTAINERFILE = ROOT / "snapper/Containerfile"
WHOLE_TREE = "installer-medium"

# What medium-payload.sh runs or installs from the whole-tree COPY.
PAYLOAD_INPUTS = [
    "installer-medium/frontends/gnome-setup/patches/"
    "0012-window-Add-a-user-page-that-creates-the-account-at-i.patch",
    "installer-medium/frontends/gnome/pages-snapper.conf",
    "installer-medium/frontends/install-frontend.sh",
    "installer-medium/daemon/build-fishermand.sh",
]


def path_filters(event):
    document = yaml.safe_load(WORKFLOW.read_text())
    # PyYAML reads the key `on` as True.
    return document.get("on", document.get(True))[event]["paths"]


def matches(pattern, path):
    """GitHub's path filter: `*` stops at `/`, `**` does not."""
    assert not set(pattern) & set("?+[]!"), f"this matcher does not know the syntax of {pattern!r}"
    regex = "".join(
        {"**": ".*", "*": "[^/]*"}.get(part, re.escape(part))
        for part in re.split(r"(\*\*|\*)", pattern)
    )
    return re.fullmatch(regex, path) is not None


def copied_sources():
    """The installer-medium/ sources of COPY lines, without the whole tree."""
    sources = set()
    for line in CONTAINERFILE.read_text().replace("\\\n", " ").splitlines():
        words = shlex.split(line, comments=True)
        if not words or words[0].upper() != "COPY":
            continue
        if any(word.startswith("--from=") for word in words):
            continue
        operands = [word for word in words[1:] if not word.startswith("--")]
        for source in operands[:-1]:
            source = source.removeprefix("./").rstrip("/")
            if source.startswith(WHOLE_TREE + "/"):
                sources.add(source)
    return sorted(sources)


def files_of(source):
    path = ROOT / source
    if path.is_file():
        return [source]
    return sorted(
        str(p.relative_to(ROOT))
        for p in path.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    )


def uncovered(event, files):
    patterns = path_filters(event)
    return [f for f in files if not any(matches(p, f) for p in patterns)]


@pytest.mark.parametrize("event", ["pull_request", "push"])
@pytest.mark.parametrize("path", PAYLOAD_INPUTS, ids=lambda p: Path(p).name)
def test_a_payload_change_builds_snapper(event, path):
    assert (ROOT / path).is_file(), f"{path} moved: update this list and the path filters"
    assert uncovered(event, [path]) == []


@pytest.mark.parametrize("event", ["pull_request", "push"])
def test_every_copied_medium_source_builds_snapper(event):
    sources = copied_sources()
    assert sources, "found no installer-medium/ COPY in snapper/Containerfile"
    for source in sources:
        files = files_of(source)
        assert files, f"{source} names no file"
        assert uncovered(event, files) == [], f"{event} does not cover COPY {source}"


def test_the_matcher_follows_github():
    assert matches("a/*", "a/b.sh")
    assert not matches("a/*", "a/b/c.sh")
    assert matches("a/**", "a/b/c.sh")
    assert not matches("a/**", "ab/c.sh")
