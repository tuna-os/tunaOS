#!/usr/bin/env python3
"""Boot-gate screenshot checks for Snapper sessions (stdlib PNG reader).

Used by snapper/ci.sh to verify display output on desktop sessions where a
running process alone does not prove pixels mapped cleanly:
  - pantheon-panel: checks the top panel band is not blank/uniform black.
  - nonblank:       checks a compositor capture is populated and non-empty.
"""
from __future__ import annotations

import argparse
import struct
import sys
import zlib
from pathlib import Path


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def read_png_rgb(path: Path) -> tuple[int, int, list[bytearray]]:
    """Decode an 8-bit non-interlaced RGB/RGBA/Grayscale PNG into RGB scanlines."""
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"{path}: not a PNG file")

    pos = 8
    width = height = bit_depth = color_type = interlace = 0
    idat = bytearray()
    while pos + 8 <= len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            width, height, bit_depth, color_type, _comp, _filt, interlace = struct.unpack(">IIBBBBB", chunk)
        elif kind == b"IDAT":
            idat.extend(chunk)
        elif kind == b"IEND":
            break

    if bit_depth != 8 or interlace != 0:
        raise ValueError(f"{path}: unsupported PNG format depth={bit_depth} interlace={interlace}")
    channels = {0: 1, 2: 3, 4: 2, 6: 4}.get(color_type)
    if channels is None:
        raise ValueError(f"{path}: unsupported PNG color_type={color_type}")

    raw = zlib.decompress(bytes(idat))
    stride = width * channels
    prev = bytearray(stride)
    rows: list[bytearray] = []
    idx = 0
    for _ in range(height):
        ftype = raw[idx]
        idx += 1
        scan = bytearray(raw[idx:idx + stride])
        idx += stride
        if ftype == 1:
            for i in range(channels, stride):
                scan[i] = (scan[i] + scan[i - channels]) & 0xFF
        elif ftype == 2:
            for i in range(stride):
                scan[i] = (scan[i] + prev[i]) & 0xFF
        elif ftype == 3:
            for i in range(stride):
                left = scan[i - channels] if i >= channels else 0
                scan[i] = (scan[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:
            for i in range(stride):
                left = scan[i - channels] if i >= channels else 0
                up_left = prev[i - channels] if i >= channels else 0
                scan[i] = (scan[i] + _paeth(left, prev[i], up_left)) & 0xFF
        elif ftype != 0:
            raise ValueError(f"{path}: unsupported PNG filter type={ftype}")
        prev = scan
        if channels == 3:
            rows.append(scan)
        elif channels == 4:
            rgb = bytearray(width * 3)
            rgb[0::3] = scan[0::4]
            rgb[1::3] = scan[1::4]
            rgb[2::3] = scan[2::4]
            rows.append(rgb)
        else:
            rgb = bytearray(width * 3)
            rgb[0::3] = scan[0::channels]
            rgb[1::3] = scan[0::channels]
            rgb[2::3] = scan[0::channels]
            rows.append(rgb)
    return width, height, rows


def _band_stats(rows: list[bytearray], width: int, y_end: int) -> tuple[int, int]:
    colors: set[tuple[int, int, int]] = set()
    max_val = 0
    for scan in rows[:y_end]:
        for x in range(0, width * 3, 3):
            r, g, b = scan[x], scan[x + 1], scan[x + 2]
            if len(colors) < 64:
                colors.add((r, g, b))
            hi = max(r, g, b)
            if hi > max_val:
                max_val = hi
    return len(colors), max_val


def check_pantheon_panel_png(path: Path, panel_height: int = 36, min_colors: int = 4, min_luma: int = 30) -> tuple[bool, str]:
    """Verify the top panel band shows rendered panel content rather than blank black."""
    width, height, rows = read_png_rgb(path)
    if width == 0 or height == 0:
        return False, f"{path}: empty image dimensions {width}x{height}"
    band = min(panel_height, height)
    colors, max_val = _band_stats(rows, width, band)
    ok = colors >= min_colors and max_val >= min_luma
    return ok, f"top {band}px colors>={colors} max_rgb={max_val}"


def check_nonblank_png(path: Path, min_bytes: int = 20000, min_colors: int = 8, min_luma: int = 30) -> tuple[bool, str]:
    """Verify a compositor screenshot file is large enough and contains varied non-black pixels."""
    size = path.stat().st_size
    if size < min_bytes:
        return False, f"{path}: size {size} < {min_bytes} bytes"
    width, height, rows = read_png_rgb(path)
    if width == 0 or height == 0:
        return False, f"{path}: empty image dimensions {width}x{height}"
    colors, max_val = _band_stats(rows, width, height)
    ok = colors >= min_colors and max_val >= min_luma
    return ok, f"{width}x{height} {size}B colors>={colors} max_rgb={max_val}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("check", choices=("pantheon-panel", "nonblank"))
    parser.add_argument("png", type=Path)
    args = parser.parse_args()
    if args.check == "pantheon-panel":
        ok, detail = check_pantheon_panel_png(args.png)
    else:
        ok, detail = check_nonblank_png(args.png)
    print(f"session_gate ({args.check}): {'PASS' if ok else 'FAIL'} ({detail})")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
