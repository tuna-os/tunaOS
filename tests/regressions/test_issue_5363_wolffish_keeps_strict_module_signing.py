"""tunaOS#5363: wolffish keeps strict module signing, so it ships no NVIDIA flavor.

The wolffish kernel comes from Construct's config in
`wolfi/recipes/linux.yaml` (tuna-os/tunaos-packages). It signs modules with a
key that exists only inside the build, sets `CONFIG_MODULE_SIG_FORCE=y` and
`CONFIG_LOCK_DOWN_KERNEL_FORCE_INTEGRITY=y`, and never ships the key. A module
built later therefore cannot load, including the NVIDIA driver. The maintainer
chose option 1 on 2026-12-04: keep strict signing, no wolffish `-nvidia` flavor,
nouveau only. Option 2 (co-build the modules in the kernel recipe) waits for a
real request, and option 3 (a persistent signing key) needs the owner.

The in-repo half of that decision is `tunaos.toml`: a wolffish `-nvidia` flavor
would produce an image whose driver cannot load. docs/WOLFFISH.md records the
reason. These tests hold both so the flavor cannot appear without the decision
being revisited.

Falsification: add a wolffish flavor whose id contains `nvidia`, or drop the
signing facts from the notes, and the tests fail.
"""

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NOTES = ROOT / "docs" / "WOLFFISH.md"


def _wolffish_flavors() -> list[str]:
    config = tomllib.loads((ROOT / "tunaos.toml").read_text(encoding="utf-8"))
    return [flavor["id"] for flavor in config["variants"]["wolffish"]["flavors"]]


def test_wolffish_declares_no_nvidia_flavor():
    flavors = _wolffish_flavors()
    assert flavors, "the wolffish variant lost its flavors"
    assert not [f for f in flavors if "nvidia" in f], (
        "a wolffish NVIDIA flavor cannot load its driver: the kernel forces "
        "signatures with a throwaway build key (tunaOS#5363). Revisit option 2 "
        "in docs/WOLFFISH.md before adding one"
    )


def test_the_notes_record_strict_signing_and_the_decision():
    notes = NOTES.read_text(encoding="utf-8")
    assert "CONFIG_MODULE_SIG_FORCE=y" in notes
    assert "CONFIG_LOCK_DOWN_KERNEL_FORCE_INTEGRITY=y" in notes
    assert "no `-nvidia` flavor" in notes
    assert "nouveau" in notes
    assert "option 1" in notes.lower()
    # The two alternatives and their owners stay visible.
    assert "co-build" in notes.lower()
    assert "owner" in notes
