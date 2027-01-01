"""tunaOS#5494: a sibling's stage 7 never switches to an older nightly.

What shipped: image-installer run 47394151031 (brussels:xfce) installed
nightly-20261204 (sha256:ebf1c2c2, bootc 1.17.4) and `sibling_candidate.py`
picked "the newest nightly tag that is not the baseline": nightly-20261202
(sha256:baab9d53, bootc 1.16.7). The two builds differ only in bootc, so
stage 7 was a bootc downgrade. The switch ended (rc=0 at 184 s), and the
reboot into the older build stopped in emergency mode (cdrom-7-failed.png).

What the test holds: with the tags of ghcr.io/tuna-os/brussels on
2026-12-04, the pick is the baseline digest, not nightly-20261202. A nightly
that is newer than the baseline is still the pick. When no dated tag names the
baseline, the age of the tags is unknown, and the pick is the baseline.

Falsification: behavioural. Restore `pick()` from origin/main and the first
test gets sha256:baab9d53 (nightly-20261202), as in run 47394151031.
"""

import importlib.util
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPO = "ghcr.io/tuna-os/brussels"

NIGHTLY_1204 = "sha256:ebf1c2c2caab1392afd71fc4beb93d1d69e0a7d16bb9316913708c8baee53278"
NIGHTLY_1202 = "sha256:baab9d5362fb44550ad9152cfda36c786e7d85a97d8e8f952e97e93f45725248"
NIGHTLY_1201 = "sha256:" + "3" * 64
NEWER = "sha256:" + "e" * 64

# `skopeo list-tags docker://ghcr.io/tuna-os/brussels` on 2026-12-05 (cut);
# :latest is nightly-20261204, and there is no nightly-20261203.
TAGS_1204 = {
    "latest": NIGHTLY_1204,
    "nightly": NIGHTLY_1204,
    "nightly-20261204": NIGHTLY_1204,
    "2f50368dfd399421f32c473d5f30017f80f111f0": NIGHTLY_1204,
    "nightly-20261202": NIGHTLY_1202,
    "7eab857b453c603f555cf1ad8a6196c3f09610db": NIGHTLY_1202,
    "nightly-20261201": NIGHTLY_1201,
}


def load():
    spec = importlib.util.spec_from_file_location(
        "sibling_candidate", ROOT / "scripts/installer-e2e/sibling_candidate.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def pick(baseline, tags):
    seen = []

    def digest(ref):
        seen.append(ref.rpartition(":")[2])
        tag = ref.rpartition(":")[2]
        if tag not in tags:
            raise subprocess.CalledProcessError(1, ["skopeo", "inspect", ref])
        return tags[tag]

    return load().pick(REPO, baseline, list(tags), digest), seen


def test_the_newest_baseline_switches_to_itself_not_to_the_previous_nightly():
    got, seen = pick(NIGHTLY_1204, TAGS_1204)
    assert got != NIGHTLY_1202, (
        "stage 7 switches to an older build: a bootc downgrade (run 47394151031)"
    )
    assert got == NIGHTLY_1204
    # The walk stops at the baseline: no older tag is read.
    assert seen == ["nightly-20261204"]


def test_a_nightly_newer_than_the_baseline_is_the_candidate():
    tags = {**TAGS_1204, "nightly-20261205": NEWER}
    assert pick(NIGHTLY_1204, tags)[0] == NEWER


def test_an_older_baseline_gets_the_newer_nightly_not_an_older_one():
    assert pick(NIGHTLY_1202, TAGS_1204)[0] == NIGHTLY_1204


def test_a_baseline_that_no_dated_tag_names_gets_itself():
    # :latest from a build that wrote no dated tag: every dated tag may be older.
    assert pick(NEWER, TAGS_1204)[0] == NEWER


def test_a_tag_that_skopeo_cannot_read_is_skipped():
    # nightly-20261205 is listed, and its manifest is gone.
    listed = ["nightly-20261205", *TAGS_1204]
    seen = []

    def digest(ref):
        tag = ref.rpartition(":")[2]
        seen.append(tag)
        if tag not in TAGS_1204:
            raise subprocess.CalledProcessError(1, ["skopeo"])
        return TAGS_1204[tag]

    assert load().pick(REPO, NIGHTLY_1204, listed, digest) == NIGHTLY_1204
    assert seen == ["nightly-20261205", "nightly-20261204"]


def test_a_baseline_that_is_no_digest_gets_no_candidate():
    assert pick("", TAGS_1204)[0] == ""


def test_a_testing_channel_sibling_never_gets_an_older_testing_build():
    """ghcr.io/tuna-os/athens:testing has testing-YYYYMMDD tags only (#5129).

    Read as a flavor name, `testing` gave the previous build: a downgrade.
    """
    module = load()
    image = "ghcr.io/tuna-os/athens:testing"
    tags = {"testing": NEWER, "testing-20261231": NEWER, "testing-20261230": NIGHTLY_1204}

    def picked(baseline):
        return module.pick(
            "ghcr.io/tuna-os/athens", baseline, list(tags), lambda ref: tags[ref.rpartition(":")[2]],
            flavor=module.flavor_of(image), dated_tag=module.dated_re(image),
        )

    assert picked(NEWER) == NEWER
    assert picked(NIGHTLY_1204) == NEWER
    assert module.dated_re("ghcr.io/tuna-os/brussels:latest") is module.NIGHTLY_RE
