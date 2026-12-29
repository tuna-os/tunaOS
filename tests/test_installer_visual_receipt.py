"""The image-installer visual receipt fails closed (#4103).

Fixture frames only: never runtime evidence for any image.
"""

import importlib.util
import json
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
CORPUS = "tests/fixtures/install-checkpoints-v1/regions"
DIGEST = "sha256:" + "a" * 64
SIZE = (1280, 800)


def load():
    sys.path.insert(0, str(ROOT / "scripts" / "installer-e2e"))
    spec = importlib.util.spec_from_file_location(
        "visual_receipt", ROOT / "scripts" / "installer-e2e" / "visual_receipt.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(tmp_path, monkeypatch, fault=None):
    mod = load()
    ic = mod.checkpoints()
    assets = {**ic.journey_assets("yellowfin"),
              "about": f"{CORPUS}/logo-marlin.png",
              "wallpaper": f"{CORPUS}/wallpaper-marlin.png"}
    monkeypatch.setattr(ic, "journey_assets", lambda _: assets)
    monkeypatch.setattr(ic, "HAVE_OCR", True)
    monkeypatch.setattr(ic, "ocr", lambda path: "about yellowfin 10")
    wallpaper_sha = ic.InstalledJourney.digest(ROOT / assets["wallpaper"])

    def root(command, timeout=120):
        if "os-release" in command:
            return 0, 'NAME="Yellowfin"\nVERSION_ID="10"'
        if "boot_id" in command:
            return 0, "boot-1"
        if "bootc status" in command:
            booted = "sha256:" + ("b" if fault == "digest" else "a") * 64
            return 0, json.dumps({"status": {"booted": {"image": {"imageDigest": booted}}}})
        if "picture-uri" in command:
            uri = "file:///usr/share/backgrounds/tunaos/tunaos-default.jpg"
            return 0, f"'{uri}'\n'{uri}'\n{wallpaper_sha}  default.jpg"
        return 0, "active"

    def shot(name):
        if fault == "missing" and "about" in name:
            return None
        with Image.open(ROOT / assets["wallpaper"]) as source:
            frame = ImageOps.fit(source.convert("RGB"), SIZE)
        if "about" in name and fault != "stale":
            frame = Image.new("RGB", SIZE, (90, 90, 90))
            logo = "logo-bonito.png" if fault == "mark" else "logo-marlin.png"
            with Image.open(ROOT / CORPUS / logo) as mark:
                frame.paste(mark.convert("RGB").resize((256, 200)), (614, 128))
        path = tmp_path / f"usb-{name}.png"
        frame.save(path)
        return path

    medium = tmp_path / "medium.iso"
    medium.write_bytes(b"medium")
    return mod.collect("yellowfin:gnome", "usb", root, shot, medium=medium,
                       booted=DIGEST, baseline=DIGEST, evidence=tmp_path,
                       sleep=lambda _: None)


def outcomes(receipt):
    return {row["id"]: row["outcome"] for row in receipt["assertions"]}


def test_uncaptured_assertions_keep_the_receipt_from_passing(tmp_path, monkeypatch):
    receipt = run(tmp_path, monkeypatch)
    assert outcomes(receipt) == {"splash": "not-run", "greeter": "not-run",
                                 "wallpaper": "passed", "about": "passed",
                                 "image-binding": "passed"}
    assert receipt["outcome"] == "not-run"
    assert receipt["booted_digest"] == DIGEST
    assert len(receipt["medium_sha256"]) == 64
    about = next(r for r in receipt["assertions"] if r["id"] == "about")
    assert len(about["artifact"]["sha256"]) == 64
    assert (tmp_path / "usb-visual-receipt.json").is_file()


@pytest.mark.parametrize("fault, assertion, outcome", [
    ("missing", "about", "not-run"),
    ("mark", "about", "failed"),
    ("stale", "about", "failed"),
    ("digest", "image-binding", "failed"),
])
def test_fault_is_not_a_pass(tmp_path, monkeypatch, fault, assertion, outcome):
    receipt = run(tmp_path, monkeypatch, fault)
    assert outcomes(receipt)[assertion] == outcome
    if outcome == "failed":
        assert receipt["outcome"] == "failed"


def test_only_the_chosen_cell_is_collected():
    mod = load()
    assert mod.wanted("yellowfin:gnome")
    assert not mod.wanted("yellowfin:kde")
    assert not mod.wanted("skipjack:gnome")


def test_a_broken_capture_is_recorded_and_never_raises(tmp_path):
    mod = load()
    note = mod.record("yellowfin:gnome", "usb", None, None, medium=tmp_path, booted=DIGEST,
                      baseline=DIGEST, evidence=tmp_path / "absent")
    assert note["outcome"] == "not-run"
