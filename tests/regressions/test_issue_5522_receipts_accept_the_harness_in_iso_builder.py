"""tunaOS#5522: a receipt's harness is tunaOS at a pin, or iso-builder at its own commit.

iso-builder ran the strict harness from tuna-os/tunaOS 371bd482 (#5078), a
commit on no tunaOS branch, until iso-builder#724 moved the harness into
iso-builder (harness/). A receipt made after that names
{"repository": "tuna-os/iso-builder", "revision": <producer.sha>};
scripts/lib/qualification_receipt.py refused it with "harness.repository must
be 'tuna-os/tunaOS'", so the first receipt from the moved harness
(marlin:pantheon, iso-builder run 47545585517) could not be imported. The test
holds both shapes valid, and refuses an iso-builder harness at another commit
or a harness from another repository.

Falsification: behavioural. With the unfixed validate() (origin/main before
this change), test_a_receipt_from_the_harness_in_iso_builder_validates_at_the_
producer_commit raises "harness.repository must be 'tuna-os/tunaOS'" and
fails, and the refusal test that expects "must be the producer commit" fails
on the message.
"""
import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests/fixtures/browser-iso-qualification-v1/receipt.json"
sys.path.insert(0, str(ROOT / "scripts"))
from lib import qualification_receipt as RECEIPT  # noqa: E402


@pytest.fixture
def receipt(monkeypatch):
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    monkeypatch.setattr(RECEIPT, "published_image", lambda variant, flavor: data["target"]["image"])
    return data


def test_a_receipt_made_with_the_tunaos_pin_still_validates(receipt):
    assert receipt["harness"]["repository"] == "tuna-os/tunaOS"
    RECEIPT.validate(receipt)


def test_a_receipt_from_the_harness_in_iso_builder_validates_at_the_producer_commit(receipt):
    moved = copy.deepcopy(receipt)
    moved["harness"] = {"repository": "tuna-os/iso-builder", "revision": moved["producer"]["sha"]}
    RECEIPT.validate(moved)


@pytest.mark.parametrize("harness, message", [
    ({"repository": "tuna-os/iso-builder", "revision": "4" * 40}, "must be the producer commit"),
    ({"repository": "someone/iso-builder", "revision": "3" * 40}, "harness.repository must be"),
])
def test_any_other_harness_is_refused(receipt, harness, message):
    other = copy.deepcopy(receipt)
    other["harness"] = harness
    with pytest.raises(RECEIPT.ReceiptError, match=message):
        RECEIPT.validate(other)
