#!/usr/bin/env python3
"""Draw a Noto Emoji as coloured ASCII art for fastfetch.

    scripts/branding/draw-ascii-art.py EMOJI [EMOJI...] [--output DIR]
    scripts/branding/draw-ascii-art.py --all

Reads scripts/branding/emoji/<codepoints>.svg and writes
scripts/branding/ascii/<codepoints>.txt. Run it by hand for a new emoji, then
look at the art and touch it up if it needs it: the committed file is the
source, and make-fastfetch-logos.py only reads it. Nothing in CI or a build
runs this script, so its libraries are not in requirements-branding.txt:

    pip install numpy pillow resvg-py

How it draws: the emoji is rasterised and cut into character cells. A cell on
the outline gets the character whose shape covers the same part of the cell; a
cell inside gets one from RAMP by its brightness. The cell colours are reduced
to COLOURS, because fastfetch knows nine per logo and two are kept for the
caption. Only printable ASCII is used, so the art survives every font and the
Linux console. Never '$': fastfetch reads it as a colour mark.
"""
from __future__ import annotations

import argparse
import importlib.util
import io
import sys
from pathlib import Path

import numpy as np
import resvg_py
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
COLS, ROWS = 34, 17  # leaves 41 columns for the text in an 80-column terminal
COLOURS = 7
OUTLINE = ".'`,:;-_=^*!|/\\()<>\"~dbPYqp"
RAMP = ".:-=+*o%#8&@"
CELL_W, CELL_H = 8, 16  # samples per cell; a terminal cell is about 1:2
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"

_spec = importlib.util.spec_from_file_location("make_logos", HERE / "make-logos.py")
make_logos = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(make_logos)


def shapes(font_path):
    """How each OUTLINE character covers a cell, 0 to 1."""
    font = ImageFont.truetype(font_path, 64)
    size = (round(font.getlength("M")), sum(font.getmetrics()))
    drawn = []
    for char in OUTLINE:
        image = Image.new("L", size)
        ImageDraw.Draw(image).text((0, 0), char, font=font, fill=255)
        drawn.append(np.asarray(image.resize((CELL_W, CELL_H), Image.BOX)).astype(float))
    drawn = np.array(drawn)
    return drawn / drawn.max()


def sample(svg):
    """The drawing cropped to its ink: colours, coverage, columns and rows."""
    png = resvg_py.svg_to_bytes(svg_string=svg, width=1024, height=1024)
    image = Image.open(io.BytesIO(bytes(png))).convert("RGBA")
    image = image.crop(image.getbbox())
    cols, rows = COLS, round(COLS * image.height / image.width / 2)
    if rows > ROWS:
        cols, rows = round(ROWS * 2 * image.width / image.height), ROWS
    pixels = np.asarray(image).astype(float)
    alpha = pixels[..., 3] / 255

    def shrink(plane):
        plane = Image.fromarray(plane.astype("float32"))
        return np.asarray(plane.resize((cols * CELL_W, rows * CELL_H), Image.BOX))

    coverage = shrink(alpha)
    colour = np.stack([shrink(pixels[..., i] * alpha) for i in range(3)], -1)
    return np.clip(colour / np.maximum(coverage[..., None], 1e-3), 0, 255), coverage, cols, rows


def palette(colours):
    """Reduce to COLOURS by k-means from the farthest points; no randomness."""
    points = np.array(colours, float)
    centres = [points[((points - points.mean(0)) ** 2).sum(1).argmax()]]
    while len(centres) < COLOURS:
        distance = np.min([((points - c) ** 2).sum(1) for c in centres], 0)
        if distance.max() < 60:
            break
        centres.append(points[distance.argmax()])
    centres = np.array(centres)
    for _ in range(40):
        nearest = ((points[:, None] - centres[None]) ** 2).sum(2).argmin(1)
        centres = np.array([points[nearest == i].mean(0) if (nearest == i).any() else c
                            for i, c in enumerate(centres)])
    return centres, ((points[:, None] - centres[None]) ** 2).sum(2).argmin(1)


def draw(svg, templates):
    colour, coverage, cols, rows = sample(svg)
    light = colour @ np.array([0.30, 0.59, 0.11]) / 255
    low, high = np.percentile(light[coverage > 0.5], (4, 96))
    high = max(high, low + 0.18)
    cells = {}
    for y in range(rows):
        for x in range(cols):
            at = np.s_[y * CELL_H:(y + 1) * CELL_H, x * CELL_W:(x + 1) * CELL_W]
            ink = coverage[at]
            if ink.mean() < 0.12:
                continue
            mean = (colour[at] * ink[..., None]).sum((0, 1)) / ink.sum()
            if ink.mean() < 0.78:
                char = OUTLINE[((templates - ink * 0.9) ** 2).mean((1, 2)).argmin()]
            else:
                level = ((light[at] * ink).sum() / ink.sum() - low) / (high - low)
                char = RAMP[int(np.clip(level * 0.8 + 0.2, 0, 0.999) * len(RAMP))]
            # Lift near-black, which a dark terminal would swallow.
            mean = mean + max(0, 95 - mean.max())
            cells[y, x] = char, np.minimum(mean * 1.08, 255)
    centres, nearest = palette([c for _, c in cells.values()])
    index = dict(zip(cells, nearest))
    lines = []
    for y in range(rows):
        line, current = "", None
        for x in range(cols):
            if (y, x) not in cells:
                line += " "
                continue
            if index[y, x] != current:
                current = index[y, x]
                line += f"${current + 1}"
            line += cells[y, x][0]
        lines.append(line.rstrip())
    return ["#" + "".join(f"{round(v):02x}" for v in c) for c in centres], lines


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("emoji", nargs="*", help="an emoji, for example 🐠")
    parser.add_argument("--all", action="store_true", help="every SVG in scripts/branding/emoji/")
    parser.add_argument("--output", type=Path, default=HERE / "ascii")
    parser.add_argument("--font", default=FONT, help="the monospaced font whose shapes the outline follows")
    args = parser.parse_args()
    stems = ["_".join(f"{p:x}" for p in make_logos.codepoints(e)) for e in args.emoji]
    if args.all:
        stems = sorted(p.stem for p in make_logos.EMOJI.glob("*.svg"))
    if not stems:
        parser.error("name an emoji, or pass --all")
    args.output.mkdir(parents=True, exist_ok=True)
    templates = shapes(args.font)
    for stem in stems:
        colours, lines = draw((make_logos.EMOJI / f"{stem}.svg").read_text(encoding="iso-8859-1"), templates)
        marks = "+".join(f"U+{int(p, 16):04X}" for p in stem.split("_"))
        header = [f"# {marks}, after Noto Emoji (Apache License 2.0). First drawn by draw-ascii-art.py; edit freely.",
                  "# colours: " + " ".join(colours)]
        (args.output / f"{stem}.txt").write_text("\n".join(header + lines) + "\n", encoding="ascii")
        print(stem)
    return 0


if __name__ == "__main__":
    sys.exit(main())
