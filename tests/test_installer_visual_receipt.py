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


BLOCKED_FAULTS = ("empty-ocr", "exit-before", "exit-during", "never-painted", "blank", "stale",
                  "boot-id", "no-image", "no-baseline", "no-medium", "empty-name")


def run(tmp_path, monkeypatch, fault=None, calls=None):
    mod = load()
    ic = mod.checkpoints()
    # The verdicts must not depend on ImageMagick: the CI test job has none.
    monkeypatch.setattr(ic, "IM", None)
    assets = {**ic.journey_assets("yellowfin"),
              "about": f"{CORPUS}/logo-marlin.png",
              "wallpaper": f"{CORPUS}/wallpaper-marlin.png"}
    monkeypatch.setattr(ic, "journey_assets", lambda _: assets)
    monkeypatch.setattr(ic, "HAVE_OCR", True)

    def ocr(path):
        name = Path(path).name
        if fault == "empty-ocr":
            return "  \n"
        if "about" in name and (fault == "never-painted"
                                or fault == "slow" and name.split(".")[0][-1] in "12"):
            return "12:00"
        if fault == "crash-joined" and "wallpaper" in name:
            return "kernelpanic"
        if fault == "crash-about" and "about" in name:
            return "Kernel panic"
        return "about yellowfin 10"

    monkeypatch.setattr(ic, "ocr", ocr)
    wallpaper_sha = ic.InstalledJourney.digest(ROOT / assets["wallpaper"])
    calls = {} if calls is None else calls
    calls.update({"is-active": 0, "boot_id": 0, "stop": 0})

    def root(command, timeout=120):
        if "os-release" in command:
            name = "" if fault == "empty-name" else "Yellowfin"
            return 0, f'NAME="{name}"\nVERSION_ID="10"'
        if "boot_id" in command:
            calls["boot_id"] += 1
            if fault == "boot-id":
                return 1, "no answer"
            return 0, f"boot-{calls['boot_id'] if fault == 'rebooted' else 1}"
        if "bootc status" in command:
            booted = "sha256:" + ("b" if fault == "digest" else "a") * 64
            image = None if fault == "no-image" else {"imageDigest": booted}
            return 0, json.dumps({"status": {"booted": {"image": image}}})
        if "picture-uri" in command:
            uri = "file:///usr/share/backgrounds/tunaos/tunaos-default.jpg"
            if fault == "uri":
                uri = "file:///usr/share/backgrounds/gnome/other.jpg"
            sha = "0" * 64 if fault == "bytes" else wallpaper_sha
            return 0, f"'{uri}'\n'{uri}'\n{sha}  default.jpg"
        if "is-active" in command:
            calls["is-active"] += 1
            if fault == "exit-before" or fault == "exit-during" and calls["is-active"] > 1:
                return 3, "inactive"
        if "systemd-run" in command and fault == "launch-timeout":
            return 1, "no answer"
        if "--user stop" in command:
            calls["stop"] += 1
            if fault == "stop":
                return 1, "stop timed out"
        return 0, "active"

    def shot(name):
        if fault == "missing" and "about" in name:
            return None
        with Image.open(ROOT / assets["wallpaper"]) as source:
            frame = ImageOps.fit(source.convert("RGB"), SIZE)
        if fault == "wallpaper-frame":
            frame = ImageOps.invert(frame)
        if fault == "blank":
            frame = Image.new("RGB", SIZE, (0, 0, 0))
        elif "about" in name and fault != "stale":
            frame = Image.new("RGB", SIZE, (90, 90, 90))
            logo = "logo-bonito.png" if fault == "mark" else "logo-marlin.png"
            with Image.open(ROOT / CORPUS / logo) as mark:
                frame.paste(mark.convert("RGB").resize((256, 200)), (614, 128))
        path = tmp_path / f"usb-{name}.png"
        frame.save(path)
        return path

    medium = tmp_path / "medium.iso"
    if fault != "no-medium":
        medium.write_bytes(b"medium")
    now = [0.0]

    def sleep(seconds):
        now[0] += seconds

    return mod.collect("yellowfin:gnome", "usb", root, shot, medium=medium, booted=DIGEST,
                       baseline="" if fault == "no-baseline" else DIGEST, evidence=tmp_path,
                       sleep=sleep, clock=lambda: now[0])


def outcomes(receipt):
    return {row["id"]: row["outcome"] for row in receipt["assertions"]}


def row(receipt, name):
    return next(r for r in receipt["assertions"] if r["id"] == name)


def test_uncaptured_assertions_keep_the_receipt_from_passing(tmp_path, monkeypatch):
    receipt = run(tmp_path, monkeypatch)
    assert outcomes(receipt) == {"splash": "not-run", "greeter": "not-run",
                                 "wallpaper": "passed", "about": "passed",
                                 "cleanup": "passed", "image-binding": "passed"}
    assert receipt["outcome"] == "not-run"
    assert receipt["booted_digest"] == DIGEST
    assert receipt["boot_id"] == "boot-1"
    # The medium is built in the same run and carries injected SSH access.
    assert receipt["proof_class"] == "modified-canary"
    assert len(receipt["medium_sha256"]) == 64
    assert len(row(receipt, "about")["artifact"]["sha256"]) == 64
    assert (tmp_path / "usb-visual-receipt.json").is_file()


@pytest.mark.parametrize("fault, assertion, outcome", [
    ("missing", "about", "not-run"),
    ("mark", "about", "failed"),
    ("stale", "about", "blocked"),
    ("never-painted", "about", "blocked"),
    ("blank", "wallpaper", "blocked"),
    ("empty-ocr", "wallpaper", "blocked"),
    ("empty-ocr", "about", "blocked"),
    ("crash-joined", "wallpaper", "failed"),
    ("crash-about", "about", "failed"),
    ("uri", "wallpaper", "failed"),
    ("bytes", "wallpaper", "failed"),
    ("wallpaper-frame", "wallpaper", "failed"),
    ("exit-before", "about", "blocked"),
    ("exit-during", "about", "blocked"),
    ("empty-name", "about", "blocked"),
    ("stop", "cleanup", "blocked"),
    ("digest", "image-binding", "failed"),
    ("rebooted", "image-binding", "failed"),
    ("boot-id", "image-binding", "blocked"),
    ("no-image", "image-binding", "blocked"),
    ("no-baseline", "image-binding", "blocked"),
    ("no-medium", "image-binding", "blocked"),
])
def test_fault_is_not_a_pass(tmp_path, monkeypatch, fault, assertion, outcome):
    receipt = run(tmp_path, monkeypatch, fault)
    assert outcomes(receipt)[assertion] == outcome
    assert receipt["outcome"] != "passed"
    if outcome == "failed":
        assert receipt["outcome"] == "failed"
    if fault == "boot-id":
        assert receipt["boot_id"] is None


def test_a_slow_paint_is_retried_and_the_first_failure_is_kept(tmp_path, monkeypatch):
    about = row(run(tmp_path, monkeypatch, "slow"), "about")
    assert about["outcome"] == "passed"
    assert about["attempts"] == 3
    assert about["first_failure"]
    assert about["artifact"]["file"] == "usb-6-visual-about-3.png"
    assert (tmp_path / "usb-6-visual-about-1.png").is_file()


def test_the_wait_for_paint_is_bounded(tmp_path, monkeypatch):
    mod = load()
    about = row(run(tmp_path, monkeypatch, "never-painted"), "about")
    assert 1 < about["attempts"] <= mod.PAINT_DEADLINE // mod.PAINT_POLL + 1


def test_only_the_chosen_cell_is_collected():
    mod = load()
    assert mod.wanted("yellowfin:gnome")
    assert not mod.wanted("yellowfin:kde")
    assert not mod.wanted("skipjack:gnome")


def test_a_broken_capture_is_recorded_and_never_raises(tmp_path, capsys):
    mod = load()
    note = mod.record("yellowfin:gnome", "usb", None, None, medium=tmp_path, booted=DIGEST,
                      baseline=DIGEST, evidence=tmp_path / "absent")
    assert note["outcome"] == "not-run"
    assert "::warning" in capsys.readouterr().out


@pytest.mark.parametrize("fault", [None, "uri"])
def test_an_unproven_surface_is_a_warning(monkeypatch, capsys, fault):
    mod = load()
    rows = [{"id": "about", "outcome": "blocked" if fault else "passed"}]
    monkeypatch.setattr(mod, "collect", lambda *_a, **_k: {"outcome": "not-run",
                                                           "assertions": rows})
    mod.record("yellowfin:gnome", "usb", None, None)
    assert ("::warning" in capsys.readouterr().out) is bool(fault)


def test_a_launch_without_an_answer_still_stops_settings(tmp_path, monkeypatch):
    calls = {}
    receipt = run(tmp_path, monkeypatch, "launch-timeout", calls)
    # The guest may have started the unit before SSH gave up.
    assert calls["stop"] == 1
    assert outcomes(receipt)["about"] == "blocked"
    assert outcomes(receipt)["cleanup"] == "passed"
