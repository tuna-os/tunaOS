"""Visual assertions on the installed desktop of the image-installer harness (#4103).

One cell, yellowfin:gnome amd64. The screen contract and the region checks are
those of scripts/install-checkpoints.py and tests/install-pipeline-screens.yaml.
The receipt is `passed` only when every assertion passed. Splash has no capture
here yet, so it cannot pass. It records no stage verdict. For the greeter it
restarts the installed system after the session surfaces, and types no login.
The medium is built in the same run, so its class is `modified-canary`.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import os
import re
import subprocess
import time
from pathlib import Path

from guest_checks import AS_USER, E2E_USER

CELL = "yellowfin:gnome"
REPO = Path(__file__).resolve().parents[2]
SPEC = REPO / "tests" / "install-pipeline-screens.yaml"
WALLPAPER_URI = "file:///usr/share/backgrounds/tunaos/tunaos-default.jpg"
UNIT = "tunaos-visual-about"
# Seconds to wait for one surface to paint, and between two captures of it.
PAINT_DEADLINE = 120
PAINT_POLL = 10
# Seconds to wait for the installed system to come back from the restart.
REBOOT_DEADLINE = 600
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
            unlock=None, greeter_wait=None, sleep=time.sleep, clock=time.monotonic):
    """Capture wallpaper, About and greeter, then write <boot>-visual-receipt.json.

    The greeter needs `unlock` (answer a disk prompt; true when a TPM lane
    asked) and `greeter_wait` (the answer of wait_for_greeter). Without both it
    is not-run.
    """
    ic = checkpoints()
    assets = ic.journey_assets(cell.split(":")[0])
    contract = {c["id"]: c for c in ic.load_spec(str(SPEC))["checkpoints"]}
    frames, tries, seen = {}, {}, {}
    cleanup = ["not-run", "Settings was not started"]
    rows = [{"id": "splash", "outcome": "not-run", "detail": "this harness has no capture for it yet"}]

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
        words = {"product-name": release["NAME"], "os-version": release["VERSION_ID"]}
        if not all(word.strip() for word in words.values()):
            return "blocked", "os-release has an empty NAME or VERSION_ID"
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
        """Restart the guest and return the boot_id of the new boot."""
        root("systemctl reboot", timeout=30)
        deadline = clock() + REBOOT_DEADLINE
        while clock() < deadline:
            sleep(PAINT_POLL)
            if unlock():
                tries.setdefault("greeter", {})["disk-passphrase-asked"] = True
            rc, out = root(BOOT_ID, timeout=30)
            if rc == 0 and out.strip() not in ("", before):
                return out.strip()
        raise RuntimeError("the guest did not restart")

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
    outcomes = {row["outcome"] for row in rows}
    receipt = {
        "schema_version": 1,
        "cell": cell,
        "boot": boot,
        "proof_class": "modified-canary",
        "booted_digest": booted,
        "baseline_digest": baseline,
        "medium_sha256": ic.file_digest(str(medium)),
        "boot_id": confirmed[0] if confirmed else None,
        "run_id": os.environ.get("GITHUB_RUN_ID"),
        "attempt": os.environ.get("GITHUB_RUN_ATTEMPT"),
        "harness_sha256": ic.file_digest(__file__),
        "checkpoints_sha256": ic.file_digest(ic.__file__),
        "contract_sha256": ic.file_digest(str(SPEC)),
        "config_sha256": ic.file_digest(str(REPO / "tunaos.toml")),
        "assets_sha256": {k: ic.file_digest(str(REPO / assets[k])) for k in ("about", "wallpaper", "mark")},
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
