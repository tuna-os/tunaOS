"""tunaOS#5242: the desktop contract must work on a non-FHS base (NixOS).

On NixOS the image's /usr holds only what bootc needs; desktop files live in
the system profile. The shared require_* helpers must find a path through the
profile / XDG_DATA_DIRS / PATH, and must stay strict on an FHS image.

Falsification: behavioural -- runs the real helpers from
verify-desktop-experience.sh against a NixOS-shaped root (files only under the
profile). On the unfixed tree require_glob looks only at /usr and exits 1, so
test_profile_paths_satisfy_the_fhs_globs goes red.
"""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
CHECK = ROOT / "build_scripts/checks/verify-desktop-experience.sh"


def helpers():
    lines = CHECK.read_text().splitlines()
    begin = lines.index("# contract-helpers: begin")
    end = lines.index("# contract-helpers: end")
    return "\n".join(lines[begin + 1 : end])


def run(body, env):
    return subprocess.run(
        ["bash", "-c", helpers() + "\n" + body],
        capture_output=True, text=True, env={"PATH": "/usr/bin:/bin", **env},
    )


def make_sw(tmp_path):
    sw = tmp_path / "sw"
    (sw / "share/wayland-sessions").mkdir(parents=True)
    (sw / "share/wayland-sessions/gnome.desktop").write_text("")
    (sw / "libexec").mkdir()
    (sw / "libexec/gvfsd").write_text("")
    (sw / "libexec/gvfsd").chmod(0o755)
    return sw


def test_profile_paths_satisfy_the_fhs_globs(tmp_path):
    sw = make_sw(tmp_path)
    r = run(
        "require_glob '/usr/share/wayland-sessions/*gnome*.desktop'\n"
        "require_any_executable /usr/libexec/gvfsd /usr/lib/gvfsd\n",
        {"TUNAOS_NONFHS_SW": str(sw)},
    )
    assert r.returncode == 0, r.stderr


def test_missing_path_still_fails_on_non_fhs(tmp_path):
    sw = make_sw(tmp_path)
    r = run("require_glob '/usr/share/wayland-sessions/*plasma*.desktop'",
            {"TUNAOS_NONFHS_SW": str(sw)})
    assert r.returncode != 0


def test_fhs_image_gets_no_fallback(tmp_path):
    make_sw(tmp_path)
    r = run("require_glob '/usr/share/wayland-sessions/*gnome*.desktop'",
            {"TUNAOS_NONFHS_SW": str(tmp_path / "absent")})
    assert r.returncode != 0
