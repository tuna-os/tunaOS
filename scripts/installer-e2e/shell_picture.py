"""Pixel checks on a desktop screenshot: Pantheon's dock and clock, COSMIC's panel.

Split out of run_e2e.py; the function bodies are unchanged. `picture_verdict`
stays in run_e2e.py because it reads the flavor tables there.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import ocr_fallback

SCREEN_W, SCREEN_H = 1280, 800

# What the PICTURE of a Pantheon desktop holds (gurnard:pantheon run 46122173243:
# wallpaper and a lone '+', every shell process running). The top bar shows the
# clock of wingpanel-indicator-datetime; the dock shows its launchers as coloured
# icons on a translucent grey panel. The dock is the GTK4 io.elementary.dock: its
# AT-SPI tree names no launcher (run 46167189245: one node, "!", beside five icons
# on the screen), so the launchers are counted in the pixels.
MIN_DOCK_LAUNCHERS = 3
DOCK_BAND_TOP = 0.89  # the dock sits in the bottom 11% of the screen


def _panel(r, g, b):
    return max(r, g, b) >= 110 and max(r, g, b) - min(r, g, b) <= 30


def _icon(r, g, b):
    return max(r, g, b) >= 120 and max(r, g, b) - min(r, g, b) >= 70


def _runs(flags, gap, width):
    """(start, end) of runs of True in flags, bridging gaps shorter than `gap`
    and keeping runs at least `width` wide."""
    runs, start, last, idle = [], None, 0, 0
    for i, flag in enumerate([*flags, *([False] * (gap + 1))]):
        if flag:
            start = i if start is None else start
            last, idle = i, 0
        elif start is not None:
            idle += 1
            if idle >= gap:
                if last - start + 1 >= width:
                    runs.append((start, last))
                start = None
    return runs


def dock_icon_count(png):
    """Launcher icons on the dock panel of the screenshot: coloured blobs inside
    the widest grey band of the bottom strip. 0 when there is no dock, None when
    there is no ffmpeg to read the pixels."""
    if not shutil.which("ffmpeg"):
        return None
    try:
        header = Path(png).read_bytes()[16:24]
        width, height = int.from_bytes(header[:4], "big"), int.from_bytes(header[4:], "big")
        top = int(height * DOCK_BAND_TOP)
        band = height - top
        raw = subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-i", str(png), "-vf", f"crop={width}:{band}:0:{top},format=rgb24",
             "-f", "rawvideo", "-"],
            check=True, capture_output=True, timeout=60,
        ).stdout
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
        return None
    if len(raw) != width * band * 3:
        return None
    pixels = [raw[i:i + 3] for i in range(0, len(raw), 3)]
    columns = [pixels[x::width] for x in range(width)]
    grey = [sum(_panel(*c) for c in col) >= 4 for col in columns]
    panels = _runs(grey, 20, 1)
    if not panels:
        return 0
    left, right = max(panels, key=lambda r: r[1] - r[0])
    coloured = [sum(_icon(*c) for c in columns[x]) >= 6 for x in range(left, right + 1)]
    return len(_runs(coloured, 6, 10))


def top_bar_clock(png):
    """True when the top strip of the screenshot reads a clock, False when it
    does not, None when there is no OCR or no ffmpeg to say."""
    if not ocr_fallback.ocr_available() or not shutil.which("ffmpeg"):
        return None
    # The whole strip first. marlin:pantheon (installer run 47546954639, both
    # boots): over that wallpaper's stars the whole strip read as noise, though
    # the picture shows "Sat, Dec 5 17:59". Then the centred clock alone,
    # inverted to dark on light: it reads the time there, and still nothing on
    # the wallpaper-and-'+' picture of run 46122173243.
    reads = (("topbar", "crop=iw:40:0:0,scale=iw*3:-1,format=gray"),
             ("topbar-centre", "crop=iw*0.4:30:iw*0.3:0,scale=iw*3:-1,format=gray,negate"))
    for suffix, crop in reads:
        strip = Path(png).with_name(Path(png).stem + f"-{suffix}.png")
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", str(png), "-vf", crop, str(strip)],
                check=True, timeout=60,
            )
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
            return None
        if re.search(r"\b\d{1,2}[:.]\d{2}\b", ocr_fallback.ocr_text(strip, psm="7")):
            return True
    return False


# Rows inside cosmic-panel's bar, above and below its text. In run 50838111534
# at least 98% of each was the bar's colour on yellowfin:cosmic, and at most 5%
# of each was one colour on sailfin:cosmic, which showed only its wallpaper.
PANEL_ROWS = (1, 3, 5, 29)
PANEL_SHARE = 0.75


def cosmic_panel(png):
    """True when a bar of one colour spans the top of the screenshot, False when
    it does not, None when the picture cannot be read."""
    try:
        raw = ocr_fallback.raw_rgb(png) if png else b""
    except (subprocess.SubprocessError, OSError):
        return None
    if len(raw) != SCREEN_W * SCREEN_H * 3:
        return None
    rows = [raw[y * SCREEN_W * 3:(y + 1) * SCREEN_W * 3] for y in PANEL_ROWS]
    # The median of the first row: the bar's colour, whatever the theme.
    bar = [sorted(rows[0][channel::3])[SCREEN_W // 2] for channel in range(3)]
    return all(
        sum(all(abs(row[i + c] - bar[c]) <= 6 for c in range(3)) for i in range(0, len(row), 3))
        >= SCREEN_W * PANEL_SHARE
        for row in rows
    )
