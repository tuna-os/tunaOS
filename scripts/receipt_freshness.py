"""Cut-over targets whose receipt tested an older installer than the pinned one.

gen-matrix-status.py lists them under "Live overlay" (#5971). Everything comes
from the repository: the receipts, and the date on which the pin reached main.
A GNOME receipt names the installer bundle's digest, which is the pin. The
receipts of the other desktops name a Flatpak commit that the pin does not
tell, so for them a receipt older than the pin is behind it.
"""

from __future__ import annotations

import datetime
import json
import re
import subprocess
from pathlib import Path

LIMIT = datetime.timedelta(days=3)
ROOT = Path(__file__).resolve().parents[1]


def pin_landed(digest: str, root: Path = ROOT) -> datetime.datetime | None:
    """When `digest` reached this branch; None when the history does not say."""
    date = subprocess.run(
        ["git", "-C", str(root), "log", "-1", "--first-parent", "-m", "--format=%cI",
         f"-S{digest}", "--", "image-versions.yaml"],
        check=True, capture_output=True, text=True).stdout.split()
    return datetime.datetime.fromisoformat(date[0]) if date else None


def long_stale(targets: list[dict], downloads: dict, receipts_dir: Path, landed,
               now: datetime.datetime) -> list[str]:
    """`variant:flavor` of targets behind a pin that landed over LIMIT ago."""
    stale = []
    for target in targets:
        if "evidence" not in target:
            continue  # An inheriting NVIDIA target follows its sibling.
        receipt = json.loads((receipts_dir / f"{target['evidence'].removeprefix('sha256:')}.json").read_text())
        desktop = re.split("-", target["flavor"])[0]
        images = downloads["installer_image_digest"]
        pin = images[desktop]["x86_64"] if desktop in images else downloads["bootc_installer_sha256"]["x86_64"]
        since = landed(pin.removeprefix("sha256:"))
        if since is None or now - since <= LIMIT:
            continue
        if desktop in images:
            behind = datetime.datetime.fromisoformat(receipt["qualifiedAt"]) < since
        else:
            behind = receipt["inputs"]["installer"] != f"sha256:{pin.removeprefix('sha256:')}"
        if behind:
            stale.append(f"{target['variant']}:{target['flavor']}")
    return sorted(stale)


def board_line(stale: list[str]) -> str:
    """One line that starts with "Strict receipts": VOLATILE_LINE masks it."""
    if not stale:
        return f"Strict receipts: none is behind the pinned installer for more than {LIMIT.days} days."
    return (f"Strict receipts behind the pinned installer for more than {LIMIT.days} days ({len(stale)}): "
            + ", ".join(f"`{cell}`" for cell in stale)
            + ". Each needs a rebuilt live overlay and a strict run that passes.")
