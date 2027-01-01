#!/usr/bin/env python3
"""Is the session on the screen? Checks a picture of a booted Snapper desktop.

A running process does not prove a display: Pantheon's panel ran with nothing
painted (run 48433508870, #5652). So the boot gate (snapper/ci.sh boot) compares
the picture with the wallpaper that snapper/branding.py put into the session:

  wallpaper  the picture follows the wallpaper (correlation of brightness, so a
             black or a one-colour screen scores 0)
  panel      the top band differs from the wallpaper there, after the dimming
             of the rest of the screen: a panel is painted

Usage: session_gate.py PNG WALLPAPER [CHECK ...]

It prints both numbers and a brightness map of the picture for every desktop,
so the job log shows what was on screen. Only the named checks can fail.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageOps

PANEL_HEIGHT = 30
PANEL_DIFF = 60  # brightness steps; text and icons, not the scaling of the wallpaper
MIN_WALLPAPER = 0.8
MIN_PANEL = 0.003  # a clock alone is about 0.8 % of the band at 1280 pixels
SHADES = " .:-=+*#%@"


def correlation(a: list[int], b: list[int]) -> tuple[float, float, float]:
    """The correlation, and the gain and offset that turn b into a."""
    mean_a, mean_b = sum(a) / len(a), sum(b) / len(b)
    cov = sum((x - mean_a) * (y - mean_b) for x, y in zip(a, b))
    var_a = sum((x - mean_a) ** 2 for x in a)
    var_b = sum((y - mean_b) ** 2 for y in b)
    gain = cov / var_b if var_b else 0.0
    return (cov / (var_a * var_b) ** 0.5 if var_a and var_b else 0.0), gain, mean_a - gain * mean_b


def measure(picture: Path, wallpaper: Path) -> dict[str, float]:
    screen = Image.open(picture).convert("L")
    # Every session scales the wallpaper to fill the screen, centred.
    expected = ImageOps.fit(Image.open(wallpaper).convert("L"), screen.size)
    small = (64, 40)
    found, gain, offset = correlation(list(screen.resize(small).tobytes()), list(expected.resize(small).tobytes()))
    band = (0, 0, screen.width, min(PANEL_HEIGHT, screen.height))
    below = (0, band[3], screen.width, screen.height)
    # A session may dim or lighten the whole wallpaper. That is no panel, so
    # the area below the band gives the brightness to expect in the band.
    if screen.height > band[3]:
        _, gain, offset = correlation(
            list(screen.crop(below).resize(small).tobytes()), list(expected.crop(below).resize(small).tobytes()))
    top = expected.crop(band).point(lambda v: max(0, min(255, round(v * gain + offset))))
    diff = ImageChops.difference(screen.crop(band), top).tobytes()
    return {"wallpaper": found, "panel": sum(d > PANEL_DIFF for d in diff) / len(diff)}


def brightness_map(picture: Path, width: int = 96, height: int = 27) -> str:
    data = Image.open(picture).convert("L").resize((width, height)).tobytes()
    rows = (data[y * width:(y + 1) * width] for y in range(height))
    return "\n".join("|" + "".join(SHADES[v * len(SHADES) // 256] for v in row) + "|" for row in rows)


def main(argv: list[str]) -> int:
    picture, wallpaper, checks = Path(argv[0]), Path(argv[1]), argv[2:]
    minimum = {"wallpaper": MIN_WALLPAPER, "panel": MIN_PANEL}
    found = measure(picture, wallpaper)
    print(brightness_map(picture))
    failed = [c for c in checks if found[c] < minimum[c]]
    for name, value in found.items():
        state = "FAIL" if name in failed else "pass" if name in checks else "not checked"
        print(f"session picture: {name} {value:.4f} (minimum {minimum[name]}): {state}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
