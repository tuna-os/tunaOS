"""User documentation must not promise an ISO download.

TunaOS publishes no ISO, raw or disk image. Users build install media in the
browser at iso.tunaos.org or in Escape Hatch. The docs kept a "Use a pre-built
ISO" section and a verification recipe for ISO checksums that nobody could
download, long after the uploads stopped.

This is a scoped gate for the pages that tell a person how to get TunaOS. It
does not read history documents or CI notes.

Falsification: structural -- put the heading `## Use a pre-built ISO` back in
docs/INSTALL.md and `test_user_docs_promise_no_iso_download` fails.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

USER_DOCS = (
    "README.md",
    "docs/INSTALL.md",
    "docs/USER-GUIDE.md",
    "docs/VERIFY-ARTIFACTS.md",
    "docs/DISTROWATCH-SUBMISSION.md",
    "docs/PRESSKIT.md",
)

_PROMISE = re.compile(
    r"use a pre-?built iso|published isos?\b|download(?:able)? (?:an? |the )?isos?\b"
    r"|install from an iso|\.iso\.(?:sha256|sigstore)",
    re.IGNORECASE,
)


@pytest.mark.parametrize("relative", USER_DOCS)
def test_user_docs_promise_no_iso_download(relative: str) -> None:
    # Join wrapped lines, so a line break cannot hide a phrase.
    text = " ".join((ROOT / relative).read_text(encoding="utf-8").split())
    found = [match.group(0) for match in _PROMISE.finditer(text)]
    assert not found, (
        f"{relative} promises an ISO download: {found}. TunaOS publishes none; "
        "point to Escape Hatch or iso.tunaos.org."
    )


@pytest.mark.parametrize("relative", ("README.md", "docs/INSTALL.md", "docs/USER-GUIDE.md"))
def test_install_pages_name_both_ways_to_build_media(relative: str) -> None:
    text = (ROOT / relative).read_text(encoding="utf-8")
    assert "Escape Hatch" in text
    assert "https://iso.tunaos.org" in text
