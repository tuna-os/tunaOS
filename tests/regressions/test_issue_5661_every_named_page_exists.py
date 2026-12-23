"""tunaOS#5661: pages-snapper.conf named a page that gnome-setup did not have.

gnome-setup logs "Pages config contains unsupported page" and skips a name
that `build_page_for_name` in src/window.rs does not match. The Snapper flow
named `user`, no patch added it, and the installed system had no account
(image-installer run 51308820651, both lanes). Each page name in our
pages.conf files must be a page of the pinned upstream or a match arm that a
patch of the series adds.

Falsification: structural. Remove patches/0012-*.patch and the
pages-snapper.conf case fails on `user`.
"""

import configparser
import re
from pathlib import Path

import pytest

FRONTENDS = Path(__file__).resolve().parents[2] / "installer-medium" / "frontends"
PATCHES = FRONTENDS / "gnome-setup" / "patches"
# The match arms of build_page_for_name at GNOME_SETUP_PIN. Read src/window.rs
# again when PIN moves.
UPSTREAM_PIN = "31edecb463b72de27f590049fb8eb730e22e29e1"
UPSTREAM_PAGES = {
    "installer-welcome", "installer", "recovery-key", "installer-done", "language",
    "keyboard", "prerelease-warning", "eula", "try-or-install",
}  # fmt: skip


def patched_pages() -> set[str]:
    """The match arms that the series adds to src/window.rs."""
    pages: set[str] = set()
    for patch in sorted(PATCHES.glob("0*.patch")):
        for part in patch.read_text().split("diff --git ")[1:]:
            if part.startswith("a/src/window.rs "):
                pages |= set(re.findall(r'^\+\s+"([a-z-]+)" => ', part, re.M))
    return pages


def test_the_upstream_list_belongs_to_the_pin():
    assert f"GNOME_SETUP_PIN={UPSTREAM_PIN}" in (FRONTENDS / "gnome-setup" / "PIN").read_text().splitlines()


@pytest.mark.parametrize("name", ["pages.conf", "pages-snapper.conf"])
def test_every_page_of_the_flow_exists(name):
    config = configparser.RawConfigParser(strict=False)
    config.read(FRONTENDS / "gnome" / name)
    flow = [page for page in config["modes"]["live-initial-setup"].split(";") if page]
    assert flow
    unknown = set(flow) - UPSTREAM_PAGES - patched_pages()
    assert not unknown, f"gnome-setup skips these pages of {name}: {sorted(unknown)}"
