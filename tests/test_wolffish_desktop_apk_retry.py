"""tunaOS#5480: wolffish:tuna / tuna / linux-amd64 failed on one refused apk download.

Run 48302643711 (PR #5480) reached the desktop stage of Containerfile.wolfi on
all three build attempts and failed each one with:

    (1/1) Installing yq (4.54.3-r1)
    ERROR: yq-4.54.3-r1: Permission denied
    1 error; 731 MiB in 236 packages
    Error: ... exit status 1

No file permission is involved: apk.cgr.dev answers some package downloads
with HTTP 401/403, and apk-tools 2.14 reports that as EACCES. The Manifest job
already retries for this reason (tunaOS#2693, failure catalog 50). The
wolffish desktop path had two bare single-shot calls, `apk add --no-cache yq`
in Containerfile.wolfi and `apk add --no-cache "${_TD_PKGS[@]}"` in
install-desktop.sh, so one refused fetch failed the whole variant.

Both calls now go through a bounded retry (4 attempts, 5/10/15 s pauses), the
same shape as the Manifest job's apk_install.

Falsification: behavioural. The tests run each call's own shell function
under `sh -e` with a stub apk that refuses the first `add`. Remove the retry
(or its function) and the tests fail: with no apk_install the bare `apk add`
runs and exits at the first refusal.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

STUB_APK = """#!/bin/sh
state="$STUB_DIR/adds"
case "$1" in
  add)
    n=$(( $(cat "$state" 2>/dev/null || echo 0) + 1 ))
    echo "$n" > "$state"
    shift
    echo "$*" >> "$STUB_DIR/args"
    if [ "$n" -le "$REFUSALS" ]; then
      echo "ERROR: yq-4.54.3-r1: Permission denied" >&2
      echo "1 error; 731 MiB in 236 packages" >&2
      exit 2
    fi
    echo "OK: 732 MiB in 237 packages"
    exit 0 ;;
esac
exit 99
"""


def _desktop_install_fn() -> str:
    """The apk_install function from install-desktop.sh's apk path.

    Absent on a tree without the fix: falls back to the bare single-shot
    call it replaces, so the stub shows what the unfixed script does.
    """
    text = (ROOT / "build_scripts/desktop/install-desktop.sh").read_text(encoding="utf-8")
    if "\tapk_install() {\n" not in text:
        return "apk_install() { apk add --no-cache \"$@\"; }"
    start = text.index("\tapk_install() {")
    end = text.index("\n\t}\n", start) + len("\n\t}\n")
    return text[start:end]


def _containerfile_install_fn() -> str:
    """The apk_install function from the desktop RUN, continuations joined.

    Absent on a tree without the fix: falls back to the bare single-shot
    call it replaces.
    """
    text = (ROOT / "Containerfile.wolfi").read_text(encoding="utf-8")
    desktop = text[text.index("FROM base-no-de AS desktop"):]
    if "apk_install() {" not in desktop:
        return "apk_install() { \"$@\"; }"
    start = desktop.index("apk_install() {")
    end = desktop.index("; };", start) + len("; }")
    return desktop[start:end]


def _run(tmp_path: Path, function: str, call: str, refusals: int) -> tuple[subprocess.CompletedProcess, int, list[str]]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "apk").write_text(STUB_APK)
    (bindir / "apk").chmod(0o755)
    (bindir / "sleep").write_text("#!/bin/sh\nexit 0\n")
    (bindir / "sleep").chmod(0o755)
    env = dict(os.environ)
    env.update(
        PATH=f"{bindir}:{env['PATH']}",
        STUB_DIR=str(tmp_path),
        REFUSALS=str(refusals),
    )
    proc = subprocess.run(
        ["sh", "-e", "-c", function + "\n" + call],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    adds_file = tmp_path / "adds"
    adds = int(adds_file.read_text()) if adds_file.exists() else 0
    args_file = tmp_path / "args"
    args = args_file.read_text().splitlines() if args_file.exists() else []
    return proc, adds, args


def test_desktop_yq_install_retries_one_refused_download(tmp_path):
    proc, adds, args = _run(tmp_path, _containerfile_install_fn(), "apk_install apk add --no-cache yq", 1)
    assert proc.returncode == 0, (
        f"one refused download failed the desktop yq install "
        f"(exit {proc.returncode}):\n{proc.stdout}{proc.stderr}"
    )
    assert adds == 2, f"expected one retry after the refusal, saw {adds} apk add call(s)"
    assert args == ["--no-cache yq", "--no-cache yq"], args


def test_desktop_package_install_retries_one_refused_download(tmp_path):
    proc, adds, args = _run(
        tmp_path,
        _desktop_install_fn(),
        'apk_install gdm gnome-shell',
        1,
    )
    assert proc.returncode == 0, (
        f"one refused download failed the desktop package install "
        f"(exit {proc.returncode}):\n{proc.stdout}{proc.stderr}"
    )
    assert adds == 2, f"expected one retry after the refusal, saw {adds} apk add call(s)"
    assert args == ["--no-cache gdm gnome-shell", "--no-cache gdm gnome-shell"], args


def test_retries_are_bounded_and_persistent_refusal_fails(tmp_path):
    cases = (
        ("containerfile", _containerfile_install_fn(), "apk_install apk add --no-cache yq"),
        ("install-desktop", _desktop_install_fn(), "apk_install gdm gnome-shell"),
    )
    for name, function, call in cases:
        proc, adds, _ = _run(tmp_path / name, function, call, 100)
        assert proc.returncode != 0, "apk never succeeded, yet the install reported success"
        assert adds == 4, f"expected 4 bounded attempts, saw {adds}"
        assert "::error::" in proc.stdout + proc.stderr, "the final failure is not reported as an error"