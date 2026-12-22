"""scripts/lib/catalog_offer.py: which catalog targets the desktop app offers.

The answer must follow the evidence only: a pass counts for the target it ran
on, a failure stays until a newer pass, and a result that cannot be read is
neither a pass nor a failure (tunaOS#5971).
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import catalog_offer as offer

from tests.test_generate_catalog_snapshot import GEN

TODAY = date(2026, 12, 22)
OLD, NEW = "sha256:" + "a" * 64, "sha256:" + "b" * 64
TAG = "sha256:" + "1" * 64


def entry(key: str, digest: str = TAG, qualification: dict | None = None) -> dict:
    variant, flavor, platform = key.split(":")
    return {"targetKey": key, "target": {"variant": variant, "flavor": flavor, "platform": platform},
            "facts": {"digest": digest}, "qualification": qualification or {"status": "unqualified"},
            "availability": {"available": True},
            "publication": {"repository": f"ghcr.io/tuna-os/{variant}", "tag": flavor}}


def nightly(result: str = "pass", day: str = "2026-12-21", digest: str | None = TAG) -> dict:
    return {"date": day, "failed": [] if result == "pass" else ["usb/install"], "result": result,
            "run": "https://github.com/tuna-os/tunaOS/actions/runs/1", "test": "image-installer",
            "testedDigest": digest}


def overlay(pin: str | None = NEW, installer: str = "app@new", base: str = TAG) -> dict:
    return {"baseDigest": base, "installer": installer, "pin": f"app@{pin}" if pin else None}


def decide(entries, results=None, installers=None, unread=(), prior=None, commits=(), pre_fix_only=()):
    installers = {e["targetKey"]: overlay() for e in entries} if installers is None else installers
    return offer.app_offers(entries, results or {}, installers, set(unread), prior or {},
                            {OLD: "2026-10-01T00:00:00Z"}, set(commits), set(pre_fix_only), TODAY)


KDE = "fish:kde:linux/amd64"


@pytest.mark.parametrize("result, state, reason", [
    (nightly(), "offered", "test-passed"),
    (nightly("fail"), "withheld", "test-failed"),
    (nightly(digest=NEW), "offered", "test-passed"),
    (nightly(digest=NEW, day="2026-12-01"), "untested", "result-too-old"),
    (nightly(day="2026-10-01"), "offered", "test-passed"),
    (nightly("fail", day="2026-10-01", digest=NEW), "withheld", "test-failed"),
    (None, "untested", "no-installer-test"),
])
def test_the_newest_result_decides(result, state, reason):
    app = decide([entry(KDE)], {"fish:kde": result} if result else {})[KDE]
    assert (app["state"], app["reason"], app["evidence"]) == (state, reason, result)
    assert app["imageDigest"] == TAG


def test_a_pass_on_the_image_the_app_builds_from_never_gets_too_old():
    app = decide([entry(KDE)], {"fish:kde": nightly(digest=OLD, day="2026-11-01")},
                 {KDE: overlay(base=OLD)})[KDE]
    assert app["state"] == "offered"


def test_a_pass_counts_only_for_the_target_it_ran_on():
    keys = [KDE, "fish:kde:linux/arm64", "fish:kde:linux/amd64/v2", "fish:kde-nvidia:linux/amd64"]
    offers = decide([entry(k) for k in keys], {"fish:kde": nightly()})
    assert {k: (o["state"], o["reason"]) for k, o in offers.items()} == {
        keys[0]: ("offered", "test-passed"),
        keys[1]: ("untested", "platform-not-tested"),
        keys[2]: ("untested", "platform-not-tested"),
        keys[3]: ("untested", "nvidia-not-tested"),
    }
    for key in keys[1:]:
        assert offers[key]["evidence"] is None
        assert offers[key]["related"]["targetKey"] == KDE


def test_an_inherited_browser_receipt_is_not_the_targets_own_result():
    qualified = {"status": "qualified", "qualifiedAt": "2026-12-20T00:00:00Z", "receiptImageDigest": TAG,
                 "producer": {"repository": "tuna-os/escape-hatch", "runId": 7}}
    key = "fish:kde-nvidia:linux/amd64"
    offers = decide([entry(KDE, qualification=qualified),
                     entry(key, qualification={**qualified, "inheritedFrom": KDE})])
    assert offers[KDE]["state"] == "offered"
    assert offers[KDE]["evidence"]["run"] == "https://github.com/tuna-os/escape-hatch/actions/runs/7"
    assert offers[key]["state"] == "untested"


def test_a_newer_failure_beats_a_browser_receipt_and_a_newer_receipt_beats_a_failure():
    def app(day):
        return decide([entry(KDE, qualification={
            "status": "qualified", "qualifiedAt": f"{day}T00:00:00Z", "receiptImageDigest": TAG,
            "producer": {}})], {"fish:kde": nightly("fail")})[KDE]["state"]
    assert app("2026-12-20") == "withheld"
    assert app("2026-12-21") == "withheld"
    assert app("2026-12-22") == "offered"


def test_a_missing_result_keeps_the_prior_one_with_its_date():
    def prior(result):
        return {KDE: {"offer": {"app": {"state": "offered", "evidence": result}}}}
    kept = decide([entry(KDE)], prior=prior(nightly(day="2026-12-15")))[KDE]
    assert (kept["state"], kept["evidence"]["date"]) == ("offered", "2026-12-15")
    assert decide([entry(KDE)], prior=prior(nightly("fail", day="2026-10-01", digest=NEW)))[KDE]["state"] == "withheld"
    # A newer pass brings the target back without an edit anywhere.
    assert decide([entry(KDE)], {"fish:kde": nightly()}, prior=prior(nightly("fail", "2026-12-20")))[KDE]["state"] == "offered"


GNOME, ARM = "fish:gnome:linux/amd64", "fish:gnome:linux/arm64"


@pytest.mark.parametrize("installer, commits, only, state", [
    (overlay(pin=OLD), (), (), "withheld"),
    (overlay(pin=None, installer="app@old"), ("app@old",), (), "withheld"),
    (overlay(pin=None), (), [("fish", "gnome")], "withheld"),
    (overlay(pin=None), ("app@old",), (), "offered"),
    # Rebuilt with a newer installer: the receipts are history.
    (overlay(pin=NEW), ("app@old",), [("fish", "gnome")], "offered"),
])
def test_an_overlay_with_a_defective_installer_is_withheld_until_it_is_rebuilt(installer, commits, only, state):
    app = decide([entry(GNOME)], {"fish:gnome": nightly()}, {GNOME: installer}, commits=commits,
                 pre_fix_only=only)[GNOME]
    assert app["state"] == state
    assert (app["reason"] == offer.DEFECT) is (state == "withheld")


def test_the_defect_reaches_another_platform_until_its_own_overlay_is_rebuilt():
    def arm(pin):
        return decide([entry(GNOME), entry(ARM)], installers={
            GNOME: overlay(pin=None, installer="app@old"), ARM: overlay(pin=pin, installer="app@arm")},
            commits=["app@old"])[ARM]
    assert arm(None)["reason"] == offer.DEFECT
    assert arm(NEW)["reason"] == "platform-not-tested"


def test_an_overlay_that_cannot_be_read_is_not_a_pass():
    passed = {"fish:gnome": nightly()}
    assert decide([entry(GNOME)], passed, {}, unread=[GNOME])[GNOME]["reason"] == "installer-undetermined"
    prior = {GNOME: {"offer": {"app": {"installer": overlay(pin=OLD)}}}}
    assert decide([entry(GNOME)], passed, {}, unread=[GNOME], prior=prior)[GNOME]["state"] == "withheld"


def offered(count: int, state: str = "offered") -> dict[str, dict]:
    return {f"fish:f{n}:linux/amd64": {"targetKey": f"fish:f{n}:linux/amd64",
                                       "offer": {"app": {"state": state, "reason": "x"}}} for n in range(count)}


def test_many_targets_that_go_at_once_stop_the_refresh():
    prior = offered(60)
    few = {**prior, **offered(9, "untested")}
    offer.refuse_a_mass_drop(list(few.values()), prior)
    with pytest.raises(offer.OfferError, match="10 of 60"):
        offer.refuse_a_mass_drop(list({**prior, **offered(10, "untested")}.values()), prior)
    # The first run with the rule has nothing to compare with.
    offer.refuse_a_mass_drop(list(few.values()), {k: {"targetKey": k} for k in prior})


@pytest.mark.parametrize("body", [
    "", "[]", '{"cells": {}}', '{"cells": {"fish:kde": {"image_installer": {"verdict": "untested"}}}}',
    '{"cells": {"fish:kde": {"image_installer": {"verdict": "pass", "date": ""}}}}',
])
def test_unreadable_or_empty_results_are_an_error(tmp_path, body):
    path = tmp_path / "provenance.json"
    path.write_text(body)
    with pytest.raises(offer.OfferError):
        offer.load_results(path)


def test_the_committed_board_is_readable():
    results = offer.load_results(ROOT / "docs" / "matrix-provenance.json")
    assert {r["result"] for r in results.values()} <= {"pass", "fail"}


def test_a_late_nightly_run_is_reported():
    assert offer.nightly_is_late({"a": nightly(day="2026-12-19")}, TODAY) is None
    assert "2026-12-18" in offer.nightly_is_late({"a": nightly(day="2026-12-18")}, TODAY)


def test_the_installer_of_an_overlay_is_read_by_tag_and_by_digest():
    config = {"config": {"Labels": {offer.PIN_LABEL: "app@" + NEW, offer.INSTALLER_LABEL: "app@c"}}}
    index = {"manifests": [{"digest": TAG, "platform": {"os": "linux", "architecture": "amd64"},
                            "annotations": {GEN.BASE_LABEL: OLD}}]}

    def fetch(ref, want_config):
        if want_config:
            return json.dumps(config).encode() if ref == f"r/live-overlay@{TAG}" else None
        return json.dumps(index).encode() if ref == "r/live-overlay:fish-kde" else None

    pin = {"installer": "app@c", "pin": "app@" + NEW}
    assert GEN.observe_installer(fetch, "r/live-overlay:fish-kde", "linux/amd64") == {**pin, "baseDigest": OLD}
    assert GEN.observe_installer(fetch, f"r/live-overlay@{TAG}", "linux/amd64") == {**pin, "baseDigest": None}
    assert GEN.observe_installer(fetch, "r/live-overlay:fish-xfce", "linux/amd64") is None


def test_the_generator_adds_offers_only_when_asked(tmp_path, capsys):
    prior = tmp_path / "prior.json"
    prior.write_text(json.dumps({"schemaVersion": 1, "kind": "catalog-snapshot",
                                 "generatedAt": "2026-12-22T00:00:00Z", "targets": []}))
    out = tmp_path / "out.json"
    base = ["--offline", "--prior", str(prior), "--producer-revision", "x", "--output", str(out)]
    assert GEN.main(base) == 0
    assert not any("offer" in e for e in json.loads(out.read_text())["targets"])
    assert GEN.main([*base, "--installer-results", str(ROOT / "docs" / "matrix-provenance.json")]) == 0
    doc = json.loads(out.read_text())
    assert doc["snapshotDigest"] == GEN.sha256(GEN.canonical(doc["targets"]))
    assert {e["offer"]["app"]["state"] for e in doc["targets"]} <= {"offered", "untested", "withheld"}
    out.unlink()
    assert GEN.main([*base, "--installer-results", str(tmp_path / "missing.json")]) == 1
    assert not out.exists()
    assert "missing.json" in capsys.readouterr().err
