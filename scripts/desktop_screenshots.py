#!/usr/bin/env python3
"""Pick the weekly desktop pictures from the nightly image-installer runs.

image-installer.yml installs every grid cell of tunaos.toml in a VM each night
and photographs the installed desktop after the login. This takes those
pictures. It builds and boots nothing (weekly-desktop-screenshots.yml).

    desktop_screenshots.py select --repo OWNER/REPO --out DIR

writes DIR/<variant>-<flavor>.png for each cell with a picture to publish, and
DIR/desktops.json, the record of every published picture.
scripts/screenshot-release.py publishes both.

Only `<lane>-6-desktop-status.png` is ever read from an artifact. The other
pictures show installer pages, and one of them shows a disk recovery key. A
picture is refused when:

  * the desktop stage of its lane did not pass;
  * it is not a full screen, or it is blank by the harness's own rule;
  * it shows a login screen: the stage passed on ohio:tuna in run 50838111534
    with the greeter on screen, because the user's session was still listed;
  * the text on it names a recovery key.

A first-run window (GNOME's tour, KDE's Welcome Center) hides much of the
desktop, so such a picture never replaces one without it. A cell with no usable
picture keeps the one it has, and the record keeps its date.

The exit status is 1 when there is no picture to publish.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import importlib
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "scripts/installer-e2e")]

import image_installer_results as results
import ocr_fallback
import run_e2e

release = importlib.import_module("screenshot-release")
RECORD = release.RECORD
STAGE = "desktop-status"
PICTURE = "{lane}-6-desktop-status.png"
# A night can fail a cell or be cancelled. Three nights that have artifacts
# give a cell three chances and cost about 130 API calls.
NIGHTS = 3
MAX_BYTES = 20 * 1024 * 1024

# What OCR reads on each first-run window of run 50838111534: COSMIC, KDE,
# GNOME, Ubuntu's GNOME, and DankMaterialShell on niri.
FIRST_RUN = re.compile(
    r"accessibility setup|welcome center|take tour|location services|what.?s new")
# GDM and the DankMaterialShell greeter.
LOGIN = re.compile(r"not listed\?|select user")
SECRET = re.compile(r"recovery key", re.IGNORECASE)


def login_screen(guest: str) -> bool:
    """True when a greeter took the seat after the user's session started.

    `guest` holds `loginctl list-sessions` rows: SESSION UID USER SEAT LEADER
    CLASS ... The first-boot setup is a greeter-class session as well. It
    starts before the user logs in and can stay listed behind the desktop
    (albacore:tuna, run 50838111534), so the order of the leaders decides.
    """
    user, greeter = 0, 0
    for line in guest.splitlines():
        fields = line.split()
        if len(fields) < 6 or not fields[3].startswith("seat") or not fields[4].isdigit():
            continue
        if fields[2] == run_e2e.E2E_USER:
            user = max(user, int(fields[4]))
        elif fields[5].startswith("greeter"):
            greeter = max(greeter, int(fields[4]))
    return greeter > user


def refusal(picture: Path, guest: str, text: str) -> str:
    """Why this picture must not be published, or ""."""
    try:
        pixels = len(ocr_fallback.raw_rgb(picture)) // 3
    except subprocess.SubprocessError:
        return "the picture cannot be read"
    if pixels != run_e2e.SCREEN_W * run_e2e.SCREEN_H:
        return "the picture is not a full screen"
    if SECRET.search(text) or ocr_fallback.RECOVERY_KEY_RE.search(text):
        return "the picture names a recovery key"
    if run_e2e.blank(picture):
        return "the picture is blank"
    if login_screen(guest) or LOGIN.search(text):
        return "the picture shows a login screen"
    return ""


def read_text(picture: Path) -> str:
    return " ".join(ocr_fallback.ocr_text(picture).split())


def desktop_files(archive) -> dict[str, tuple[dict, bytes]]:
    """lane -> (desktop stage record, PNG) for the lanes whose stage passed."""
    found = {}
    with zipfile.ZipFile(archive) as bundle:
        members = {i.filename.rsplit("/", 1)[-1]: i for i in bundle.infolist()}
        for lane in results.LANES:
            report, picture = members.get(f"{lane}-stages.json"), members.get(PICTURE.format(lane=lane))
            if not report or not picture or picture.file_size > MAX_BYTES:
                continue
            stages = json.loads(bundle.read(report))
            if results.lane_statuses(lane, stages).get(STAGE) == "pass":
                record = next(s for s in stages["stages"] if s["id"] == STAGE)
                found[lane] = (record, bundle.read(picture))
    return found


def judge(files: dict[str, tuple[dict, bytes]], text_of=read_text) -> dict:
    """The best picture of one cell in one night.

    {"png", "lane", "first_run_window", "image"}, or {"refused": why}. The
    first lane without a first-run window wins, else the first usable lane.
    """
    best, why = None, "no boot lane passed the desktop stage"
    for lane, (record, png) in files.items():
        with tempfile.TemporaryDirectory() as tmp:
            picture = Path(tmp) / "desktop.png"
            picture.write_bytes(png)
            text = text_of(picture).lower()
            reason = refusal(picture, str(record.get("guest") or ""), text)
        if reason:
            why = f"{lane}: {reason}"
            continue
        choice = {"png": png, "lane": lane, "image": str(record.get("published") or ""),
                  "first_run_window": bool(FIRST_RUN.search(text))}
        if not choice["first_run_window"]:
            return choice
        best = best or choice
    return best or {"refused": why}


def select(cells: dict[str, str], runs: list[dict], artifacts_of, look,
           published: dict[str, dict]) -> tuple[dict[str, dict], dict[str, str]]:
    """(tag -> picture to publish, tag -> why the cell keeps what it has).

    cells maps a tag (`bonito-gnome`) to its cell. runs are newest first, with
    "id" and "created_at". artifacts_of(run id) lists {"id", "name",
    "expired"}. look(artifact id) returns judge()'s verdict, or None when the
    artifact cannot be read. published is the `pictures` part of the record.
    """
    chosen: dict[str, dict] = {}
    kept: dict[str, str] = {}
    nights = 0
    for run in runs:
        # A picture older than the published one is no update.
        open_tags = [tag for tag in cells
                     if chosen.get(tag, {}).get("first_run_window", True)
                     and run["created_at"] >= published.get(tag, {}).get("taken", "")]
        if nights == NIGHTS or not open_tags:
            break
        artifacts = {a["name"].removeprefix("image-installer-"): a["id"]
                     for a in artifacts_of(run["id"]) if not a["expired"]}
        wanted = [tag for tag in open_tags if tag in artifacts]
        if not wanted:
            continue
        nights += 1
        with concurrent.futures.ThreadPoolExecutor(os.cpu_count() or 2) as pool:
            verdicts = list(pool.map(look, [artifacts[tag] for tag in wanted]))
        for tag, verdict in zip(wanted, verdicts):
            verdict = verdict or {"refused": "the artifact could not be read"}
            if "refused" in verdict:
                kept.setdefault(tag, verdict["refused"])
            elif tag not in chosen or not verdict["first_run_window"]:
                chosen[tag] = {**verdict, "taken": run["created_at"], "run_id": run["id"]}
    for tag in list(chosen):
        if chosen[tag]["first_run_window"] and published.get(tag, {}).get("first_run_window") is False:
            del chosen[tag]
            kept[tag] = "a first-run window covers the new picture"
    for tag in cells:
        if tag not in chosen:
            kept.setdefault(tag, "no newer picture")
    return chosen, {tag: why for tag, why in kept.items() if tag not in chosen}


def new_record(cells: dict[str, str], chosen: dict[str, dict], published: dict[str, dict]) -> dict:
    """The record after this publish. Pictures that stay keep their entry."""
    pictures = dict(published)
    for tag, choice in chosen.items():
        pictures[tag] = {"cell": cells[tag],
                         **{k: choice[k] for k in ("taken", "run_id", "lane", "image", "first_run_window")}}
    return {"schema": 1, "pictures": dict(sorted(pictures.items()))}


def summary(chosen: dict[str, dict], kept: dict[str, str], published: dict[str, dict]) -> str:
    covered = sorted(tag for tag, c in chosen.items() if c["first_run_window"])
    lines = ["### Desktop screenshots", "",
             f"{len(chosen)} new pictures, {len(kept)} cells keep what they have."]
    if covered:
        lines += ["", f"A first-run window covers part of {len(covered)}: {', '.join(covered)}."]
    if kept:
        lines += ["", "| Not updated | Why | Published picture |", "|---|---|---|"]
        lines += [f"| {tag} | {why} | {published.get(tag, {}).get('taken', '')[:10] or 'no dated picture'} |"
                  for tag, why in sorted(kept.items())]
    return "\n".join(lines) + "\n"


# ── GitHub ─────────────────────────────────────────────────────────────────

def gh_json(path: str):
    return json.loads(subprocess.run(
        ["gh", "api", path], capture_output=True, text=True, check=True, timeout=120).stdout)


def grid_cells() -> dict[str, str]:
    """tag -> cell for the cells that the nightly installs, from tunaos.toml."""
    out = subprocess.run(
        [sys.executable, str(ROOT / "scripts/installer-e2e/matrix.py"), "--grid"],
        capture_output=True, text=True, check=True).stdout
    return {row["tag"]: row["cell"] for row in json.loads(out)["include"]}


def published_record(repo: str) -> dict[str, dict]:
    """The published pictures by tag; {} before the first record exists.

    Any other failure to read it is an error: without the record a covered or
    older picture could replace a good one.
    """
    tag = release.RELEASE_TAG
    listed = subprocess.run(
        ["gh", "release", "view", tag, "--repo", repo, "--json", "assets", "--jq", ".assets[].name"],
        check=False, capture_output=True, text=True, timeout=120)
    if listed.returncode != 0:
        if "release not found" in listed.stderr:
            return {}
        raise RuntimeError(f"cannot read the {tag} release: {listed.stderr.strip()}")
    if RECORD not in listed.stdout.split():
        return {}
    text = subprocess.run(
        ["gh", "release", "download", tag, "--repo", repo, "--pattern", RECORD, "--output", "-"],
        capture_output=True, text=True, check=True, timeout=120).stdout
    return json.loads(text)["pictures"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    pick = sub.add_parser("select", help="write the pictures to publish, and the new record")
    pick.add_argument("--repo", required=True)
    pick.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)

    # Without tesseract every picture would read as free of a recovery key.
    if not ocr_fallback.ocr_available():
        print("::error::tesseract is not installed, so no picture can be checked", file=sys.stderr)
        return 1

    def look(artifact_id: int) -> dict:
        with results.open_artifact(args.repo, artifact_id) as archive:
            return judge(desktop_files(archive))

    def artifacts_of(run_id: int) -> list[dict]:
        found, page = [], 1
        while True:
            got = gh_json(f"repos/{args.repo}/actions/runs/{run_id}/artifacts?per_page=100&page={page}")
            found += got["artifacts"]
            if len(found) >= got["total_count"] or not got["artifacts"]:
                return found
            page += 1

    cells, published = grid_cells(), published_record(args.repo)
    runs = gh_json(f"repos/{args.repo}/actions/workflows/{results.WORKFLOW}/runs"
                   "?event=schedule&branch=main&status=completed&per_page=10")["workflow_runs"]
    chosen, kept = select(cells, runs, artifacts_of,
                          lambda artifact: results.retried(look, artifact), published)

    text = summary(chosen, kept, published)
    print(text)
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(text)
    if not chosen:
        print(f"::error::no {results.WORKFLOW} night gave a new desktop picture", file=sys.stderr)
        return 1
    args.out.mkdir(parents=True, exist_ok=True)
    for tag, choice in chosen.items():
        (args.out / f"{tag}.png").write_bytes(choice["png"])
    (args.out / RECORD).write_text(
        json.dumps(new_record(cells, chosen, published), indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
