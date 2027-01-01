"""tunaOS#6107: the tacklebox pin checks the offline payload before it packs it.

ISOs from scripts/build-iso-tacklebox.sh carry no media-input.json, so
scripts/live-media-preflight.sh reports "not run" for their payload. At
401e9e4 nothing else hashed it either: a layer damaged in the staged store was
packed into LiveOS/store.squashfs.img and shipped. tacklebox a8f1f0c
(tacklebox#604) reads every payload layer back from the staged store, compares
its digest, and fails the build on a mismatch. The behaviour itself is tested
there, by TestBuildOfflineStorePayloads_FailedVerifyPacksNothing.

Falsification: structural. Put back the pin 401e9e4, or any earlier pin the
sibling tests list, and the test fails.
"""

from __future__ import annotations

import re
import runpy
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]

OLDER_PINS = runpy.run_path(
    str(Path(__file__).with_name("test_issue_5955_tacklebox_installs_extra_data_flatpaks.py"))
)["PINS_THAT_REFUSE_APPLY_EXTRA"]
PINS_THAT_PACK_UNCHECKED_LAYERS = OLDER_PINS | {"401e9e4b40a9847d2b3f45459046ba9da9ba4285"}


def test_tacklebox_pin_verifies_payload_layers_before_packing() -> None:
    pin = yaml.safe_load((ROOT / "image-versions.yaml").read_text())["downloads"]["tacklebox"]
    assert re.fullmatch(r"[0-9a-f]{40}", pin), pin
    assert pin not in PINS_THAT_PACK_UNCHECKED_LAYERS, (
        f"tacklebox {pin[:7]} packs the offline store without checking its layers (tacklebox#604)"
    )
