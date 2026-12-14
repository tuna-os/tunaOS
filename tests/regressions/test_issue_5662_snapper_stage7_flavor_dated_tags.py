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
import os
import subprocess
import sys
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


def test_an_unlisted_baseline_gets_no_candidate():
    # Age unknown: returning the baseline would switch to the booted digest.
    assert pick(NEWER) == ""


def test_the_only_build_gets_no_candidate():
    got = pick(D10, {"gnome": D10, "gnome-20261210": D10})
    assert got == "", "an empty candidate skips stage 7 instead of the same-digest switch (#5662)"


def test_an_unreadable_tag_is_skipped():
    listed = ["gnome-20261210", "gnome-20261209", "gnome-20261208"]
    known = {"gnome-20261210": D10, "gnome-20261208": D08}

    def digest(ref):
        tag = ref.rpartition(":")[2]
        if tag not in known:
            raise subprocess.CalledProcessError(1, ["skopeo"])
        return known[tag]

    assert load().pick(REPO, D10, listed, digest, flavor="gnome") == D08


def run_cli(tmp_path, tags, baseline):
    """Run sibling_candidate.py as the workflow does, with a stubbed skopeo."""
    stub = tmp_path / "skopeo"
    stub.write_text(
        f"#!{sys.executable}\n"
        "import json, sys\n"
        f"TAGS = {tags!r}\n"
        "args = sys.argv[1:]\n"
        "if args[0] == 'list-tags':\n"
        "    print(json.dumps({'Tags': list(TAGS)}))\n"
        "elif args[0] == 'inspect':\n"
        "    tag = args[-1].rpartition(':')[2]\n"
        "    if tag not in TAGS:\n"
        "        sys.exit(1)\n"
        "    print(TAGS[tag])\n"
        "else:\n"
        "    sys.exit(1)\n"
    )
    stub.chmod(0o755)
    env = dict(os.environ, PATH=f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts/installer-e2e/sibling_candidate.py"),
         f"{REPO}:gnome", baseline],
        capture_output=True, text=True, env=env, check=False,
    )


def test_main_forwards_the_flavor_from_the_image_tag(tmp_path):
    # CLI-level: dropping flavor= from main() makes this print D10, not D09.
    run = run_cli(tmp_path, TAGS, D10)
    assert run.returncode == 0, run.stderr
    assert run.stdout.strip() == D09


def test_main_prints_no_candidate_for_the_only_build(tmp_path):
    run = run_cli(tmp_path, {"gnome": D10, "gnome-20261210": D10}, D10)
    assert run.returncode == 0, run.stderr
    assert run.stdout.strip() == ""
