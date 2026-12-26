"""tunaOS#6062: /etc/foomatic/hashes.d/hashes.new must carry the policy label.

A clean boot of albacore:gnome had the file labelled etc_runtime_t while the
image's policy says etc_t, so `restorecon -nv` reported it. A tmpfiles.d `z`
line relabels it from the policy on every boot, and does nothing when the
file is absent.

Falsification: delete the file or change the type letter and the test fails.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONF = ROOT / "system_files/usr/lib/tmpfiles.d/tunaos-foomatic-hashes.conf"


def test_hashes_new_is_relabelled_from_the_policy():
    lines = [ln.split() for ln in CONF.read_text().splitlines() if ln.strip() and not ln.startswith("#")]
    assert lines == [["z", "/etc/foomatic/hashes.d/hashes.new", "-", "-", "-", "-", "-"]]
