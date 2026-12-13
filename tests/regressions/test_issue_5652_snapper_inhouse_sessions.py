"""tunaOS#5652: Snapper in-house sessions — Pantheon panel, Niri virgl display, and branding.

1. Pantheon (`pantheon-desktop-session`): `io.elementary.wingpanel` runs, so
   process presence alone passed the gate in run 48433508870 even though its
   panel never painted (`wingpanel` loads `.so` indicators via GIO
   `application/x-sharedlib`, which needs `update-mime-database`, and GTK4
   needs `glycin-loaders` + `/etc/gtk-4.0` layouts plus `settings-daemon`
   waiting for `wayland-0`). `snapper/ci.sh boot` now fails when the top panel
   band in `session.png` is blank/uniform black.
2. Niri (`niri-desktop-session`): software EGL renderers are skipped on hosted
   runners, so `publish` hands the built image and gate disk to a `gpu` job on
   `tuna-iso-gpu` (main/schedule/dispatch only, never pull_request) that boots
   with virgl (`virtio-vga-gl`, `egl-headless`) and checks a `grim` screenshot.
3. In-house session branding: `snapper/ci.sh seed_overlay` runs local session
   snaps through `unasserted()` so `brand_snap()` installs wallpapers, accents,
   and logos generated from `tunaos.toml` into `xfce`, `cosmic`, `niri`,
   `tuna`, and `pantheon`.
"""
from __future__ import annotations

import importlib.util
import pathlib
import struct
import zlib

import pytest

yaml = pytest.importorskip("yaml")

ROOT = pathlib.Path(__file__).resolve().parents[2]
GATE_MOD = ROOT / "snapper" / "session_gate.py"
CI = ROOT / "snapper" / "ci.sh"
WORKFLOW = ROOT / ".github" / "workflows" / "build-snapper.yml"
PANTHEON_SNAP = ROOT / "snapper" / "snaps" / "pantheon-desktop-session"
NIRI_SNAP = ROOT / "snapper" / "snaps" / "niri-desktop-session"
TUNA_SNAP = ROOT / "snapper" / "snaps" / "tuna-desktop-session"
XFCE_SNAP = ROOT / "snapper" / "snaps" / "xfce-desktop-session"
REPORT = ROOT / "snapper" / "rootfs" / "usr" / "libexec" / "snapper-report"


def _load_gate():
    spec = importlib.util.spec_from_file_location("snapper_session_gate", GATE_MOD)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _write_png(path: pathlib.Path, width: int, height: int, row_fn) -> None:
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        raw.extend(row_fn(y))

    def chunk(kind: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(kind + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw))) + chunk(b"IEND", b"")
    path.write_bytes(data)


def test_pantheon_panel_gate_rejects_blank_top_and_accepts_painted_panel(tmp_path):
    gate = _load_gate()
    blank_top = tmp_path / "blank_top.png"
    _write_png(
        blank_top,
        64,
        48,
        lambda y: (b"\x00\x00\x00" * 64) if y < 36 else (b"\x20\x60\xb0" * 64),
    )
    ok, _detail = gate.check_pantheon_panel_png(blank_top)
    assert not ok, "pantheon panel gate must fail when the top 36px band is uniform black"

    painted_top = tmp_path / "painted_top.png"

    def panel_row(y: int) -> bytes:
        if y < 28:
            # Top bar background with clock/indicator highlights.
            return bytes((x * 4 % 256, 40 + y * 2, 120) for x in range(64))
            # unreachable
        return b"\x30\x50\x80" * 64

    def panel_rgb_row(y: int) -> bytes:
        if y < 28:
            return b"".join(bytes(((x * 7) & 0xFF, (40 + y * 3) & 0xFF, 180)) for x in range(64))
        return b"\x30\x50\x80" * 64

    _ = panel_row
    _write_png(painted_top, 64, 48, panel_rgb_row)
    ok2, _detail2 = gate.check_pantheon_panel_png(painted_top)
    assert ok2, "pantheon panel gate must accept a rendered top panel band"


def test_nonblank_check_rejects_sparse_or_two_color_console(tmp_path):
    gate = _load_gate()
    tiny = tmp_path / "tiny.png"
    _write_png(tiny, 16, 16, lambda _y: b"\xaa\xaa\xaa" * 16)
    ok_tiny, _ = gate.check_nonblank_png(tiny, min_bytes=20000)
    assert not ok_tiny

    # Even if forced past min_bytes=1, a 2-color console capture must fail.
    console = tmp_path / "console.png"
    _write_png(console, 64, 48, lambda y: (b"\x00\x00\x00" * 64) if y % 2 else (b"\xaa\xaa\xaa" * 64))
    ok_console, _ = gate.check_nonblank_png(console, min_bytes=1)
    assert not ok_console

    rich = tmp_path / "rich.png"
    _write_png(rich, 64, 48, lambda y: b"".join(bytes(((x * 9) & 0xFF, (y * 5) & 0xFF, 200)) for x in range(64)))
    ok_rich, _ = gate.check_nonblank_png(rich, min_bytes=1)
    assert ok_rich


def test_pantheon_snap_prepares_mime_cache_glycin_and_settings_daemon():
    recipe = (PANTHEON_SNAP / "snap" / "snapcraft.yaml").read_text(encoding="utf-8")
    doc = yaml.safe_load(recipe)
    assert "/usr/libexec/glycin-loaders" in doc["layout"]
    assert "/usr/share/backgrounds" in doc["layout"]
    assert "/etc/gtk-4.0" in doc["layout"]
    pantheon = doc["parts"]["pantheon"]
    assert "shared-mime-info" in pantheon["build-packages"]
    assert "glycin-loaders" in pantheon["stage-packages"]
    assert "update-mime-database usr/share/mime" in pantheon["override-prime"]

    launcher = (PANTHEON_SNAP / "scripts" / "run-session.sh").read_text(encoding="utf-8")
    assert "wayland-0" in launcher
    assert "io.elementary.settings-daemon" in launcher


def test_snapper_report_captures_inhouse_processes_without_truncating_panel():
    text = REPORT.read_text(encoding="utf-8")
    assert "wingpanel" in text
    assert "head -60" not in text


def test_niri_and_tuna_snaps_expose_branding_and_capture_paths():
    niri = yaml.safe_load((NIRI_SNAP / "snap" / "snapcraft.yaml").read_text(encoding="utf-8"))
    assert "/usr/share/niri" in niri["layout"]
    tools_pkgs = niri["parts"]["tools"]["stage-packages"]
    assert "grim" in tools_pkgs
    assert "fonts-font-awesome" in tools_pkgs
    niri_run = (NIRI_SNAP / "scripts" / "run-session.sh").read_text(encoding="utf-8")
    assert "branding.kdl" in niri_run

    tuna = yaml.safe_load((TUNA_SNAP / "snap" / "snapcraft.yaml").read_text(encoding="utf-8"))
    assert "/usr/share/backgrounds" in tuna["layout"]
    assert "/usr/libexec/glycin-loaders" in tuna["layout"]
    assert "gsettings-desktop-schemas" in tuna["parts"]["tuna"]["stage-packages"]
    assert "update-mime-database usr/share/mime" in tuna["parts"]["tuna"]["override-prime"]
    tuna_run = (TUNA_SNAP / "scripts" / "run-session.sh").read_text(encoding="utf-8")
    assert "gtk-4.0/gtk.css" in tuna_run

    xfce_run = (XFCE_SNAP / "scripts" / "run-session.sh").read_text(encoding="utf-8")
    assert "gtk-3.0/gtk.css" in xfce_run


def test_ci_brands_local_snaps_and_supports_virgl_gpu_gate():
    ci = CI.read_text(encoding="utf-8")
    assert 'snaps+=(--snap "$(unasserted "$LOCAL/${name}.snap")")' in ci
    assert "DISPLAY_CHECK=pantheon-panel" in ci
    assert "session_gate.py" in ci
    assert "gpu_desktops()" in ci
    assert "gpu_boot()" in ci
    assert "virtio-vga-gl" in ci
    assert "egl-headless,rendernode=/dev/dri/renderD128" in ci
    assert "software EGL renderers are skipped" in ci


def test_build_snapper_gpu_job_runs_virgl_only_off_pull_requests():
    doc = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    assert "gpu_desktops" in doc["jobs"]["resolve"]["outputs"]
    gpu = doc["jobs"]["gpu"]
    assert gpu["runs-on"] == "tuna-iso-gpu"
    assert "pull_request" in gpu["if"]
    assert "refs/heads/main" in gpu["if"]
    steps = "\n".join(s.get("run", "") for s in gpu["steps"])
    assert "/dev/dri/renderD128" in steps
    assert "gpu_boot" in steps
    assert "--privileged" not in WORKFLOW.read_text(encoding="utf-8")
