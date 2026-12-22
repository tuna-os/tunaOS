"""tunaOS#5971: a new receipt comes from tuna-os/escape-hatch, and only from there.

The browser builder moved from tuna-os/iso-builder to tuna-os/escape-hatch, and
its receipts name the new repository and workflow. validate() still required
iso-builder's, so no target could be qualified again. The receipts committed
before the move stay valid by digest; iso-builder is refused for any other one,
and so is its own copy of the strict harness (tunaOS#5522), which no committed
receipt used.

Falsification: behavioural. With PRODUCER["repository"] set back to
tuna-os/iso-builder, test_a_receipt_from_escape_hatch_validates fails.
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

COMMITTED = sorted(RECEIPT.RECEIPTS_DIR.glob("*.json"))
RETIRED = RECEIPT._retired_producer_receipts()


@pytest.fixture
def receipt(monkeypatch):
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    monkeypatch.setattr(RECEIPT, "published_image", lambda variant, flavor: data["target"]["image"])
    return data


def test_a_receipt_from_escape_hatch_validates(receipt):
    assert receipt["producer"]["repository"] == "tuna-os/escape-hatch"
    RECEIPT.validate(receipt)


@pytest.mark.parametrize("producer", [
    pytest.param({"repository": "someone/escape-hatch"}, id="fork"),
    pytest.param({"workflow": ".github/workflows/iso-builder-strict-reuse.yml"}, id="other-workflow"),
    pytest.param({"workflow": ".github/workflows/ci.yml"}, id="old-workflow-name"),
    pytest.param({"ref": "refs/heads/feature"}, id="other-branch"),
    pytest.param({"repository": "tuna-os/media-writer"}, id="media-writer"),
    pytest.param(dict(RECEIPT.RETIRED_PRODUCER), id="new-receipt-from-iso-builder"),
])
def test_any_other_producer_is_refused(receipt, producer):
    receipt["producer"].update(producer)
    with pytest.raises(RECEIPT.ReceiptError, match="producer[.]"):
        RECEIPT.validate(receipt)


@pytest.mark.parametrize("harness", ["tuna-os/iso-builder", "tuna-os/escape-hatch", "someone/tunaOS"])
def test_any_other_harness_is_refused(receipt, harness):
    receipt["harness"] = {"repository": harness, "revision": receipt["producer"]["sha"]}
    with pytest.raises(RECEIPT.ReceiptError, match="harness.repository must be"):
        RECEIPT.validate(receipt)


def test_the_list_of_retired_receipts_names_only_committed_ones():
    """A line without its receipt would admit a file that nobody reviewed."""
    assert RETIRED <= {f"sha256:{path.stem}" for path in COMMITTED}


def test_the_committed_receipts_of_the_retired_producer_stay_valid():
    for evidence in RETIRED:
        assert RECEIPT.load(evidence)["producer"]["repository"] == "tuna-os/iso-builder"


def test_an_altered_retired_receipt_is_refused():
    receipt = copy.deepcopy(RECEIPT.load(min(RETIRED)))
    receipt["qualifiedAt"] = "2026-12-22T00:00:00Z"
    with pytest.raises(RECEIPT.ReceiptError, match="producer.repository"):
        RECEIPT.validate(receipt)
