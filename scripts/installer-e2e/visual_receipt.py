"""Visual assertions on the installed desktop of the image-installer harness (#4103).

One cell, yellowfin:gnome amd64. The screen contract and the region checks are
those of scripts/install-checkpoints.py and tests/install-pipeline-screens.yaml.
The receipt is `passed` only when every assertion passed. Splash and greeter
have no capture here yet, so it cannot pass. It changes no stage verdict.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import time
from pathlib import Path

from guest_checks import AS_USER, E2E_USER

CELL = "yellowfin:gnome"
REPO = Path(__file__).resolve().parents[2]
SPEC = REPO / "tests" / "install-pipeline-screens.yaml"
WALLPAPER_URI = "file:///usr/share/backgrounds/tunaos/tunaos-default.jpg"
UNIT = "tunaos-visual-about"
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


def _judge(ic, checkpoint, frame, asset, words):
    """(outcome, detail) of one frame against its checkpoint of the contract."""
    if ic.stddev(str(frame)) != -1 and ic.stddev(str(frame)) <= ic.BLANK_STDDEV:
        return "failed", "the frame is blank"
    if not ic.HAVE_OCR:
        return "blocked", "tesseract unavailable"
    text = ic.normalize(ic.ocr(str(frame)))
    bad = [f for f in checkpoint.get("forbid", []) if f in text]
    missing = [k for k in checkpoint.get("keywords", []) if k not in text]
    if bad or missing:
        return "failed", f"forbidden text {bad}, missing keywords {missing}"
    ic.journey_geometry(checkpoint, {checkpoint["id"].removeprefix("visual-"): asset}, [str(frame)])
    results = []
    for region in checkpoint["regions"]:
        if "artwork" in region:
            region["artwork"]["asset"] = asset
        if region["id"] in words:
            region["keywords"] = [words[region["id"]]]
        results.append(ic.judge_region(checkpoint["id"], region, [str(frame)], "yellowfin", False))
    for outcome in ("failed", "blocked"):
        hits = [f"{r['id']}: {r['reason']}" for r in results if r["outcome"] == outcome]
        if hits:
            return outcome, "; ".join(hits)
    return "passed", ""


def collect(cell, boot, root, shot, *, medium, booted, baseline, evidence, sleep=time.sleep):
    """Capture wallpaper and About, then write <boot>-visual-receipt.json."""
    ic = checkpoints()
    assets = ic.journey_assets(cell.split(":")[0])
    contract = {c["id"]: c for c in ic.load_spec(str(SPEC))["checkpoints"]}
    frames = {}
    rows = [{"id": name, "outcome": "not-run", "detail": "this harness has no capture for it yet"}
            for name in ("splash", "greeter")]

    def assertion(name, operation):
        row = {"id": name, "outcome": "blocked", "detail": ""}
        try:
            row["outcome"], row["detail"] = operation()
        except (OSError, RuntimeError, ValueError, KeyError) as exc:
            row["detail"] = str(exc)[:300]
        if name in frames:
            row["artifact"] = {"file": frames[name].name, "sha256": ic.file_digest(str(frames[name]))}
        rows.append(row)

    def capture(name):
        png = shot(f"6-visual-{name}")
        if png is not None:
            frames[name] = Path(png)
        return png

    def wallpaper():
        out = _guest(root, IN_SESSION + "".join(
            f"in_session gsettings get org.gnome.desktop.background {key} && "
            for key in ("picture-uri", "picture-uri-dark"))
            + f"sha256sum {WALLPAPER_URI.removeprefix('file://')}").split()
        if [v.strip("'") for v in out[:2]] != [WALLPAPER_URI] * 2:
            return "failed", f"the session uses another wallpaper: {out[:2]}"
        if out[2] != ic.InstalledJourney.digest(REPO / assets["wallpaper"]):
            return "failed", "the wallpaper bytes differ from the canonical file"
        if capture("wallpaper") is None:
            return "not-run", "no frame"
        return _judge(ic, contract["visual-wallpaper"], frames["wallpaper"], assets["wallpaper"], {})

    def about():
        release = dict(re.findall(r'^([A-Z_]+)="?([^"\n]*)"?$', _guest(root, "cat /etc/os-release"),
                                  re.MULTILINE))
        words = {"product-name": release["NAME"], "os-version": release["VERSION_ID"]}
        active = f"in_session systemctl --user is-active {UNIT}.service"
        _guest(root, IN_SESSION + f"in_session systemd-run --user --unit={UNIT} --collect "
                                  "gnome-control-center system about")
        try:
            sleep(15)
            _guest(root, IN_SESSION + active)
            if capture("about") is None:
                return "not-run", "no frame"
            _guest(root, IN_SESSION + active)
        finally:
            root(IN_SESSION + f"in_session systemctl --user stop {UNIT}.service")
        if "wallpaper" in frames and ic.frame_digest(str(frames["about"])) == ic.frame_digest(
                str(frames["wallpaper"])):
            return "failed", "stale frame: identical to the wallpaper frame"
        return _judge(ic, contract["visual-about"], frames["about"], assets["about"], words)

    def binding():
        status = json.loads(_guest(root, "bootc status --format=json"))
        now = status["status"]["booted"]["image"]["imageDigest"]
        if now != booted:
            return "failed", f"digest mismatch: stage 6 saw {booted}, the capture ran on {now}"
        return "passed", ""

    assertion("wallpaper", wallpaper)
    assertion("about", about)
    assertion("image-binding", binding)
    outcomes = {row["outcome"] for row in rows}
    receipt = {
        "schema_version": 1,
        "cell": cell,
        "boot": boot,
        "proof_class": "installed-media",
        "booted_digest": booted,
        "baseline_digest": baseline,
        "medium_sha256": ic.file_digest(str(medium)),
        "boot_id": root("cat /proc/sys/kernel/random/boot_id")[1].strip(),
        "run_id": os.environ.get("GITHUB_RUN_ID"),
        "attempt": os.environ.get("GITHUB_RUN_ATTEMPT"),
        "harness_sha256": ic.file_digest(__file__),
        "checkpoints_sha256": ic.file_digest(ic.__file__),
        "contract_sha256": ic.file_digest(str(SPEC)),
        "config_sha256": ic.file_digest(str(REPO / "tunaos.toml")),
        "assets_sha256": {k: ic.file_digest(str(REPO / assets[k])) for k in ("about", "wallpaper")},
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
    else:
        note = {"outcome": receipt["outcome"],
                "assertions": {r["id"]: r["outcome"] for r in receipt["assertions"]}}
    if note["outcome"] == "failed":
        print(f"::warning title={cell} {boot}::visual receipt failed: {note['assertions']}")
    return note
