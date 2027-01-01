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


class FakeWatch:
    """Fixture boot watch: what the guest shows while it restarts."""

    def __init__(self, tmp_path, fault, calls, theme_frame, motion_frame):
        self.tmp_path, self.fault, self.calls = tmp_path, fault, calls
        self.theme_frame, self.motion_frame = theme_frame, motion_frame
        self.polls = 0

    def arm(self):
        self.calls["armed"] = True
        if self.fault == "watch-broken":
            raise OSError("no events socket")

    def resets(self):
        return 2 if self.fault == "reset-twice" else 1

    def reset_seen(self):
        self.polls += 1
        if self.fault == "monitor-lost":
            raise OSError("QMP connection closed")
        return self.fault != "no-reset" and self.polls > 2

    def typed(self):
        return self.calls["unlock"] if self.fault == "typed" else 0

    def grab(self, n):
        self.calls["grabs"] = n
        self.calls["grab-unlocks"] = self.calls["unlock"]
        frame = Image.new("RGB", SIZE, (0, 0, 0))
        source = self.theme_frame
        if self.fault == "wrong-splash":
            source = ROOT / CORPUS / "logo-bonito.png"
        elif self.motion_frame and n % 2 == 0:
            source = self.motion_frame
        # The first frames are the firmware's: not the splash.
        if self.fault != "no-splash-frame" and n > 2:
            with Image.open(source) as art:
                art = art.convert("RGBA")
                frame.paste(art, ((SIZE[0] - art.width) // 2, (SIZE[1] - art.height) // 2), art)
        path = self.tmp_path / f"usb-6-visual-splash-{n:03d}.png"
        frame.save(path)
        return path

    def close(self):
        self.calls["closed"] = True


def run(tmp_path, monkeypatch, fault=None, calls=None, greeter=True, without=None,
        watch=False, pretty="Yellowfin", screen="about yellowfin 10", frame_count=1,
        events=None):
    mod = load()
    ic = mod.checkpoints()
    # The verdicts must not depend on ImageMagick: the CI test job has none.
    monkeypatch.setattr(ic, "IM", None)
    assets = {**ic.journey_assets("yellowfin"),
              "about": f"{CORPUS}/logo-marlin.png",
              "wallpaper": f"{CORPUS}/wallpaper-marlin.png",
              "mark": f"{CORPUS}/logo-marlin.png"}
    assets["splash_frame_count"] = frame_count
    monkeypatch.setattr(ic, "journey_assets", lambda _: assets)
    monkeypatch.setattr(ic, "HAVE_OCR", True)
    theme = assets["theme"]
    plugin = "usr/lib64/plymouth/script.so"

    def consumer(command):
        if command == "plymouth-set-default-theme":
            return 0, "spinner" if fault == "wrong-theme" else theme
        if command == "uname -r":
            return 0, "6.12.0"
        if "lsinitrd -f" in command:
            if fault == "initramfs-unreadable":
                return 1, "cannot read"
            path = command.split("lsinitrd -f ")[1].split()[0]
            if path == plugin:
                return 0, "plugin-sha  -"
            sha = ic.InstalledJourney.digest(ROOT / "system_files" / path)
            return 0, ("0" * 64 if fault == "initramfs-mismatch" else sha) + "  -"
        if "lsinitrd" in command:
            return 0, f"-rwxr-xr-x 1 root root 1 Jan 1 1970 {plugin}"
        if command == f"sha256sum /{plugin}":
            return 0, "plugin-sha  /usr"
        if "sha256sum" in command and "initramfs" in command:
            return 0, "f" * 64 + "  img"
        return None

    def ocr(path):
        name = Path(path).name
        if fault == "empty-ocr":
            return "  \n"
        if "about" in name and (fault == "never-painted"
                                or fault == "slow" and name.split(".")[0][-1] in "12"):
            return "12:00"
        if fault == "crash-joined" and "wallpaper" in name:
            return "kernelpanic"
        if "splash" in name:
            return "kernel panic" if fault == "splash-panic" else ""
        if "greeter" in name:
            calls["greeter-ocr"] = True
            return "not listed?" if fault == "other-user" else "Test User\nnot listed?"
        if fault == "crash-about" and "about" in name:
            return "Kernel panic"
        return screen

    monkeypatch.setattr(ic, "ocr", ocr)
    wallpaper_sha = ic.InstalledJourney.digest(ROOT / assets["wallpaper"])
    calls = {} if calls is None else calls
    calls.update({"is-active": 0, "boot_id": 0, "stop": 0, "reboot": 0, "unlock": 0})

    events = [] if events is None else events

    def root(command, timeout=120):
        if "show-session" in command:
            return sessions()
        answer = consumer(command)
        if answer:
            return answer
        if "os-release" in command:
            name = "" if fault == "empty-name" else "Yellowfin"
            version = "" if fault == "empty-version" else "10"
            return 0, f'NAME="{name}"\nPRETTY_NAME="{pretty}"\nVERSION_ID="{version}"'
        if "boot_id" in command:
            calls["boot_id"] += 1
            if fault == "boot-id":
                return 1, "no answer"
            if calls.get("typed") and fault == "login-reboot":
                return 0, "boot-after-login"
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
            wrong = (fault == "digest" or fault == "greeter-digest" and calls["reboot"]
                     or fault == "login-digest" and calls.get("typed"))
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

    def sessions():
        def session(name, desktop="gnome", cls="user", kind="wayland", seat="seat0", active="yes"):
            return (f"--- session\nName={name}\nSeat={seat}\nClass={cls}\nType={kind}\n"
                    f"Active={active}\nDesktop={desktop}\n")

        if fault == "login-probe":
            return 1, "no answer"
        greeter = session("gdm", "", "greeter")
        if not calls.get("typed") or fault == "login-timeout":
            # The SSH login of the harness and a greeter are no desktop session.
            return 0, greeter + session("tester", "", kind="tty", seat="")
        if fault == "login-account":
            return 0, session("somebody")
        if fault == "login-desktop":
            return 0, session("tester", "plasma")
        if fault == "login-inactive":
            return 0, session("tester", active="no")
        return 0, session("tester")

    def login(take):
        events.append("login")
        take("6-visual-login-user")
        calls["typed"] = True
        events.append("typed")
        if fault == "login-error":
            raise ValueError("no QMP key for 'tunae2epassword25'")
        return lambda: events.append("released")

    def shot(name):
        events.append(name)
        if "login" in name:
            path = tmp_path / f"usb-{name}.png"
            Image.new("RGB", SIZE, (1, 2, 3)).save(path)
            return path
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

    hooks = {"unlock": unlock, "greeter_wait": greeter_wait, "login": login} if greeter else {}
    hooks.pop(without, None)
    if watch:
        # A second picture that the hash tells apart from the first.
        motion = None
        if frame_count > 1:
            motion = next(p for p in sorted(ROOT.glob("system_files/usr/share/plymouth/themes/*/*-0001.png"))
                          if p.parent.name != theme)
            assets["splash_motion"] = str(motion.relative_to(ROOT))
        hooks["watch"] = FakeWatch(tmp_path, fault, calls, ROOT / assets["splash"], motion)
    return mod.collect("yellowfin:gnome", "usb", root, shot, medium=medium, booted=DIGEST,
                       baseline="" if fault == "no-baseline" else DIGEST, evidence=tmp_path,
                       sleep=sleep, clock=lambda: now[0], **hooks)


def outcomes(receipt):
    return {row["id"]: row["outcome"] for row in receipt["assertions"]}


def row(receipt, name):
    return next(r for r in receipt["assertions"] if r["id"] == name)


def test_uncaptured_assertions_keep_the_receipt_from_passing(tmp_path, monkeypatch):
    receipt = run(tmp_path, monkeypatch)
    assert outcomes(receipt) == {"splash": "not-run", "greeter": "passed", "login": "passed",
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
    ("empty-version", "about", "blocked"),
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


def test_about_without_a_version_in_pretty_name_passes_and_claims_no_version(tmp_path, monkeypatch):
    about = row(run(tmp_path, monkeypatch, screen="about yellowfin"), "about")
    assert about["outcome"] == "passed", about
    assert about["os_version"]["version_id"] == "10"
    assert about["os_version"]["asserted_on_about"] is False


@pytest.mark.parametrize("pretty, screen, outcome", [
    ("Yellowfin", "about marlin 10", "failed"),
    # A wrong installed name cannot pass by matching itself.
    ("Marlin", "about marlin 10", "failed"),
    ("Yellowfin 10", "about yellowfin", "failed"),
    ("Yellowfin 10", "about yellowfin 10", "passed"),
])
def test_about_follows_the_installed_pretty_name(tmp_path, monkeypatch, pretty, screen, outcome):
    about = row(run(tmp_path, monkeypatch, pretty=pretty, screen=screen), "about")
    assert about["outcome"] == outcome, about


def test_the_splash_passes_on_a_frame_of_the_new_boot(tmp_path, monkeypatch):
    calls = {}
    receipt = run(tmp_path, monkeypatch, calls=calls, watch=True)
    splash = row(receipt, "splash")
    assert splash["outcome"] == "passed", splash
    assert receipt["outcome"] == "passed", outcomes(receipt)
    assert calls["armed"] and calls["closed"]
    assert splash["artifact"]["file"].startswith("usb-6-visual-splash-")
    assert splash["consumer"]["selected_theme"] == "tropical-fish"
    # Identical frames are kept once: the black one and the splash.
    assert len(list(tmp_path.glob("usb-6-visual-splash-???.png"))) == 2
    assert len(receipt["assets_sha256"]["splash"]) == 64


@pytest.mark.parametrize("fault, outcome", [
    ("no-splash-frame", "blocked"),
    ("wrong-splash", "blocked"),
    ("no-reset", "blocked"),
    ("watch-broken", "blocked"),
    ("initramfs-unreadable", "blocked"),
    ("wrong-theme", "failed"),
    ("initramfs-mismatch", "failed"),
    ("splash-panic", "failed"),
    ("reset-twice", "blocked"),
])
def test_a_splash_fault_is_not_a_pass_and_leaves_the_greeter(tmp_path, monkeypatch, fault, outcome):
    receipt = run(tmp_path, monkeypatch, fault, watch=True)
    assert row(receipt, "splash")["outcome"] == outcome, row(receipt, "splash")
    assert outcomes(receipt)["greeter"] == "passed"
    assert receipt["outcome"] != "passed"


@pytest.mark.parametrize("fault, greeter, splash", [
    ("no-reboot", "blocked", "blocked"),
    ("greeter-rebooted", "failed", "failed"),
])
def test_the_splash_is_bound_to_the_boot_of_its_frames(tmp_path, monkeypatch, fault, greeter, splash):
    receipt = run(tmp_path, monkeypatch, fault, watch=True)
    assert outcomes(receipt)["greeter"] == greeter
    assert row(receipt, "splash")["outcome"] == splash, row(receipt, "splash")


def test_the_splash_row_names_its_boot(tmp_path, monkeypatch):
    assert row(run(tmp_path, monkeypatch, watch=True), "splash")["boot_id"] == "boot-new"


def test_a_lost_event_monitor_leaves_the_greeter(tmp_path, monkeypatch):
    receipt = run(tmp_path, monkeypatch, "monitor-lost", watch=True)
    assert outcomes(receipt)["greeter"] == "passed", row(receipt, "greeter")
    splash = row(receipt, "splash")
    assert splash["outcome"] == "blocked"
    assert "event monitor" in splash["detail"]


def test_no_frame_is_taken_after_a_secret_was_typed(tmp_path, monkeypatch):
    calls = {}
    run(tmp_path, monkeypatch, "typed", calls, watch=True)
    # The fixture types at the first unlock(); every grab came before it.
    assert calls["grabs"] > 0 and calls["grab-unlocks"] == 0


@pytest.mark.parametrize("frame_count, outcome", [(1, "passed"), (2, "passed")])
def test_animation_is_required_only_when_declared(tmp_path, monkeypatch, frame_count, outcome):
    splash = row(run(tmp_path, monkeypatch, watch=True, frame_count=frame_count), "splash")
    assert splash["outcome"] == outcome, splash


def test_without_a_restart_the_splash_is_not_run(tmp_path, monkeypatch):
    assert row(run(tmp_path, monkeypatch, greeter=False, watch=True), "splash")["outcome"] == "not-run"


def test_qmp_events_sees_a_reset(tmp_path):
    import socket
    import threading

    sys.path.insert(0, str(ROOT / "scripts" / "installer-e2e"))

    path = tmp_path / "events.sock"
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(path))
    server.listen(1)
    send, sent, done = (threading.Event() for _ in range(3))

    def serve():
        conn, _ = server.accept()
        conn.sendall(b'{"QMP": {}}\n')
        conn.recv(4096)
        conn.sendall(b'{"return": {}}\n')
        send.wait(5)
        conn.sendall(b'{"event": "SHUTDOWN"}\n{"event": "RESET"}\n')
        sent.set()
        done.wait(5)
        conn.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    watch = load().BootWatch(path, None, None)
    watch.arm()
    events = watch.events
    assert not watch.reset_seen()
    assert watch.resets() == 0
    send.set()
    assert sent.wait(5)
    assert watch.reset_seen()
    assert watch.resets() == 1
    done.set()
    thread.join(5)
    watch.close()
    assert events.sock.fileno() == -1
    server.close()


def test_the_login_passes_on_the_greeter_boot_and_is_captured_only_after(tmp_path, monkeypatch):
    events = []
    receipt = run(tmp_path, monkeypatch, watch=True, events=events)
    login = row(receipt, "login")
    assert login["outcome"] == "passed", login
    assert receipt["outcome"] == "passed", outcomes(receipt)
    assert login["boot_id"] == row(receipt, "greeter")["boot_id"] == "boot-new"
    assert login["booted_digest"] == DIGEST
    assert login["artifact"]["file"] == "usb-6-visual-login-session.png"
    # The greeter frame, the account row, the password, then the session frame.
    assert events[events.index("login") - 1] == "6-visual-greeter-1"
    assert events[events.index("login"):] == [
        "login", "6-visual-login-user", "typed", "released", "6-visual-login-session"]


@pytest.mark.parametrize("fault, outcome", [
    ("login-timeout", "blocked"),
    ("login-probe", "blocked"),
    ("login-inactive", "blocked"),
    ("login-error", "blocked"),
    ("login-account", "failed"),
    ("login-desktop", "failed"),
    ("login-reboot", "failed"),
    ("login-digest", "failed"),
])
def test_an_unproven_login_takes_no_capture_and_keeps_the_splash(tmp_path, monkeypatch, fault, outcome):
    events = []
    receipt = run(tmp_path, monkeypatch, fault, watch=True, events=events)
    assert row(receipt, "login")["outcome"] == outcome, row(receipt, "login")
    assert receipt["outcome"] == ("failed" if outcome == "failed" else "not-run")
    assert outcomes(receipt)["splash"] == "passed"
    assert outcomes(receipt)["greeter"] == "passed"
    assert events[events.index("typed") + 1:] == []
    # The password is in no receipt, not even from the text of an exception.
    assert "tunae2e" not in (tmp_path / "usb-visual-receipt.json").read_text()


def test_the_wait_for_the_session_is_bounded(tmp_path, monkeypatch):
    mod = load()
    login = row(run(tmp_path, monkeypatch, "login-timeout"), "login")
    assert 1 < login["attempts"] <= mod.LOGIN_DEADLINE // mod.LOGIN_POLL + 1


@pytest.mark.parametrize("fault", ["greeter-mark", "greeter-missing", "autologin", "greeter-not-ready"])
def test_without_a_passed_greeter_no_secret_is_typed(tmp_path, monkeypatch, fault):
    events = []
    receipt = run(tmp_path, monkeypatch, fault, events=events)
    assert row(receipt, "login")["outcome"] == "not-run"
    assert "login" not in events


def test_qualification_needs_the_login_row(tmp_path, monkeypatch):
    mod = load()
    receipt = run(tmp_path, monkeypatch, watch=True)
    receipt.update(source_ref="ref", source_image="image")
    path = tmp_path / "usb-visual-receipt.json"
    path.write_text(json.dumps(receipt))
    assert mod.qualification_problems(tmp_path, "usb", "ref", "image") == []
    receipt["assertions"] = [r for r in receipt["assertions"] if r["id"] != "login"]
    path.write_text(json.dumps(receipt))
    assert mod.qualification_problems(tmp_path, "usb", "ref", "image") == ["usb: login: missing"]


@pytest.mark.parametrize("probe, typed", [("active\n", True), ("inactive\n", False), ("", False)])
def test_the_harness_login_types_only_at_gdm(monkeypatch, probe, typed):
    load()
    import run_e2e

    events = []

    class Keys:
        def send_keys(self, *keys):
            events.append("password" if "".join(keys).startswith(run_e2e.E2E_PASSWORD) else "keys")

    class Recorder:
        def hold(self, held):
            events.append(f"hold {held}")

    monkeypatch.setattr(run_e2e, "ssh_run", lambda *_a, **_k: (0, probe))
    monkeypatch.setattr(run_e2e.time, "sleep", lambda _: None)
    monkeypatch.setitem(run_e2e.RECORDERS, "usb", Recorder())
    args = type("A", (), {"ssh_port": 1, "ssh_key": "k"})()
    if not typed:
        with pytest.raises(run_e2e.DriverError):
            run_e2e.receipt_login_keys(args, "usb", events.append, Keys())
        assert events == []
        return
    release = run_e2e.receipt_login_keys(args, "usb", events.append, Keys())
    # Not the name of the stage 5 frame, which pick_gdm_user uses.
    assert events == ["keys", "6-visual-login-user", "hold True", "password"]
    release()
    assert events[-1] == "hold False"
