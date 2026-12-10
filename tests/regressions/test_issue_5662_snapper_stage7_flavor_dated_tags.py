"""tunaOS#5662: stage 7 of a flavor-dated sibling (snapper:gnome) switches to a real other build.

What shipped: image-installer run 48599498654 (snapper:gnome). Snapper
publishes `gnome` and `gnome-YYYYMMDD`, no `nightly-*`. `sibling_candidate.py`
saw no nightly tag and returned the baseline, which the installed system
already boots; bootc refused ("same fs-verity digest as the existing Booted
deployment").

Falsification: behavioural. Drop the `flavor=` argument from main() or restore
`pick()` from origin/main: the pick is the baseline in every test below.
"""

import importlib.util
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPO = "ghcr.io/tuna-os/snapper"
D10, D09, D08, D05 = ("sha256:" + c * 64 for c in "abcd")
NEWER = "sha256:" + "e" * 64
TAGS = {
    "gnome": D10,
    "gnome-20261210": D10,
    "gnome-20261209": D09,
    "gnome-20261208": D08,
    "kde-20261211": NEWER,  # another flavor never counts
    "gnome-20261205": D05,
}


def load():
    spec = importlib.util.spec_from_file_location(
        "sibling_candidate", ROOT / "scripts/installer-e2e/sibling_candidate.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def pick(baseline, tags=TAGS):
    def digest(ref):
        tag = ref.rpartition(":")[2]
        if tag not in tags:
            raise subprocess.CalledProcessError(1, ["skopeo"])
        return tags[tag]

    return load().pick(REPO, baseline, list(tags), digest, flavor="gnome")


def test_flavor_comes_from_the_image_tag():
    m = load()
    assert m.flavor_of("ghcr.io/tuna-os/snapper:gnome") == "gnome"
    assert m.flavor_of("ghcr.io/tuna-os/brussels:latest") == ""
    assert m.flavor_of("ghcr.io/tuna-os/brussels") == ""


def test_the_newest_build_switches_to_the_previous_build_not_to_itself():
    got = pick(D10)
    assert got != D10, "bootc refuses a switch to the booted digest (run 48599498654)"
    assert got == D09


def test_a_newer_build_is_preferred():
    assert pick(D09) == D10


def test_an_unlisted_baseline_gets_itself():
    assert pick(NEWER) == NEWER


def test_the_only_build_gets_itself():
    assert pick(D10, {"gnome": D10, "gnome-20261210": D10}) == D10


def test_an_unreadable_tag_is_skipped():
    listed = ["gnome-20261210", "gnome-20261209", "gnome-20261208"]
    known = {"gnome-20261210": D10, "gnome-20261208": D08}

    def digest(ref):
        tag = ref.rpartition(":")[2]
        if tag not in known:
            raise subprocess.CalledProcessError(1, ["skopeo"])
        return known[tag]

    assert load().pick(REPO, D10, listed, digest, flavor="gnome") == D08
