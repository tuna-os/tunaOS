"""Regression for tunaOS#6302: a visible panel read as missing on grouper:cosmic.

Image installer run 53136027241, usb and cdrom: the panel is on the screen, but
the bright wallpaper shows through it. Of each of its rows 16% was within 6 of
the median colour, 58-63% within 18 and 86-88% within 40. It ends in an edge
across every column. The greeter of that run has that edge on 2%.

Falsification: behavioural. The real `cosmic_panel` runs on a synthetic screen
with those shares, and on the unfixed guest_checks.py it returns False for the
panel case.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "installer-e2e"))

import ocr_fallback
import run_e2e

BAR = (70, 63, 57)
# (share of the width in percent, distance from BAR), as measured above.
MIX = ((16, 0), (44, 15), (27, 35), (13, 48))


def _bar_row():
    # Spread the distances over the row, as a wallpaper does, not in blocks.
    offsets = [d for share, d in MIX for _ in range(share)]
    return b"".join(
        bytes(c + offsets[(x * 37) % 100] for c in BAR) for x in range(run_e2e.SCREEN_W)
    )


def _wallpaper_row(edge_percent=100):
    return b"".join(
        bytes((230, 190, 130)) if (x * 37) % 100 < edge_percent else _bar_row()[x * 3 : x * 3 + 3]
        for x in range(run_e2e.SCREEN_W)
    )


def _screen(top, below):
    return top * 32 + below * (run_e2e.SCREEN_H - 32)


@pytest.mark.parametrize(
    "pixels,want",
    [
        # The panel of the run over the bright wallpaper.
        (_screen(_bar_row(), _wallpaper_row()), True),
        # A wallpaper alone, as mixed as the bar, with no edge under row 31.
        (_screen(_bar_row(), _bar_row()), False),
        # A wallpaper with a horizon at that height over only part of the width.
        (_screen(_bar_row(), _wallpaper_row(edge_percent=85)), False),
        # A busy wallpaper with an edge at that height, but no common colour.
        (_screen(_wallpaper_row(edge_percent=50), bytes((10, 200, 10)) * run_e2e.SCREEN_W), False),
    ],
    ids=["panel", "no-edge", "partial-edge", "no-common-colour"],
)
def test_a_panel_that_shows_a_bright_wallpaper_is_seen(monkeypatch, pixels, want):
    monkeypatch.setattr(ocr_fallback, "raw_rgb", lambda _png: pixels)
    assert run_e2e.cosmic_panel("x.png") is want
