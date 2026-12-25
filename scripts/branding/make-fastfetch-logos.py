#!/usr/bin/env python3
"""Put each variant's ASCII creature over its name, for fastfetch.

    scripts/branding/make-fastfetch-logos.py [--output DIR]

Writes two files per variant to system_files/usr/share/tunaos/fastfetch/:

    <variant>.txt        the art, with fastfetch's $N colour marks
    <variant>.logo.json  the config's "logo" object: the art's path, what $1
                         to $9 mean, and where the art stands

The art is the variant's `emoji`, read from scripts/branding/ascii/ (drawn by
draw-ascii-art.py). Under it the name floats between waves. $1 is the
variant's accent (the waves), $2 is bold in the terminal's own text colour
(the name), and $3 to $9 are the colours of the art.

A fork whose emoji has no art yet gets the name as a two-tone block
lettermark above the text: the letters in $1 and the shading in $2, a dim grey.

90-image-info.sh points fastfetch at the variant's files. Needs the pinned
requirements-branding.txt; the output is committed and checked by
scripts/branding/check-artwork.py, builds never run this.

The name is the one os-release shows (PRETTY_NAME), from tunaos.toml:
bonito-rawhide publishes as bonito and flounder-sid as flounder, so they share
a name and differ in art and colour.
"""

import argparse
import importlib.util
import json
import re
from pathlib import Path

import pyfiglet

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
ART = HERE / "ascii"
OUT = REPO / "system_files/usr/share/tunaos/fastfetch"
MAX_BESIDE = 35  # leave 41 columns for the text beside it in 80
MAX_WIDTH = 76  # fit an 80-column terminal with fastfetch's padding
SHADE = set("╗╔╝╚║═")

_spec = importlib.util.spec_from_file_location("tunaos_config", REPO / "scripts/lib/tunaos_config.py")
tunaos_config = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tunaos_config)

# Too wide for one line in any block font: stack it.
STACK = {"hummingbird": ["Humming", "bird"]}


def render(word):
    for font in ("ansi_shadow", "ansi_regular"):
        art = pyfiglet.figlet_format(word, font=font, width=400)
        lines = [l.rstrip() for l in art.splitlines()]
        while lines and not lines[-1]:
            lines.pop()
        if max(len(l) for l in lines) <= MAX_WIDTH:
            return lines
    return lines


def two_tone(line):
    out, cur = [], None
    for ch in line:
        tone = "$2" if ch in SHADE else "$1" if ch != " " else cur
        if tone != cur and ch != " ":
            out.append(tone)
            cur = tone
        out.append(ch)
    return "".join(out)


def visible(line):
    return re.sub(r"\$[1-9]", "", line)


def truecolor(hexcolour):
    return "38;2;" + ";".join(str(int(hexcolour[i:i + 2], 16)) for i in (1, 3, 5))


def art(emoji):
    """The emoji's committed art: (colours, lines), or None when it has none."""
    path = ART / ("_".join(f"{ord(c):x}" for c in emoji if ord(c) != 0xFE0F) + ".txt")
    if not path.is_file():
        return None
    lines = path.read_text(encoding="ascii").splitlines()
    colours = next(l for l in lines if l.startswith("# colours: ")).split()[2:]
    lines = [l for l in lines if not l.startswith("# ")]
    # $1 and $2 are the caption's, so the art starts at $3.
    return colours, [re.sub(r"\$([1-7])", lambda m: f"${int(m.group(1)) + 2}", l) for l in lines]


def caption(name):
    """The name, letterspaced if that fits, floating between waves."""
    spaced = " ".join(name.upper())
    if len(spaced) + 14 > MAX_BESIDE:
        spaced = name.upper()
    return [f"$1~^~^~  $2{spaced}  $1~^~^~", "$1" + "^~" * (len(spaced) // 2 + 3) + "^"]


def logo(emoji, name, accent, stack=None):
    """One image's logo: (lines with $N marks, how fastfetch shows them)."""
    drawn = art(emoji)
    if drawn is None:
        lines = [two_tone(l) for part in stack or [name] for l in render(part)]
        # Too wide to stand beside the text.
        return lines, {"position": "top", "color": {"1": truecolor(accent), "2": "90"},
                       "padding": {"top": 1, "left": 2}}
    colours, lines = drawn
    under = caption(name)
    width = max(len(visible(l)) for l in [*lines, *under])
    pad = " " * ((width - max(len(visible(l)) for l in lines)) // 2)
    lines = [pad + l if l else l for l in lines] + [""]
    lines += [" " * ((width - len(visible(l))) // 2) + l for l in under]
    codes = {"1": truecolor(accent), "2": "1;39"}
    codes.update((str(i), truecolor(c)) for i, c in enumerate(colours, 3))
    if width > MAX_BESIDE:
        return lines, {"position": "top", "color": codes, "padding": {"top": 1, "left": 1}}
    return lines, {"position": "left", "color": codes, "padding": {"top": 1, "left": 1, "right": 3}}


def settings(source, layout):
    """The config's "logo" object. `file` replaces the $N marks in the art."""
    return {"type": "file", "source": source, **layout}


def write(output, name, lines, layout):
    output.mkdir(parents=True, exist_ok=True)
    (output / f"{name}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (output / f"{name}.logo.json").write_text(
        json.dumps(settings(f"/{OUT.relative_to(REPO / 'system_files')}/{name}.txt", layout)) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=OUT)
    args = parser.parse_args()
    config = tunaos_config.load(REPO / "tunaos.toml")
    for vid, name in tunaos_config.display_names(config).items():
        variant = config["variants"][vid]
        lines, layout = logo(variant["emoji"], name, variant["branding"]["accent"], STACK.get(vid))
        write(args.output, vid, lines, layout)
        print(f"{vid}: {name} ({max(len(visible(l)) for l in lines)} cols, {len(lines)} rows)")


if __name__ == "__main__":
    main()
