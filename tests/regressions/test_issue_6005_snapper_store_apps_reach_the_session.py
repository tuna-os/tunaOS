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
build for the latter after it stops the VM. A store that does not install the
app, or an SSH link that returns nothing, is a warning: no app ran. The helper links wayland-0 to the
socket that the session makes, and the wlroots rule stays read-only.

Falsification: behavioural for the report, which runs the real function and its
remote script with stubs for snap, sudo and sleep and a runtime directory
where the socket appears late: accept any exit status and the "dead app" cases
fail; drop the retry, the `sleep`, the `break` or the wait and the install and
socket cases fail; list the sockets before the wait and the log case fails. Behavioural
for the helper, with real sockets: link a fixed wayland-0, accept every
wayland-* name or drop the marker, and the wayland-1 case fails. Structural for
the patch: drop either interface from it and
test_snapd_offers_no_display_slot_of_its_own fails.
"""

import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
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


STUBS = {
    "sudo": 'exec "$@"',
    "timeout": 'shift; exec "$@"',
    "journalctl": "exit 0",
    # The report waits in 2-second steps; the test waits in 0.05-second steps.
    "sleep": 'exec "$REAL_SLEEP" 0.05',
    "snap": """case "$1" in
install)
	n=$(($(cat "$STUB_DIR/installs" 2>/dev/null || echo 0) + 1)); echo $n >"$STUB_DIR/installs"
	[ "$n" -le "$STUB_INSTALL_FAILS" ] && { echo "error: cannot reach the store"; exit 1; }
	echo "gnome-calculator installed" ;;
run)
	echo "${WAYLAND_DISPLAY-unset}" >"$STUB_DIR/display"
	exit "$STUB_APP_EXIT" ;;
esac""",
}


def _run_report(tmp_path, app=124, install_fails=0, socket_after=None, ssh_works=True):
    """Run the real store_app_report. sshg runs the remote script here, with
    stubs for sudo, snap, timeout, sleep and journalctl, and a runtime
    directory of its own where a Wayland socket appears after socket_after
    seconds."""
    function = re.search(r"^STORE_APP=.*?^\}$", CI, re.MULTILINE | re.DOTALL).group(0)
    # Not tmp_path: a socket path has at most 108 characters.
    runtime = tempfile.mkdtemp(prefix="xdg")
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    for name, body in STUBS.items():
        (stubs / name).write_text(f"#!/bin/bash\n{body}\n")
        (stubs / name).chmod(0o755)
    remote = "/run/user/\\$(id -u)"
    assert function.count(remote) == 1 and function.count("/tmp/") >= 1
    function = function.replace("/tmp/", f"{tmp_path}/").replace(remote, runtime)
    sshg = 'bash -c "$1"' if ssh_works else "return 255"
    script = f"""set -euo pipefail
EV={tmp_path}; DESKTOP=gnome
log() {{ :; }}
sshg() {{ {sshg}; }}
vm_stop() {{ echo vm_stop >>{tmp_path}/calls; }}
{function}
store_app_report
echo reached-the-end"""
    env = {
        **os.environ,
        "PATH": f"{stubs}:{os.environ['PATH']}",
        "REAL_SLEEP": shutil.which("sleep"),
        "STUB_DIR": str(tmp_path),
        "STUB_APP_EXIT": str(app),
        "STUB_INSTALL_FAILS": str(install_fails),
    }
    env.pop("WAYLAND_DISPLAY", None)
    server = []
    timer = None
    if socket_after is not None:

        def make_socket():
            server.append(_socket(Path(runtime) / "wayland-1"))

        timer = threading.Timer(socket_after, make_socket)
        timer.start()
    try:
        run = subprocess.run(
            ["bash", "-c", script], check=False, capture_output=True, text=True, env=env, timeout=60
        )
    finally:
        if timer:
            timer.join()
        for item in server:
            item.close()
        shutil.rmtree(runtime, ignore_errors=True)
    return run


def _facts(tmp_path):
    return (tmp_path / "facts.txt").read_text()


def test_an_open_app_passes_the_gate(tmp_path):
    run = _run_report(tmp_path, 124, socket_after=0)
    assert run.returncode == 0 and "reached-the-end" in run.stdout
    assert "::error::" not in run.stdout and "::warning::" not in run.stdout
    assert "stayed open" in _facts(tmp_path)
    assert not (tmp_path / "calls").exists()


@pytest.mark.parametrize("status", [0, 1, 137])
def test_a_dead_app_fails_the_gate_after_the_vm_stops(tmp_path, status):
    run = _run_report(tmp_path, status, socket_after=0)
    assert run.returncode != 0 and "reached-the-end" not in run.stdout
    assert "::error::" in run.stdout and "::warning::" not in run.stdout
    assert "did not stay open" in _facts(tmp_path)
    assert (tmp_path / "calls").read_text() == "vm_stop\n"


def test_a_store_that_never_installs_the_app_is_a_warning(tmp_path):
    # snap run never starts; its exit is not the app's. Three tries, then give up.
    run = _run_report(tmp_path, 1, install_fails=99, socket_after=0)
    assert run.returncode == 0 and "reached-the-end" in run.stdout
    assert "::warning::" in run.stdout and "::error::" not in run.stdout
    assert "store-install-exit=1" in (tmp_path / "store-app.log").read_text()
    assert "store-app-exit" not in (tmp_path / "store-app.log").read_text()
    assert (tmp_path / "installs").read_text().strip() == "3"
    assert not (tmp_path / "display").exists()
    assert "did not run" in _facts(tmp_path)
    assert not (tmp_path / "calls").exists()


def test_a_store_hiccup_is_retried(tmp_path):
    run = _run_report(tmp_path, 124, install_fails=2, socket_after=0)
    assert run.returncode == 0 and "::error::" not in run.stdout
    assert (tmp_path / "installs").read_text().strip() == "3"
    assert "stayed open" in _facts(tmp_path)


def test_no_result_over_ssh_is_a_warning(tmp_path):
    run = _run_report(tmp_path, 1, ssh_works=False)
    assert run.returncode == 0 and "::warning::" in run.stdout and "::error::" not in run.stdout
    assert not (tmp_path / "calls").exists()


def test_the_app_starts_after_the_session_made_its_socket(tmp_path):
    # Tuna had no socket 68 seconds after boot (run 52037877528): the app ran
    # before the compositor and ended with "Failed to open display".
    run = _run_report(tmp_path, 124, socket_after=0.4)
    assert run.returncode == 0
    assert (tmp_path / "display").read_text().strip() == "wayland-1"
    log = (tmp_path / "store-app.log").read_text()
    # The listing comes after the wait and shows the socket the wait found.
    section = log.split("--- sockets, ")[1].split("--- app")[0]
    waited = re.match(r"wayland-1 after (\d+)s\n", section)
    # The wait ends when the socket is there, not after the 120 seconds.
    assert waited and 0 < int(waited.group(1)) < 120, section
    assert "wayland-1" in section.split("\n", 1)[1]
    assert "WAYLAND_DISPLAY=wayland-1" in log


def test_a_session_without_a_socket_is_reported_after_the_full_wait(tmp_path):
    run = _run_report(tmp_path, 1)
    assert run.returncode != 0 and "::error::" in run.stdout
    log = (tmp_path / "store-app.log").read_text()
    assert "--- sockets, no socket after 120s\n" in log
    assert (tmp_path / "display").read_text().strip() == "unset"
    assert "WAYLAND_DISPLAY=unset" in log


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


def test_tuna_session_keeps_xdg_directories_private_across_reboots(tmp_path):
    """Under Ubuntu's default umask 0002, boot 1 created $XDG_CACHE_HOME/tuna
    with mode 0775, and tuna-compositor's user_upgrade::prepare() rejected any
    directory with (st_mode & 0o022) != 0 on boot 2+."""
    import stat

    script = ROOT / "snapper/snaps/tuna-desktop-session/scripts/run-session.sh"
    snap_dir = tmp_path / "snap"
    (snap_dir / "usr/share/tuna-desktop-session").mkdir(parents=True)
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    (stubs / "dbus-run-session").write_text(
        "#!/bin/sh\n"
        'mkdir -p "$XDG_CACHE_HOME/tuna/wallpaper" "$XDG_CONFIG_HOME/tuna" "$XDG_STATE_HOME/tuna-shell"\n'
    )
    (stubs / "dbus-run-session").chmod(0o755)
    common = tmp_path / "common"
    stale_cache = common / ".cache/tuna"
    stale_cache.mkdir(parents=True)
    stale_cache.chmod(0o775)
    env = {
        **os.environ,
        "PATH": f"{stubs}:{os.environ['PATH']}",
        "SNAP": str(snap_dir),
        "SNAP_REVISION": "x1",
        "XDG_CONFIG_HOME": str(common / ".config"),
        "XDG_CACHE_HOME": str(common / ".cache"),
        "XDG_DATA_HOME": str(common / ".local/share"),
        "XDG_STATE_HOME": str(common / ".local/state"),
        "XDG_RUNTIME_DIR": str(tmp_path / "runtime"),
    }
    run = subprocess.run(
        ["sh", "-c", f'umask 0002 && exec sh "{script}"'],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )
    assert run.returncode == 0, run.stderr
    for path in (
        common / ".config",
        common / ".cache",
        common / ".local/share",
        common / ".local/state",
        common / ".config/tuna",
        common / ".cache/tuna",
        common / ".cache/tuna/wallpaper",
        common / ".local/state/tuna-shell",
    ):
        assert path.is_dir(), f"missing {path}"
        assert (stat.S_IMODE(path.stat().st_mode) & 0o022) == 0, (
            f"{path} has mode {oct(stat.S_IMODE(path.stat().st_mode))}"
        )


def test_an_app_may_only_read_the_shared_memory_of_wlroots():
    patch = (ROOT / "snapper/snapd/0004-wlroots-shared-memory.patch").read_text()
    rules = re.findall(r"^\+((?:owner )?/.*,)$", patch, re.MULTILINE)
    assert rules == ["owner /dev/shm/wlroots-?????? r,"]
