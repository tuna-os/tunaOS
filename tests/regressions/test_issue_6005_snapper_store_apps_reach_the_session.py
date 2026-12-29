"""tunaOS#6005: an app from the store gets the display slots of the session.

On classic, snapd offers its own wayland and x11 slots. The session snap has
them too, so a store app had two candidates and snapd connected none. The app
then had no display and never opened. The snapd patch removes snapd's own two
slots; its unit test in the patch covers the connection itself.

With a display slot, the app still had no display (run 51158370060). KWin,
cosmic-comp and Niri make wayland-1 and Tuna made tuna-nested-<pid>, but the
app looks for wayland-0. On Xfce, AppArmor kept the keymap of labwc from it.

The tests hold: the patch turns off exactly these two implicit slots, and the
lifecycle gate tells an app that stays open from one that exits, and fails the
build for the latter after it stops the VM. The helper links wayland-0 to the
socket that the session makes, and the wlroots rule stays read-only.

Falsification: behavioural for the report, which runs the real function with
a stub SSH: accept any exit status and the "dead app" cases fail. Behavioural
for the helper, with real sockets: link a fixed wayland-0, accept every
wayland-* name or drop the marker, and the wayland-1 case fails. Structural for
the patch: drop either interface from it and
test_snapd_offers_no_display_slot_of_its_own fails.
"""

import os
import re
import socket
import subprocess
import tempfile
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CI = (ROOT / "snapper/ci.sh").read_text()
PATCH = (ROOT / "snapper/snapd/0003-session-snap-display-slots.patch").read_text()


def test_snapd_offers_no_display_slot_of_its_own():
    for name in ("wayland", "x11"):
        part = PATCH.split(f"+++ b/interfaces/builtin/{name}.go\n")[1].split("\ndiff --git ")[0]
        assert re.search(r"^-\s+implicitOnClassic:\s+true,$", part, re.MULTILINE | re.IGNORECASE)
        assert re.search(r"^\+\s+implicitOnClassic:\s+false,$", part, re.MULTILINE | re.IGNORECASE)


def test_the_greeter_snap_is_no_candidate_on_other_desktops():
    # snapd reads the file that seed_overlay writes: "<snap> <session type>".
    marker = "/usr/share/snapper/session"
    assert marker in PATCH and f'"$o{marker}"' in CI
    assert PATCH.count("return slotOfUserSession(slot)") == 2
    assert "TestStoreAppSkipsGreeterDisplay" in PATCH


def _run_report(tmp_path, status):
    function = re.search(r"^STORE_APP=.*?^\}$", CI, re.MULTILINE | re.DOTALL).group(0)
    script = f"""set -euo pipefail
EV={tmp_path}; DESKTOP=gnome
log() {{ :; }}
sshg() {{ echo store-app-exit={status}; }}
vm_stop() {{ echo vm_stop >>{tmp_path}/calls; }}
{function}
store_app_report
echo reached-the-end"""
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True)


def test_an_open_app_passes_the_gate(tmp_path):
    run = _run_report(tmp_path, 124)
    assert run.returncode == 0 and "reached-the-end" in run.stdout
    assert "::error::" not in run.stdout
    assert "stayed open" in (tmp_path / "facts.txt").read_text()
    assert not (tmp_path / "calls").exists()


@pytest.mark.parametrize("status", [0, 1, 137])
def test_a_dead_app_fails_the_gate_after_the_vm_stops(tmp_path, status):
    run = _run_report(tmp_path, status)
    assert run.returncode != 0 and "reached-the-end" not in run.stdout
    assert "::error::" in run.stdout and "::warning::" not in run.stdout
    assert "did not stay open" in (tmp_path / "facts.txt").read_text()
    assert (tmp_path / "calls").read_text() == "vm_stop\n"


def test_the_app_starts_after_the_session_made_its_socket():
    # Tuna had no socket 68 seconds after boot (run 52037877528): the app ran
    # before the compositor and ended with "Failed to open display".
    function = re.search(r"^STORE_APP=.*?^\}$", CI, re.MULTILINE | re.DOTALL).group(0)
    wait = function.index("seq 1 60")
    assert wait < function.index("-S \\$s") < function.index("snap run $STORE_APP")


HELPER = ROOT / "snapper/rootfs/usr/libexec/snapper-link-wayland"
MARKER = ".snapper-wayland.test"


def _socket(path):
    path.parent.mkdir(exist_ok=True)
    server = socket.socket(socket.AF_UNIX)
    server.bind(str(path))
    server.listen()
    return server


@pytest.fixture
def runtime():
    # Not tmp_path: a socket path has at most 108 characters.
    with tempfile.TemporaryDirectory(prefix="xdg") as directory:
        yield Path(directory)


def _run_helper(runtime, session):
    return subprocess.Popen(
        ["bash", str(HELPER), str(runtime), "x-session", str(session), str(runtime / MARKER)],
        stdout=subprocess.DEVNULL,
    )


@pytest.mark.parametrize("name", ["wayland-0", "wayland-1"])
def test_wayland_0_leads_to_the_socket_that_the_session_makes(runtime, name):
    # As the base's wrapper leaves it, with a socket from an earlier session.
    (runtime / "wayland-0").symlink_to("snap.x-session/wayland-0")
    old = _socket(runtime / "snap.x-session/wayland-7")
    os.utime(runtime / "snap.x-session/wayland-7", (1, 1))
    (runtime / MARKER).touch()
    helper = _run_helper(runtime, os.getpid())
    time.sleep(0.2)
    # Niri's second socket; snapd lets no app reach this name.
    other = _socket(runtime / "snap.x-session/wayland-0-restricted")
    server = _socket(runtime / f"snap.x-session/{name}")
    assert helper.wait(timeout=20) == 0
    for link in ("wayland-0", name):
        assert os.readlink(runtime / link) == f"snap.x-session/{name}"
        client = socket.socket(socket.AF_UNIX)
        client.connect(str(runtime / link))
        client.close()
    assert not (runtime / MARKER).exists()
    for item in (old, other, server):
        item.close()


def test_a_real_socket_stays(runtime):
    host = _socket(runtime / "wayland-0")
    (runtime / MARKER).touch()
    time.sleep(0.05)
    server = _socket(runtime / "snap.x-session/wayland-1")
    assert _run_helper(runtime, os.getpid()).wait(timeout=20) == 0
    assert not (runtime / "wayland-0").is_symlink()
    host.close()
    server.close()


def test_the_wait_ends_with_the_session(runtime):
    session = subprocess.Popen(["true"])
    session.wait()
    (runtime / MARKER).touch()
    assert _run_helper(runtime, session.pid).wait(timeout=20) == 0
    assert not (runtime / MARKER).exists()


def test_the_build_starts_the_helper_from_the_session_wrapper(tmp_path):
    wrapper = tmp_path / "wrapper.sh"
    wrapper.write_text(
        "#!/bin/bash\n"
        'ln -sf "snap.$snap_name/wayland-0" $XDG_RUNTIME_DIR/wayland-0\n'
        '\nexec "/snap/bin/$snap_cmd"\n'
    )
    bootcify = (ROOT / "snapper/bootcify.sh").read_text()
    step = re.search(r"^wrapper=.*?^tail -8 .*?$", bootcify, re.MULTILINE | re.DOTALL).group(0)
    step = re.sub(r"^wrapper=.*", f"wrapper={wrapper}", step)
    subprocess.run(["sh", "-eu", "-c", step], check=True, capture_output=True)
    lines = wrapper.read_text().splitlines()
    call = lines.index(
        '/usr/libexec/snapper-link-wayland "$XDG_RUNTIME_DIR" "$snap_name" "$$" "$wayland_marker" &'
    )
    assert lines[1].startswith("ln -sf ") and call < lines.index('exec "/snap/bin/$snap_cmd"')
    subprocess.run(["bash", "-n", str(wrapper)], check=True)
    # A base with another wrapper must stop the build, not lose the link.
    wrapper.write_text("#!/bin/bash\n")
    assert (
        subprocess.run(["sh", "-eu", "-c", step], check=False, capture_output=True).returncode != 0
    )


def test_tuna_names_its_socket_as_snapd_allows():
    script = (ROOT / "snapper/snaps/tuna-desktop-session/scripts/run-session.sh").read_text()
    assert re.search(r"^\s+tuna-session --socket wayland-\d+$", script, re.MULTILINE)


def test_an_app_may_only_read_the_shared_memory_of_wlroots():
    patch = (ROOT / "snapper/snapd/0004-wlroots-shared-memory.patch").read_text()
    rules = re.findall(r"^\+((?:owner )?/.*,)$", patch, re.MULTILINE)
    assert rules == ["owner /dev/shm/wlroots-?????? r,"]
