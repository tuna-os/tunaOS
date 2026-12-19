"""The Ubuntu bases must not ship a packaged account on UID 1000.

Measured, not assumed: extracting /etc/passwd from the single layer of the
pinned gurnard base
(docker.io/library/ubuntu:noble@sha256:561618e2…) yields

    ubuntu:x:1000:1000:Ubuntu:/home/ubuntu:/bin/bash

Two consequences, and the second is what surfaced it.

  THE IMAGE   the first real user an installed gurnard/grouper creates lands
              at 1001 while a passwordless phantom holds the UID every
              desktop session, flatpak permission and $XDG_RUNTIME_DIR path
              assumes.

  THE ISO     tacklebox's CustomizeLive prepends its embedded
              src/live/baseline.sh, which creates the live user with an
              unconditional `--uid 1000`. gurnard run 32484024591 died there
              on BOTH arches:

                  >>> [customize] (1/2) baseline.sh
                  useradd: UID 1000 is not unique
                  ... exit status 4

              tunaOS hit the identical bug in its own
              live-iso/common/src/customize-live.sh and fixed it by asking
              for 1000 only when free — but that script is (2/2) and never
              runs. So the two guards are not redundant: they sit on
              opposite sides of a failure that aborts the build between
              them, and a test that only knew about one would go green
              while every Ubuntu ISO stayed red.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKAROUNDS = ROOT / "build_scripts" / "01-workarounds.sh"
FREE_UID = ROOT / "build_scripts" / "free-uid-1000.sh"
CUSTOMIZE_LIVE = ROOT / "live-iso" / "common" / "src" / "customize-live.sh"
BUILD_CONFIG = ROOT / ".github" / "build-config.yml"


def test_the_stock_ubuntu_account_is_removed():
    text = FREE_UID.read_text()
    assert "userdel" in text, "nothing removes the stock cloud account"
    assert "ubuntu" in text, "the stock cloud account is not named"


def test_every_ubuntu_containerfile_reaches_the_removal():
    """Presence in a script is not reach from a build.

    The Arch equivalent of this removal sat in 01-workarounds.sh, which
    Containerfile.arch does not run, so it never executed and marlin's arm64
    ISO kept failing on the message it was written to prevent. Assert the
    call, on a line that is not a comment.
    """
    for name in ("Containerfile.ubuntu", "Containerfile.el10"):
        path = ROOT / name
        if not path.exists():
            continue
        reached = any(
            re.search(r"/run/context/build_scripts/(free-uid-1000|01-workarounds)\.sh", line)
            for line in path.read_text().splitlines()
            if not line.lstrip().startswith("#")
        )
        assert reached, f"{name} never runs the UID 1000 removal"


def test_the_removal_is_gated_before_any_userdel():
    """A userdel that ran unconditionally would delete whatever an unrelated
    base happens to call `ubuntu`. The guard must come first."""
    text = FREE_UID.read_text()
    guard = text.index('== "1000"')
    assert guard < text.index("userdel")


def test_the_removal_is_narrow_enough_to_be_safe():
    """Only the STOCK account goes. A base that renumbers it, drops it, or an
    operator who repurposed the name must be left alone rather than silently
    altered — so the UID is checked, AND the name comes from a fixed list."""
    text = FREE_UID.read_text()
    assert re.search(r'"ubuntu:', text), "the account is not named in the removal list"
    assert re.search(r"id -u ", text), "the account is not identified by name"
    assert re.search(r'==\s*"?1000"?', text), "the removal does not pin UID 1000"


def test_the_removal_never_deletes_whoever_merely_holds_1000():
    """The list is an allowlist on purpose. Deriving the account name from
    `getent passwd 1000` would delete a real operator account on any base
    that puts one there."""
    text = FREE_UID.read_text()
    for line in text.splitlines():
        if line.lstrip().startswith("#") or "userdel" not in line:
            continue
        assert "getent" not in line, (
            "the account passed to userdel is derived from whoever holds "
            "UID 1000, not from the fixed list"
        )


def test_the_account_removal_itself_must_succeed():
    """`userdel --remove` can legitimately fail on its home-directory half:
    bootc images symlink /home to a var/home that is empty in the container
    layer. Falling back to a plain userdel keeps the failure that matters
    fatal, where a blanket `|| true` would let the UID stay taken and the
    ISO keep failing with the build reported green."""
    text = FREE_UID.read_text()
    assert 'userdel --remove "${account}" 2>/dev/null || userdel "${account}"' in text
    fallback = text.index('|| userdel "${account}"')
    line_end = text.index("\n", fallback)
    assert "|| true" not in text[fallback:line_end]


def test_01_workarounds_delegates_instead_of_keeping_a_second_copy():
    """Two implementations drift, and the one that drifts is the one nobody
    is reading when the ISO breaks."""
    text = WORKAROUNDS.read_text()
    assert "free-uid-1000.sh" in text
    assert not re.search(r"^\s*userdel", text, re.M), "a second copy of the removal survives"


def test_customize_live_still_asks_for_1000_only_when_free():
    """The other side of the same failure. This guard predates the fix above
    and must survive it: the two are not redundant (see the module
    docstring)."""
    text = CUSTOMIZE_LIVE.read_text()
    assert "getent passwd 1000 >/dev/null || _uid_args=(--uid 1000)" in text


def test_the_ubuntu_bases_this_applies_to_are_still_ubuntu():
    """If grouper or stingray is ever rebased off Ubuntu the workaround stops
    applying, and this test says so instead of leaving dead code guarded by
    a flag nothing sets."""
    import json
    config = json.loads(BUILD_CONFIG.read_text())
    variants = {entry["id"]: entry for entry in config["variants"]}
    for variant in ("grouper", "stingray"):
        assert variants[variant]["base_image"].startswith("docker.io/library/ubuntu:"), variant
