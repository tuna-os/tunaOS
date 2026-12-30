"""The image-installer visual receipt fails closed (#4103).

Fixture frames only: never runtime evidence for any image.
"""

import copy
import hashlib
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


def run(tmp_path, monkeypatch, fault=None, calls=None, greeter=True, without=None):
    mod = load()
    ic = mod.checkpoints()
    # The verdicts must not depend on ImageMagick: the CI test job has none.
    monkeypatch.setattr(ic, "IM", None)
    assets = {**ic.journey_assets("yellowfin"),
              "about": f"{CORPUS}/logo-marlin.png",
              "wallpaper": f"{CORPUS}/wallpaper-marlin.png",
              "mark": f"{CORPUS}/logo-marlin.png"}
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
        if "greeter" in name:
            calls["greeter-ocr"] = True
            return "not listed?" if fault == "other-user" else "Test User\nnot listed?"
        if fault == "crash-about" and "about" in name:
            return "Kernel panic"
        return "about yellowfin 10"

    monkeypatch.setattr(ic, "ocr", ocr)
    wallpaper_sha = ic.InstalledJourney.digest(ROOT / assets["wallpaper"])
    calls = {} if calls is None else calls
    calls.update({"is-active": 0, "boot_id": 0, "stop": 0, "reboot": 0, "unlock": 0})

    def root(command, timeout=120):
        if "os-release" in command:
            name = "" if fault == "empty-name" else "Yellowfin"
            return 0, f'NAME="{name}"\nVERSION_ID="10"'
        if "boot_id" in command:
            calls["boot_id"] += 1
            if fault == "boot-id":
                return 1, "no answer"
            if calls["reboot"] and fault != "no-reboot":
                calls["boot_id_after"] = calls.get("boot_id_after", 0) + 1
                # A guest that is going down or coming up: no answer, then an empty one.
                if fault == "slow-reboot" and calls["boot_id_after"] < 3:
                    return (1, "no answer") if calls["boot_id_after"] == 1 else (0, "")
                if fault == "greeter-rebooted" and calls.get("greeter-ocr"):
                    return 0, "boot-newer"
                return 0, "boot-new"
            return 0, f"boot-{calls['boot_id'] if fault == 'rebooted' else 1}"
        if command == "systemctl reboot":
            calls["reboot"] += 1
            return 1, "connection closed"
        if "getent passwd" in command:
            return 0, "" if fault == "empty-user" else "Test User"
        if "bootc status" in command:
            wrong = fault == "digest" or fault == "greeter-digest" and calls["reboot"]
            booted = "sha256:" + ("b" if wrong else "a") * 64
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
        if fault == "greeter-missing" and "greeter" in name:
            return None
        if "greeter" in name and fault == "greeter-stale-about":
            return tmp_path / "usb-6-visual-about-1.png"
        if "greeter" in name and fault != "greeter-stale":
            frame = Image.new("RGB", SIZE, (34, 34, 38))
            logo = "logo-bonito.png" if fault == "greeter-mark" else "logo-marlin.png"
            with Image.open(ROOT / CORPUS / logo) as mark:
                # GDM: native size (64x64), centred, 44 px above the bottom.
                frame.paste(mark.convert("RGB"), (608, 692))
            # The user list: a real greeter is not a blank surface.
            frame.paste((220, 220, 220), (466, 308, 814, 388))
            path = tmp_path / f"usb-{name}.png"
            frame.save(path)
            return path
        if fault == "missing" and "about" in name:
            return None
        with Image.open(ROOT / assets["wallpaper"]) as source:
            frame = ImageOps.fit(source.convert("RGB"), SIZE)
        if fault == "wallpaper-frame":
            frame = ImageOps.invert(frame)
        if fault == "blank":
            frame = Image.new("RGB", SIZE, (0, 0, 0))
        elif "about" in name and fault != "stale":
            frame = Image.new("RGB", SIZE, (250, 250, 251))
            logo = "logo-bonito.png" if fault == "mark" else "logo-marlin.png"
            with Image.open(ROOT / CORPUS / logo) as mark:
                # The region box of the mark in the screen contract.
                frame.paste(mark.convert("RGB").resize((128, 128)), (698, 166))
        path = tmp_path / f"usb-{name}.png"
        frame.save(path)
        return path

    medium = tmp_path / "medium.iso"
    if fault != "no-medium":
        medium.write_bytes(b"medium")
    now = [0.0]

    def sleep(seconds):
        now[0] += seconds

    def unlock():
        calls["unlock"] += 1
        return fault == "greeter-prompt"

    def greeter_wait():
        ready = fault not in ("greeter-not-ready", "greeter-wizard")
        return {"ready": ready, "greeter": ready and fault != "autologin",
                "wizard": fault == "greeter-wizard", "seconds": 5,
                "seat0-user": "gnome-initial-setup" if fault == "greeter-wizard" else ""}

    hooks = {"unlock": unlock, "greeter_wait": greeter_wait} if greeter else {}
    hooks.pop(without, None)
    return mod.collect("yellowfin:gnome", "usb", root, shot, medium=medium, booted=DIGEST,
                       baseline="" if fault == "no-baseline" else DIGEST, evidence=tmp_path,
                       sleep=sleep, clock=lambda: now[0], **hooks)


def outcomes(receipt):
    return {row["id"]: row["outcome"] for row in receipt["assertions"]}


def row(receipt, name):
    return next(r for r in receipt["assertions"] if r["id"] == name)


def test_uncaptured_assertions_keep_the_receipt_from_passing(tmp_path, monkeypatch):
    receipt = run(tmp_path, monkeypatch)
    assert outcomes(receipt) == {"splash": "not-run", "greeter": "passed",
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
    ("greeter-missing", "greeter", "not-run"),
    ("greeter-mark", "greeter", "failed"),
    ("greeter-stale", "greeter", "blocked"),
    ("greeter-digest", "greeter", "failed"),
    ("other-user", "greeter", "failed"),
    ("no-reboot", "greeter", "blocked"),
    ("autologin", "greeter", "not-run"),
    ("greeter-not-ready", "greeter", "blocked"),
    ("greeter-wizard", "greeter", "blocked"),
    ("greeter-rebooted", "greeter", "failed"),
    ("greeter-stale-about", "greeter", "blocked"),
    ("empty-user", "greeter", "blocked"),
    ("boot-id", "greeter", "blocked"),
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


def test_the_greeter_is_bound_to_its_own_boot_and_digest(tmp_path, monkeypatch):
    calls = {}
    receipt = run(tmp_path, monkeypatch, calls=calls)
    greeter = row(receipt, "greeter")
    assert calls["reboot"] == 1 and calls["unlock"] >= 1
    assert greeter["boot_id"] == "boot-new"
    assert greeter["booted_digest"] == DIGEST
    # The receipt binds the asset behind the greeter verdict.
    mark = ROOT / CORPUS / "logo-marlin.png"
    assert receipt["assets_sha256"]["mark"] == hashlib.sha256(mark.read_bytes()).hexdigest()
    assert "disk-passphrase-asked" not in greeter
    assert greeter["artifact"]["file"] == "usb-6-visual-greeter-1.png"
    # The session surfaces stay bound to the boot before the restart.
    assert receipt["boot_id"] == "boot-1"
    assert outcomes(receipt)["image-binding"] == "passed"


@pytest.mark.parametrize("hooks", [{"greeter": False}, {"without": "unlock"},
                                   {"without": "greeter_wait"}])
def test_without_a_restart_hook_the_greeter_is_not_run(tmp_path, monkeypatch, hooks):
    calls = {}
    greeter = row(run(tmp_path, monkeypatch, calls=calls, **hooks), "greeter")
    assert greeter["outcome"] == "not-run"
    assert calls["reboot"] == 0


@pytest.mark.parametrize("fault, words", [
    ("greeter-not-ready", "no greeter appeared after 5 s; seat0 user: nobody"),
    ("greeter-wizard", "a first-boot wizard holds seat0 after 5 s; seat0 user: gnome-initial-setup"),
    ("greeter-stale-about", "stale frame"),
])
def test_a_blocked_greeter_says_why(tmp_path, monkeypatch, fault, words):
    greeter = row(run(tmp_path, monkeypatch, fault), "greeter")
    assert words in greeter["detail"]
    assert greeter["boot_id"] == "boot-new"


def test_an_unread_boot_id_stops_the_greeter_before_the_restart(tmp_path, monkeypatch):
    calls = {}
    run(tmp_path, monkeypatch, "boot-id", calls)
    assert calls["reboot"] == 0


def test_an_unfinished_restart_is_not_the_new_boot(tmp_path, monkeypatch):
    greeter = row(run(tmp_path, monkeypatch, "slow-reboot"), "greeter")
    assert greeter["outcome"] == "passed"
    assert greeter["boot_id"] == "boot-new"


def test_a_disk_prompt_on_the_greeter_restart_is_on_the_greeter_row(tmp_path, monkeypatch):
    assert row(run(tmp_path, monkeypatch, "greeter-prompt"), "greeter")["disk-passphrase-asked"] is True


def test_the_warning_names_each_unproven_detail_within_a_bound(monkeypatch, capsys):
    mod = load()
    rows = [{"id": "about", "outcome": "failed", "detail": "region os-version\n100% wrong " + "x" * 900},
            {"id": "greeter", "outcome": "blocked", "detail": "no greeter appeared"},
            {"id": "wallpaper", "outcome": "passed", "detail": ""},
            {"id": "splash", "outcome": "not-run", "detail": "no capture"}]
    monkeypatch.setattr(mod, "collect", lambda *_a, **_k: {"outcome": "failed", "assertions": rows})
    note = mod.record("yellowfin:gnome", "usb", None, None)
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 1 and lines[0].startswith("::warning")
    assert "about: region os-version 100%25 wrong" in lines[0]
    assert "greeter: no greeter appeared" in lines[0]
    assert "no capture" not in lines[0]
    assert len(lines[0]) < 800
    assert note == {"outcome": "failed", "assertions": {r["id"]: r["outcome"] for r in rows}}


def judged(tmp_path, checkpoint, variant, shown, at, background):
    """The artwork region of `checkpoint` on a frame that shows `shown`'s mark."""
    ic = load().checkpoints()
    assets = ic.journey_assets(variant)
    role = "mark" if checkpoint == "visual-greeter" else "about"
    mark, verdict = ic.render_asset(str(ROOT / ic.journey_assets(shown)[role]), background)
    assert verdict is None, verdict
    size = (128, 128) if role == "about" else (558, 122)
    frame = Image.new("RGB", SIZE, background)
    frame.paste(mark.resize(size), at)
    frame.save(tmp_path / "frame.png")
    contract = {c["id"]: c for c in ic.load_spec(str(load().SPEC))["checkpoints"]}
    cp = copy.deepcopy(contract[checkpoint])
    ic.journey_geometry(cp, assets, [str(tmp_path / "frame.png")])
    region = next(r for r in cp["regions"] if "artwork" in r)
    region["artwork"]["asset"] = assets[role]
    return ic.judge_region(checkpoint, region, [str(tmp_path / "frame.png")], variant, False)


# Positions measured on the 1280x800 frames of run 52655278304.
@pytest.mark.parametrize("checkpoint, at, background", [
    ("visual-greeter", (361, 634), "#222226"),
    ("visual-about", (698, 166), "#fafafb"),
])
@pytest.mark.parametrize("shown, outcome", [("yellowfin", "passed"), ("marlin", "failed")])
def test_the_canonical_mark_where_gnome_draws_it(tmp_path, checkpoint, at, background, shown, outcome):
    result = judged(tmp_path, checkpoint, "yellowfin", shown, at, background)
    assert result["outcome"] == outcome, result
