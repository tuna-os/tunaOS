"""Visual assertions on the installed desktop of the image-installer harness (#4103).

One cell, yellowfin:gnome amd64. The screen contract and the region checks are
those of scripts/install-checkpoints.py and tests/install-pipeline-screens.yaml.
The receipt is `passed` only when every assertion passed. It records no stage
verdict. For the greeter it restarts the installed system after the session
surfaces. The splash frames are taken during that restart, after the guest reset
and before any secret is typed. After the greeter frame it logs the test account
in at that greeter, and takes no frame between the password and the proven
session.
The medium is built in the same run, so its class is `modified-canary`.
"""

from __future__ import annotations

import argparse
import copy
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from guest_checks import AS_USER, E2E_USER
from qmp_client import QmpEvents

CELL = "yellowfin:gnome"
# Every assertion that a qualification run needs `passed`.
REQUIRED = ("wallpaper", "about", "cleanup", "image-binding", "greeter", "splash", "login")
REPO = Path(__file__).resolve().parents[2]
SPEC = REPO / "tests" / "install-pipeline-screens.yaml"
WALLPAPER_URI = "file:///usr/share/backgrounds/tunaos/tunaos-default.jpg"
UNIT = "tunaos-visual-about"
# Seconds to wait for one surface to paint, and between two captures of it.
PAINT_DEADLINE = 120
PAINT_POLL = 10
# Seconds to wait for the session after the password, and between two looks.
LOGIN_DEADLINE = 120
LOGIN_POLL = 5
# Every logind session with the properties that the login assertion reads.
SESSIONS = (
    "ids=$(loginctl list-sessions --no-legend) || exit 1; "
    "echo \"$ids\" | while read -r id _; do echo '--- session'; "
    'loginctl show-session "$id" -p Name -p Seat -p Class -p Type -p Active -p Desktop; done'
)
# Seconds to wait for the installed system to come back from the restart.
REBOOT_DEADLINE = 600
# Plymouth is up for seconds only: between two frames of a restarting guest, the
# wait for its reset, the time after it that frames are taken, and their number.
SPLASH_POLL = 0.5
RESET_WAIT = 180
SPLASH_WINDOW = 90
SPLASH_FRAMES = 200
# Characters of each unproven assertion's detail in the job-log warning. The
# About detail names two regions, and the OCR text of the first is long.
WARNING_DETAIL = 400
BOOT_ID = "cat /proc/sys/kernel/random/boot_id"
IN_SESSION = (
    f"{AS_USER}uid=$(id -u {E2E_USER}); "
    f'in_session() {{ as_user {E2E_USER} env XDG_RUNTIME_DIR=/run/user/$uid '
    'DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$uid/bus "$@"; }; '
)
_MODULE = []


def wanted(cell):
    return cell == CELL


class BootWatch:
    """What collect() sees of a restarting guest, from outside it.

    `grab(n)` saves the screen and returns its path. `typed()` returns a value
    that changes when the harness types a secret.
    """

    def __init__(self, events_sock, grab, typed):
        self.events_sock, self.grab, self.typed = events_sock, grab, typed
        self.events = None

    def arm(self):
        self.events = QmpEvents(self.events_sock)

    def reset_seen(self):
        return self.events.seen("RESET")

    def resets(self):
        return self.events.count("RESET")

    def close(self):
        if self.events is not None:
            self.events.close()


def graphical_session(listing):
    """The active graphical user session on seat0 in SESSIONS text, or None.

    A greeter has the class `greeter`, and the SSH login of the harness has no seat.
    """
    for block in listing.split("--- session")[1:]:
        props = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        if (props.get("Seat") == "seat0" and props.get("Class") == "user"
                and props.get("Type") in ("wayland", "x11") and props.get("Active") == "yes"):
            return props
    return None


def checkpoints():
    """scripts/install-checkpoints.py as a module (its name has a hyphen)."""
    if not _MODULE:
        spec = importlib.util.spec_from_file_location(
            "install_checkpoints", REPO / "scripts" / "install-checkpoints.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _MODULE.append(module)
    return _MODULE[0]


def _guest(root, command):
    rc, out = root(command)
    if rc != 0:
        raise RuntimeError(f"guest command failed ({rc}): {out.strip()[-200:]}")
    return out.strip()


def _deviation(ic, frame):
    """Grayscale deviation in [0,1]. Pillow measures it where ImageMagick cannot."""
    dev = ic.stddev(str(frame))
    if dev != -1:
        return dev
    image_mod = ic._pil_image()
    if image_mod is None:
        return None
    from PIL import ImageStat

    with image_mod.open(frame) as image:
        return ImageStat.Stat(image.convert("L")).stddev[0] / 255


def _judge(ic, checkpoint, frame, asset, words):
    """(outcome, detail, final) of one frame against its checkpoint of the contract.

    A frame that is not final can still change: the surface may be painting.
    """
    checkpoint = copy.deepcopy(checkpoint)  # the geometry and words are per frame
    if not ic.HAVE_OCR:
        return "blocked", "tesseract unavailable", True
    dev = _deviation(ic, frame)
    text = ic.normalize(ic.ocr(str(frame)))

    def says(word):
        return word.lower() in text or ic.despace(word.lower()) in ic.despace(text)

    keywords, forbid = checkpoint.get("keywords", []), checkpoint.get("forbid", [])
    forbidden = sorted(word for word in forbid if says(word))
    need = all if checkpoint.get("match") == "all" else any
    says_ok = need(says(word) for word in keywords) if keywords else None
    verdict = ic.classify(dev, False, {str(frame): text},
                          keywords, forbid, says_ok, forbidden)
    if forbidden:
        return "failed", verdict[2], True
    # Not painted is no proof of a wrong screen.
    if verdict[1] == "frame-blank" or says_ok is False:
        return "blocked", f"the surface never painted: {verdict[2]}", False
    role = checkpoint["id"].removeprefix("visual-")
    ic.journey_geometry(checkpoint, {"mark" if role == "greeter" else role: asset}, [str(frame)])
    results = []
    for region in checkpoint["regions"]:
        if "artwork" in region:
            region["artwork"]["asset"] = asset
        if region["id"] in words:
            region["keywords"] = [words[region["id"]]]
        results.append(ic.judge_region(checkpoint["id"], region, [str(frame)], "yellowfin", False))
    outcome, _, detail = ic.with_regions(verdict, results, False)
    if outcome == "passed":
        return "passed", "", True
    return outcome, detail, False


def collect(cell, boot, root, shot, *, medium, booted, baseline, evidence,
            unlock=None, greeter_wait=None, login=None, watch=None,
            sleep=time.sleep, clock=time.monotonic):
    """Capture wallpaper, About and greeter, log in, write <boot>-visual-receipt.json.

    The greeter needs `unlock` (answer a disk prompt; true when a TPM lane
    asked) and `greeter_wait` (the answer of wait_for_greeter). Without both it
    is not-run. The splash also needs `watch` (a BootWatch).

    `login(shot)` types the test account's password at the greeter, and may
    return a callable to run once the session is proven. It takes no frame after
    the first credential key.
    """
    ic = checkpoints()
    assets = ic.journey_assets(cell.split(":")[0])
    contract = {c["id"]: c for c in ic.load_spec(str(SPEC))["checkpoints"]}
    frames, tries, seen = {}, {}, {}
    cleanup = ["not-run", "Settings was not started"]
    rows = []
    # The frames of the restart, and why there are none.
    boot_frames = []
    splash_state = {"restarted": False, "boot_id": None, "reset": False, "error": ""}

    def assertion(name, operation):
        row = {"id": name, "outcome": "blocked", "detail": ""}
        try:
            row["outcome"], row["detail"] = operation()
        except Exception as exc:  # noqa: BLE001 - unlock() raises the driver's own errors
            row["detail"] = f"{type(exc).__name__}: {exc}"[:300]
        row.update(tries.get(name, {}))
        if name in frames:
            row["artifact"] = {"file": frames[name].name, "sha256": ic.file_digest(str(frames[name]))}
        rows.append(row)

    def surface(name, words, alive=lambda: None, stale=()):
        """(outcome, detail): capture until the frame passes, shows failure text or time runs out."""
        deadline = clock() + PAINT_DEADLINE
        record = tries.setdefault(name, {})
        record["attempts"] = 0
        while True:
            record["attempts"] += 1
            alive()
            png = shot(f"6-visual-{name}-{record['attempts']}")
            if png is None:
                frames.pop(name, None)
                outcome, detail, final = "not-run", "no frame", False
            else:
                frames[name] = Path(png)
                digest = ic.frame_digest(str(png))
                seen.setdefault(name, set()).add(digest)
                if digest in stale:
                    outcome, detail, final = "blocked", "stale frame: identical to an earlier surface", False
                else:
                    outcome, detail, final = _judge(
                        ic, contract[f"visual-{name}"], frames[name],
                        assets["mark" if name == "greeter" else name], words)
            if outcome != "failed" or not final:
                alive()
            if outcome != "passed":
                record.setdefault("first_failure", f"{outcome}: {detail}"[:300])
            if final or clock() >= deadline:
                return outcome, detail
            sleep(PAINT_POLL)

    def wallpaper():
        out = _guest(root, IN_SESSION + "".join(
            f"in_session gsettings get org.gnome.desktop.background {key} && "
            for key in ("picture-uri", "picture-uri-dark"))
            + f"sha256sum {WALLPAPER_URI.removeprefix('file://')}").split()
        if [v.strip("'") for v in out[:2]] != [WALLPAPER_URI] * 2:
            return "failed", f"the session uses another wallpaper: {out[:2]}"
        if out[2] != ic.InstalledJourney.digest(REPO / assets["wallpaper"]):
            return "failed", "the wallpaper bytes differ from the canonical file"
        return surface("wallpaper", {})

    def about():
        release = dict(re.findall(r'^([A-Z_]+)="?([^"\n]*)"?$', _guest(root, "cat /etc/os-release"),
                                  re.MULTILINE))
        problem, words, version = ic.about_contract(release, assets["display_name"])
        if problem:
            return problem
        tries.setdefault("about", {})["os_version"] = version
        # A launch without an answer may still have started the unit: always stop it.
        try:
            _guest(root, IN_SESSION + f"in_session systemd-run --user --unit={UNIT} --collect "
                                      "gnome-control-center system about")
            return surface(
                "about", words, stale=seen.get("wallpaper", ()),
                alive=lambda: _guest(root, IN_SESSION + f"in_session systemctl --user is-active {UNIT}.service"))
        finally:
            stop()

    def stop():
        try:
            rc, out = root(IN_SESSION + f"in_session systemctl --user stop {UNIT}.service")
        except (OSError, subprocess.SubprocessError) as exc:
            rc, out = 1, str(exc)
        cleanup[:] = ["passed", ""] if rc == 0 else ["blocked", f"the stop of Settings failed: {out.strip()[-200:]}"]

    def booted_now():
        status = json.loads(_guest(root, "bootc status --format=json"))
        return status["status"]["booted"]["image"]["imageDigest"]

    def restart():
        """Restart the guest and return the boot_id of the new boot.

        While the splash can show, only frames and the disk prompt are handled:
        an SSH call to a booting guest blocks for longer than Plymouth is up.
        """
        watching, typed, reset_at, last = False, None, None, None
        splash_state["restarted"] = True
        if watch is not None:
            try:
                watch.arm()
                typed, watching = watch.typed(), True
            except Exception as exc:  # noqa: BLE001 - the splash never stops the greeter
                splash_state["error"] = f"no boot watch: {exc}"[:200]
        root("systemctl reboot", timeout=30)
        start = clock()
        deadline = start + REBOOT_DEADLINE
        next_poll = start + PAINT_POLL
        grabs = 0
        while clock() < deadline:
            sleep(SPLASH_POLL if watching else PAINT_POLL)
            if watching and reset_at is None:
                try:
                    if watch.reset_seen():
                        reset_at, splash_state["reset"] = clock(), True
                except Exception as exc:  # noqa: BLE001 - the splash never stops the greeter
                    # A lost monitor stays lost: go on to ask for the new boot.
                    watching = False
                    splash_state["error"] = f"event monitor: {type(exc).__name__}: {exc}"[:200]
            if watching:
                try:
                    if reset_at is None:
                        watching = clock() - start < RESET_WAIT
                    elif clock() - reset_at < SPLASH_WINDOW and grabs < SPLASH_FRAMES:
                        grabs += 1
                        last = keep_frame(watch.grab(grabs), last)
                    else:
                        watching = False
                except Exception as exc:  # noqa: BLE001 - one lost frame is no verdict
                    splash_state["error"] = f"capture: {type(exc).__name__}: {exc}"[:200]
                if watching and clock() < next_poll:
                    continue
            next_poll = clock() + PAINT_POLL
            if unlock():
                tries.setdefault("greeter", {})["disk-passphrase-asked"] = True
            if watching:
                # No frame after a secret: the field may still show it.
                watching = watch.typed() == typed
                if watching:
                    continue
            rc, out = root(BOOT_ID, timeout=30)
            if rc == 0 and out.strip() not in ("", before):
                splash_state["boot_id"] = out.strip()
                return out.strip()
        raise RuntimeError("the guest did not restart")

    def keep_frame(png, last):
        """Keep a frame that differs from the one before it; returns its digest."""
        if png is None:
            return last
        digest = ic.frame_digest(str(png))
        if digest == last:
            Path(png).unlink()
        else:
            boot_frames.append(Path(png))
        return digest

    def shows(frame, asset):
        """True when the centre of `frame` is `asset`, by the splash region of the contract."""
        cp = copy.deepcopy(contract["visual-splash"])
        try:
            ic.journey_geometry(cp, {**assets, "splash": asset}, [str(frame)])
        except ValueError:  # a firmware mode smaller than the artwork
            return False
        region = cp["regions"][0]
        region["artwork"]["asset"] = asset
        result = ic.judge_region(cp["id"], region, [str(frame)], "yellowfin", False)
        if result["outcome"] == "blocked":
            raise RuntimeError(result["detail"])
        return result["outcome"] == "passed"

    def splash():
        if watch is None:
            return "not-run", "this run cannot watch the restart"
        if not splash_state["restarted"]:
            return "not-run", "the installed system was not restarted"
        record = tries.setdefault("splash", {})
        record["frames_kept"] = len(boot_frames)
        fresh = splash_state["boot_id"]
        if fresh is None:
            return "blocked", "no new boot was identified: the frames bind to no boot"
        record["boot_id"] = fresh
        try:
            record["consumer"] = ic.splash_consumer(lambda command: _guest(root, command), assets)
        except ValueError as exc:
            return "failed", str(exc)
        now = booted_now()
        if now != booted:
            return "failed", f"digest mismatch: stage 6 saw {booted}, the splash boot is {now}"
        if boot_id() != fresh:
            return "failed", "the guest restarted after the splash frames"
        wanted_art = [assets["splash"]]
        if assets["splash_frame_count"] > 1:
            wanted_art.append(assets["splash_motion"])
        matched = []
        for asset in wanted_art:
            match = next((f for f in boot_frames if f not in matched and shows(f, asset)), None)
            if match is None:
                why = splash_state["error"] or ("" if splash_state["reset"] else "no guest reset was seen")
                return "blocked", (f"no frame of the restart shows {asset} "
                                   f"({len(boot_frames)} frames){'; ' + why if why else ''}")
            matched.append(match)
        # The boot_id names the last boot; an earlier one may have painted the frames.
        if watch.resets() != 1:
            return "blocked", "the guest reset more than once: the frames bind to no boot"
        frames["splash"] = matched[0]
        if not ic.HAVE_OCR:
            return "blocked", "tesseract unavailable"
        text = ic.normalize(ic.ocr(str(matched[0])))
        forbidden = [w for w in contract["visual-splash"].get("forbid", [])
                     if ic.despace(w.lower()) in ic.despace(text)]
        if forbidden:
            return "failed", f"the splash frame shows failure text: {forbidden}"
        return "passed", ""

    def greeter():
        """The login screen of a new boot of the same image, before any login."""
        if unlock is None or greeter_wait is None:
            return "not-run", "this run cannot restart the installed system"
        if before is None:
            return "blocked", "boot_id unread before the restart"
        user = _guest(root, f"getent passwd {E2E_USER} | cut -d: -f5 | cut -d, -f1")
        if not user:
            return "blocked", f"the account {E2E_USER} has no display name"
        fresh = restart()
        tries.setdefault("greeter", {})["boot_id"] = fresh
        wait = greeter_wait()
        if not wait["ready"]:
            why = "a first-boot wizard holds seat0" if wait["wizard"] else "no greeter appeared"
            return "blocked", f"{why} after {wait['seconds']} s; seat0 user: {wait['seat0-user'] or 'nobody'}"
        if not wait["greeter"]:
            return "not-run", "seat0 has a session and no greeter: there is no pre-auth screen"
        outcome, detail = surface("greeter", {"displayed-user": user},
                                  stale=seen.get("wallpaper", set()) | seen.get("about", set()))
        digest = booted_now()
        tries["greeter"]["booted_digest"] = digest
        if boot_id() != fresh:
            return "failed", "the guest restarted during the greeter capture"
        if digest != booted:
            return "failed", f"digest mismatch: stage 6 saw {booted}, the greeter ran on {digest}"
        return outcome, detail

    def session_login():
        """Log in at the greeter that just passed, on the same boot."""
        greeted = next(row for row in rows if row["id"] == "greeter")
        if greeted["outcome"] != "passed":
            return "not-run", "the greeter did not pass: no secret was typed"
        if login is None:
            return "not-run", "this run cannot type a login"
        fresh = greeted["boot_id"]
        record = tries.setdefault("login", {})
        record["boot_id"] = fresh
        try:
            proven = login(shot)
        except Exception as exc:  # noqa: BLE001 - the text of an error may name a typed key
            return "blocked", f"the login was not typed in full: {type(exc).__name__}"
        deadline = clock() + LOGIN_DEADLINE
        record["attempts"] = 0
        session, why = None, "no active graphical session on seat0"
        while True:
            record["attempts"] += 1
            try:
                if boot_id() != fresh:
                    return "failed", "the guest restarted after the password was typed"
                session = graphical_session(_guest(root, SESSIONS))
                why = "no active graphical session on seat0"
            except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
                session, why = None, f"the session probe is unavailable: {type(exc).__name__}"
            if session is not None:
                if session.get("Name") != E2E_USER:
                    return "failed", "the session on seat0 belongs to another account"
                desktop = session.get("Desktop", "")
                if "gnome" in desktop.lower():
                    break
                if desktop:
                    return "failed", f"the session is another desktop: {desktop}"
                why = "logind names no desktop for the session"
            if clock() >= deadline:
                return "blocked", f"{why} after {LOGIN_DEADLINE} s"
            sleep(LOGIN_POLL)
        record["session"] = {"account": session["Name"], "desktop": session["Desktop"],
                             "type": session["Type"]}
        digest = booted_now()
        record["booted_digest"] = digest
        if digest != booted:
            return "failed", f"digest mismatch: stage 6 saw {booted}, the login ran on {digest}"
        if boot_id() != fresh:
            return "failed", "the guest restarted after the password was typed"
        if proven is not None:
            proven()
        # Evidence for a person; no check judges this frame.
        sleep(PAINT_POLL)
        png = shot("6-visual-login-session")
        if png is not None:
            frames["login"] = Path(png)
        return "passed", ""

    def boot_id():
        value = _guest(root, BOOT_ID)
        if not value:
            raise RuntimeError("empty boot_id")
        return value

    def binding():
        if before is None:
            return "blocked", "boot_id unread before the captures"
        after = boot_id()
        if after != before:
            return "failed", "the guest restarted during the captures"
        now = booted_now()
        if now != booted:
            return "failed", f"digest mismatch: stage 6 saw {booted}, the capture ran on {now}"
        unbound = [name for name, ok in (
            ("booted digest", ic.IMAGE_DIGEST.fullmatch(booted or "")),
            ("baseline digest", ic.IMAGE_DIGEST.fullmatch(baseline or "")),
            ("medium hash", ic.file_digest(str(medium)))) if not ok]
        if unbound:
            return "blocked", f"the receipt cannot bind: {', '.join(unbound)}"
        confirmed.append(after)
        return "passed", ""

    confirmed = []
    try:
        before = boot_id()
    except (OSError, RuntimeError, subprocess.SubprocessError):
        before = None
    assertion("wallpaper", wallpaper)
    assertion("about", about)
    rows.append({"id": "cleanup", "outcome": cleanup[0], "detail": cleanup[1]})
    assertion("image-binding", binding)
    # Last: it ends the session that the other surfaces need.
    assertion("greeter", greeter)
    # Judged after the greeter, so a slow or broken check cannot cost that frame.
    assertion("splash", splash)
    if watch is not None:
        watch.close()
    # After the splash, so that no login fault can reach its verdict.
    assertion("login", session_login)
    outcomes = {row["outcome"] for row in rows}
    receipt = {
        "schema_version": 1,
        "cell": cell,
        "boot": boot,
        "proof_class": "modified-canary",
        "booted_digest": booted,
        "baseline_digest": baseline,
        "medium_sha256": ic.file_digest(str(medium)),
        # Set only when the medium was built from a pinned source (visual_qualify).
        "source_ref": os.environ.get("VISUAL_SOURCE_REF") or None,
        "source_image": os.environ.get("MEDIUM_SOURCE_IMAGE") or None,
        "boot_id": confirmed[0] if confirmed else None,
        "run_id": os.environ.get("GITHUB_RUN_ID"),
        "attempt": os.environ.get("GITHUB_RUN_ATTEMPT"),
        "harness_sha256": ic.file_digest(__file__),
        "checkpoints_sha256": ic.file_digest(ic.__file__),
        "contract_sha256": ic.file_digest(str(SPEC)),
        "config_sha256": ic.file_digest(str(REPO / "tunaos.toml")),
        "assets_sha256": {k: ic.file_digest(str(REPO / assets[k])) for k in ("about", "wallpaper", "mark", "splash")},
        "assertions": rows,
        "outcome": "failed" if "failed" in outcomes else
                   "passed" if outcomes == {"passed"} else "not-run",
    }
    Path(evidence, f"{boot}-visual-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    return receipt


def record(cell, boot, root, shot, **kwargs):
    """The stage record's note of collect(); never raises, changes no verdict."""
    try:
        receipt = collect(cell, boot, root, shot, **kwargs)
    except Exception as exc:  # noqa: BLE001 - nothing here may touch the verdict
        note = {"outcome": "not-run", "note": f"{type(exc).__name__}: {exc}"[:300]}
        print(f"::warning title={cell} {boot}::no visual receipt: {note['note']}")
        return note
    note = {"outcome": receipt["outcome"],
            "assertions": {r["id"]: r["outcome"] for r in receipt["assertions"]}}
    if {"failed", "blocked"} & set(note["assertions"].values()):
        # The log alone must say why. One line, each detail bounded.
        why = "; ".join(f"{r['id']}: {' '.join(r.get('detail', '').split())[:WARNING_DETAIL]}"
                        for r in receipt["assertions"] if r["outcome"] in ("failed", "blocked"))
        why = why.replace("%", "%25")
        print(f"::warning title={cell} {boot}::visual receipt not proven: {note['assertions']} -- {why}")
    return note


def qualification_problems(evidence, boot, source_ref, source_image):
    """Why the receipts of the booted lanes do not qualify the source; [] when they do."""
    problems = []
    if not source_ref or not source_image:
        problems.append("the run names no source ref and digest")
    for lane in ("cdrom", "usb") if boot == "both" else (boot,):
        try:
            receipt = json.loads(Path(evidence, f"{lane}-visual-receipt.json").read_text())
            rows = {r["id"]: r["outcome"] for r in receipt["assertions"]}
        except (OSError, ValueError, KeyError, TypeError) as exc:
            problems.append(f"{lane}: no readable visual receipt ({type(exc).__name__})")
            continue
        for key, want in (("cell", CELL), ("boot", lane), ("source_ref", source_ref),
                          ("source_image", source_image), ("outcome", "passed")):
            if receipt.get(key) != want:
                problems.append(f"{lane}: {key} is {receipt.get(key)!r}, not {want!r}")
        for name in (*REQUIRED, *(set(rows) - set(REQUIRED))):
            if rows.get(name) != "passed":
                problems.append(f"{lane}: {name}: {rows.get(name, 'missing')}")
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description="Fail unless every booted lane qualified (#4103).")
    parser.add_argument("evidence")
    parser.add_argument("--boot", required=True, choices=("both", "cdrom", "usb"))
    parser.add_argument("--source-ref", required=True)
    parser.add_argument("--source-image", required=True)
    args = parser.parse_args(argv)
    problems = qualification_problems(args.evidence, args.boot, args.source_ref, args.source_image)
    for problem in problems:
        print(f"::error title={CELL} visual qualification::{problem}")
    if not problems:
        print(f"{CELL}: every visual receipt passed for {args.source_image}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
