#!/usr/bin/env python3
"""End-to-end run of one installer medium cell (tunaOS#4910).

Builds nothing: CI builds the medium per cell first by calling
installer-medium/build-medium.sh. This script boots the exact bytes twice
(CD-ROM with `media=cdrom`, and USB disk), runs the 7 stages with
screenshots, and writes JSON evidence. Offline by default (SLIRP
restrict=on proves the install needs no network, tunaOS#4903).

Usage:
    run_e2e.py --cell tromso:kde --medium OUT.ISO --work DIR [--dry-run]
    run_e2e.py --list-stages

--dry-run prints every step and touches nothing: no QEMU, no network, no
disk. Unit tests and local runs use it; CI runs the real boots.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import evidence_checks
import ocr_fallback
import proposed_hostname
from atspi_match import PRESS_ROLES, RECOVERY_KEY_RE, qualify  # noqa: F401  (PRESS_ROLES, qualify: kept for callers)
from driver import Driver, DriverError
from guest_checks import (  # noqa: F401  (names re-exported for callers and tests)
    ACCOUNT_PROBE,
    ASK_FOR_ACCOUNT,
    RESTART_INSTALLER,
    AS_USER,
    BLANK_SHARE,
    COSMIC_FLAVORS,
    DAEMON_SECTIONS,
    DESKTOP_DIAG,
    DESKTOP_DIAG_TIMEOUT,
    DESKTOP_MIN_COLORS,
    DISK_KMSG,
    DISK_PROMPT_WORDS,
    DISPLAY_MANAGER_USERS,
    DOCK_BAND_TOP,
    E2E_PASSWORD,
    E2E_USER,
    EMERGENCY_COMMANDS,
    ENABLE_A11Y,
    ESCAPE_DESKTOPS,
    FIRST_RUN_PROCESSES,
    FLATPAK_STATE,
    GREETER_CARD,
    GREETER_PAINT,
    GREETER_POLL,
    GREETER_PROBE,
    GREETER_TIMEOUT,
    GUEST_WL_PASTE,
    GUEST_WL_PASTE_FIND,
    GUEST_WL_PASTE_INSTALL,
    INSTALLED_PROBE,
    JOURNAL_NOISE,
    LIGHTDM_SEAT_SECTIONS,
    LOCALE_STATE,
    LOGIN_DIAGNOSTICS,
    LOGIN_SUMMARY,
    LOGIN_SUMMARY_FACTS,
    LOGIN_SUMMARY_JOURNAL,
    MAC_PROBE,
    MIGRATE_DIAGNOSTICS,
    MIGRATE_LIMIT,
    MIGRATE_PROBE,
    MIGRATE_SSH_LIMIT,
    MIN_DOCK_LAUNCHERS,
    PAGE_TIMEOUT,
    PANEL_ROWS,
    PANEL_SHARE,
    PANTHEON_GREETER_PROBE,
    PANTHEON_GREETER_REGION,
    QT_ATSPI_NOISE,
    REBOOT_PROBE_ATTEMPT_LIMIT,
    REBOOT_PROBE_ATTEMPTS,
    REBOOT_PROBE_END,
    REBOOT_PROBE_LIMIT,
    REBOOT_PROBE_PAUSE,
    RECOVERY_KEY_CHECK,
    disk_has_tpm_token,
    nothing_sealed_verdict,
    RUNTIME_DIR,
    SCREEN_H,
    SCREEN_W,
    SECTION_MARK,
    SEED_PROBE,
    SHELL_DIAGNOSTICS,
    SHELL_PROCESSES,
    SNAPPER_DIAG,
    SNAPPER_UNITS,
    SSH_TIMEOUT,
    STAMP_LOOKUP,
    STAMP_TIMEOUT,
    SWITCH_GREETER_TIMEOUT,
    TPM_ASKED,
    TPM_DIAGNOSTICS,
    TPM_GRACE,
    WIZARD_GRACE,
    WIZARD_USER,
    _icon,
    _panel,
    _runs,
    blank,
    cap_sections,
    cosmic_panel,
    count_greeter_cards_in_words,
    daemon_state_command,
    dock_icon_count,
    gdm_user_rank,
    greeter_asks_user_name,
    greeter_lists_users,
    greeter_on_seat,
    greeter_word,
    human_accounts,
    is_installed_system,
    is_pantheon_cell,
    last_section,
    lightdm_hides_users,
    live_kernel_args,
    login_screen,
    mac_state,
    migrate_problems,
    migrate_replies,
    missing_shell,
    ocr_install_ended,
    other_seat_sessions,
    pantheon_greeter_card_count,
    picture_words,
    process_names,
    reboot_probe,
    reboot_summary,
    recovery_key_opens_the_disk,
    seat0_users,
    seed_facts,
    seed_reboot_problems,
    short_hash,
    ssh_base,
    stats_devices,
    top_bar_clock,
    tpm_row,
    unlock_verdict,
    user_session,
    wizard_on_seat,
)
from qemu_cmd import (  # noqa: F401  (names re-exported for callers and tests)
    AAVMF_FILES,
    ARM64_HAS_NO_SECURE_BOOT_OR_VIRGL,
    EVENTS_QMP,
    OVMF_FILES,
    OVMF_RAM_VARS,
    RECORD_QMP,
    SECURE_BOOT_NEEDS_NO_VIRGL,
    build_netdev,
    build_qemu_cmd,
    firmware_args,
    kvm_args,
)
from qmp_client import QCODES, Qmp, _recv_exact, vnc_screendump  # noqa: F401  (names re-exported for callers and tests)
from qmp_input import abs_move, click_at  # noqa: F401  (abs_move: kept for callers)
from stage_walkers import (  # noqa: F401  (names re-exported for callers and tests)
    USER_PAGE_CELLS,
    A11Y_READ,
    ACCENT_BUTTON_WAIT,
    APP_FALLBACKS,
    CITY_KEYS,
    CITY_RE,
    DUMP_ERROR_LIMIT,
    E2E_CITY,
    ENTRY_ROLES,
    FIRST_BOOT_DIAGNOSTICS,
    GIS,
    GIS_LAST,
    GIS_NAMES,
    GIS_PROCESS,
    INSTALL_NAMES,
    LANGUAGE_PAGE_LOOKS,
    LANGUAGE_PAGE_PRESSES,
    LANGUAGE_PROBE,
    LIVE_MARKER,
    MIN_LANGUAGE_ROWS,
    NATIVE_APP_PREFIX,
    RUNE_APP_PREFIX,
    NATIVE_NAMES,
    POINTER_REST,
    RECOVERY_ACK_NAMES,
    RECOVERY_DONE_NAMES,
    ROW_ROLES,
    WALK_NAMES,
    a11y_result,
    acknowledge_recovery_key,
    add_language_page,
    clipboard_read,
    cosmic_language_page,
    disk_radio_by_label,
    dump_failure,
    enter_disk_passphrase,
    entry_value,
    initial_setup_command,
    installer_made_account,
    installer_windows,
    key_press,
    language_verdict,
    leave_overview,
    photograph_progress,
    pick_gdm_user,
    pick_greeter_user,
    pick_listed_user,
    press_screen_reader,
    resolve_app,
    same_page,
    screen_reader_box,
    session_app_command,
    setup_entry_value,
    setup_row,
    wait_for_accent_button,
    walk_install,
    walk_native,
    walk_to_disk,
    walk_to_language_page,
)
from stages import EL10_REBOOT_TODO, plan_for_cell, stage_ids
from tree_dump import (
    GUEST_DUMP_SOURCE,
    GUEST_PYTHON_ENV,  # noqa: F401  (kept for callers)
    parse_tree,
    ssh_dump_command,
    ssh_node_command,
    ssh_press_command,
    summarize,
)

# Tests load this file by path, with only the siblings they list in sys.modules.
sys.path.append(str(Path(__file__).resolve().parent))
import visual_receipt
from keyboard_lane import LAYOUTS, greeter_layout, layout_keys, live_keys, set_live_keyboard


# QEMU's own GL display (egl-headless + virglrenderer on the host) can break
# in the middle of a run: virglrenderer drops the GL context of a guest
# client ("context error reported 4 "quickshell" Illegal command buffer") and
# egl-headless logs "eglMakeCurrent failed: EGL_BAD_ACCESS". From then on the
# VNC frame stays as it was while the guest runs on. bonito:niri on hosted
# runners: every run with these lines froze at the end of stage 3 (46150465103,
# 46141841452, 46133385295), every run without them passed (46155011978,
# 46147193914, 46126460686). A fault of the host's display, not of the frontend.
HOST_DISPLAY_FAULTS = ("eglMakeCurrent failed", "context error reported")
# Seconds a VNC frame may stay the same before the harness asks the guest for
# its own picture: the panel clock of a live desktop changes every minute.
STALE_FRAME_AFTER = 90
# Per boot lane: where its pictures came from and what QEMU's display said
# (run_stages fills it, finish writes it). Never a stage verdict.
DISPLAY_RECORDS = {}
# The QEMU cache mode of the target disk of this run ("none" when the flag is
# unset), so two runs compare directly (tunaOS#5089). Set by main.
RUN_META = {"cell": "", "disk_cache": "none"}


class TimedStages(list):
    """The stage records of a lane, with the wall-clock seconds each took.

    A record's time is the span since the previous record (or since the lane
    began). `seconds` is keyed by the stage number as a string ("3" is the
    install); a stage that never produced a record has no key, never 0.
    """

    def __init__(self, clock=time.monotonic):
        super().__init__()
        self.clock = clock
        self.seconds = {}
        self._last = clock()

    def append(self, record):
        now = self.clock()
        ids = stage_ids()
        sid = record.get("id") if isinstance(record, dict) else None
        if sid in ids:
            key = str(ids.index(sid) + 1)
            self.seconds[key] = round(self.seconds.get(key, 0.0) + now - self._last, 1)
        self._last = now
        super().append(record)


def tee_lines(stream, path):
    """Copy a child's stderr to ours and to `path`, line by line, until it closes."""
    with Path(path).open("ab") as out:
        for line in iter(stream.readline, b""):
            sys.stderr.buffer.write(line)
            sys.stderr.buffer.flush()
            out.write(line)
            out.flush()


def host_display_fault(qemu_log):
    """The lines of QEMU's log that say its GL display broke; [] when none."""
    try:
        text = Path(qemu_log).read_text(errors="replace")
    except OSError:
        return []
    return [line for line in text.splitlines() if any(f in line for f in HOST_DISPLAY_FAULTS)]


# The picture the guest's compositor composes, over SSH as the live user:
# grim (wlr-screencopy) where the image has it, else niri's own screenshot
# action, whose file is read and deleted. PNG on stdout or nothing.
GUEST_PICTURE = (
    "export XDG_RUNTIME_DIR=/run/user/$(id -u); "
    "WAYLAND_DISPLAY=$(basename \"$(ls -d $XDG_RUNTIME_DIR/wayland-[0-9] 2>/dev/null | head -1)\"); "
    "export WAYLAND_DISPLAY; "
    "command -v grim >/dev/null && grim - 2>/dev/null && exit 0; "
    "NIRI_SOCKET=$(ls $XDG_RUNTIME_DIR/niri.*.sock 2>/dev/null | head -1); export NIRI_SOCKET; "
    "[ -n \"$NIRI_SOCKET\" ] || exit 1; "
    "niri msg action screenshot-screen --write-to-disk true >/dev/null 2>&1 || exit 1; sleep 2; "
    "f=$(find $HOME/Pictures -name '*.png' -newermt '30 seconds ago' -printf '%T@ %p\\n' 2>/dev/null "
    "| sort -n | tail -1 | cut -d' ' -f2-); "
    "[ -n \"$f\" ] || exit 1; cat \"$f\" && rm -f \"$f\""
)


# The open windows as JSON. Only niri has a command for it. The AT-SPI lanes
# read the focus instead (installer_windows); COSMIC has neither (tunaOS#5982).
NIRI_WINDOWS = (
    "export XDG_RUNTIME_DIR=/run/user/$(id -u); "
    "NIRI_SOCKET=$(ls $XDG_RUNTIME_DIR/niri.*.sock 2>/dev/null | head -1); export NIRI_SOCKET; "
    "[ -n \"$NIRI_SOCKET\" ] || exit 1; niri msg --json windows"
)


def niri_windows(args):
    """What `niri msg --json windows` prints in the live session; never raises."""
    try:
        _, out = ssh_run(args.ssh_port, args.ssh_key, NIRI_WINDOWS, timeout=60)
    except (subprocess.TimeoutExpired, OSError) as exc:
        return f"no answer: {exc}"
    return out


def guest_picture(args, png_path):
    """Save the guest's own picture of its screen to `png_path`; None when it has none."""
    try:
        proc = subprocess.run(
            [*ssh_base(args.ssh_port, args.ssh_key), "--", GUEST_PICTURE],
            capture_output=True, timeout=90, check=False,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        print(f"guest picture: {exc}", file=sys.stderr)
        return None
    if proc.returncode != 0 or not proc.stdout.startswith(b"\x89PNG"):
        return None
    Path(png_path).write_bytes(proc.stdout)
    return Path(png_path)


# The video size: the live sessions run at 1280x800, the firmware and the
# kernel console at less; smaller frames are scaled up and padded.
RECORD_SIZE = (1280, 800)
# Screens a recording keeps a timestamp for: the stage shots, by name.
RECORDERS = {}


def recorder_encoder(out, fps, size=RECORD_SIZE):
    """ffmpeg reading PPM frames on stdin at a fixed rate, writing an H.264 mp4."""
    w, h = size
    return [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "image2pipe", "-framerate", str(fps), "-c:v", "ppm", "-i", "-",
        "-vf",
        (
            f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,format=yuv420p"
        ),
        # A screen that does not move costs almost nothing at this rate; the
        # recording of a 30 minute run stays below 100 MB (Actions storage).
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "30", "-g", str(fps * 10),
        "-movflags", "+faststart", str(out),
    ]


class ScreenRecorder:
    """A continuous screen recording of one VM: --record-fps frames a second to an mp4.

    Opt-in (tunaOS install walkthrough video): the stages never read it. A
    thread takes QMP screendumps on the recorder's own monitor and feeds
    ffmpeg; a grab slower than the frame interval repeats the last frame, so
    recording time is wall-clock time. `mark` keeps the recording time of each
    stage shot in <name>.json, the index the video recipe cuts by.
    """

    def __init__(self, sock, out, fps, proc=None, grab=None, encoder=None):
        self.sock = Path(sock)
        self.out = Path(out)
        self.fps = fps
        self.proc = proc
        self.grab = grab or self._qmp_grab
        self.encoder = encoder or recorder_encoder
        self.marks = []
        self.frames = 0
        self.errors = 0
        self.started = None
        self._stop = threading.Event()
        self._held = threading.Event()
        self._thread = None
        self._ffmpeg = None

    def _qmp_grab(self):
        ppm = self.out.with_suffix(".grab.ppm")
        Qmp(self.sock).screendump(ppm, png=False)
        return ppm.read_bytes()

    def start(self):
        self.out.parent.mkdir(parents=True, exist_ok=True)
        self._ffmpeg = subprocess.Popen(self.encoder(self.out, self.fps), stdin=subprocess.PIPE)
        self.started = time.monotonic()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        return self

    def hold(self, held):
        """While held, take no screendump: the last frame repeats."""
        if held:
            self._held.set()
        else:
            self._held.clear()

    def mark(self, label):
        if self.started is not None:
            self.marks.append({"t": round(time.monotonic() - self.started, 2), "shot": label})

    def _write(self, frame):
        try:
            self._ffmpeg.stdin.write(frame)
            self.frames += 1
            return True
        except (BrokenPipeError, OSError, ValueError):
            return False

    def _loop(self):
        last = None
        interval = 1.0 / self.fps
        while not self._stop.is_set():
            if self.proc is not None and self.proc.poll() is not None:
                break
            try:
                frame = last if self._held.is_set() else self.grab()
            except (DriverError, OSError) as exc:
                self.errors += 1
                if self.errors in (1, 10, 100):
                    print(f"recorder: {exc}", file=sys.stderr)
                frame = last
            if frame is not None:
                last = frame
            if last is None:
                # QEMU has not opened the socket yet: no picture to repeat.
                self._stop.wait(interval)
                continue
            # Frames owed up to now: one new grab, then repeats of it.
            due = int((time.monotonic() - self.started) * self.fps) + 1
            while self.frames < due:
                if not self._write(last):
                    return
            nxt = self.started + self.frames * interval
            self._stop.wait(max(0.0, nxt - time.monotonic()))

    def stop(self):
        """End the recording; returns the mp4 path, or None when there is no video."""
        if self._thread is None:
            return None
        self._stop.set()
        self._thread.join(timeout=60)
        self._thread = None
        try:
            self._ffmpeg.stdin.close()
        except OSError:
            pass
        try:
            self._ffmpeg.wait(timeout=600)
        except subprocess.TimeoutExpired:
            self._ffmpeg.kill()
        self.out.with_suffix(".grab.ppm").unlink(missing_ok=True)
        index = {
            "video": self.out.name,
            "fps": self.fps,
            "frames": self.frames,
            "seconds": round(self.frames / self.fps, 2),
            "grab_errors": self.errors,
            "marks": self.marks,
        }
        self.out.with_suffix(".json").write_text(json.dumps(index, indent=2))
        if self.frames == 0 or not self.out.exists():
            return None
        return self.out


def record_mark(boot, label):
    """Note a stage shot in the running recording of that boot lane, if any."""
    rec = RECORDERS.get(boot)
    if rec is not None:
        rec.mark(label)


def to_png(ppm, png):
    """Convert a QMP screendump PPM to PNG; keep the PPM when no tool fits."""
    ppm = Path(ppm)
    png = Path(png)
    if png.exists() and not ppm.exists():
        return png  # the screendump was already a PNG
    for tool, args in (("ffmpeg", ["-y", "-loglevel", "error", "-i"]), ("convert", [])):
        if shutil.which(tool):
            try:
                subprocess.run([tool, *args, str(ppm), str(png)], check=True, timeout=120)
                ppm.unlink(missing_ok=True)
                return png
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                continue
    return ppm


# QEMU qcodes for the characters of a shell line typed on the guest console.
QCODE = {" ": "spc", "-": "minus", ".": "dot", "/": "slash", "=": "equal", ",": "comma"}


def qcodes(line):
    """The QEMU qcodes that type `line` on a US keyboard, then Enter."""
    out = []
    for ch in line:
        if ch.isascii() and (ch.islower() or ch.isdigit()):
            out.append(ch)
        elif ch in QCODE:
            out.append(QCODE[ch])
        else:
            raise ValueError(f"no qcode for {ch!r}")
    return [*out, "ret"]


# A live boot that stops in the initrd shows only "Failed to start
# initrd-switch-root.service" (gurnard:pantheon CD lane, run 45826234346): the
# medium's kernel command line sends nothing to the serial port. In dracut's
# emergency shell the harness types these lines and takes a picture of each.
EMERGENCY_LINES = (
    "systemctl status initrd-switch-root.service -l --no-pager",
    "journalctl -b -p 4 -n 45 --no-pager -o short-monotonic",
    # Where the root is: the command line, the loop devices of the disc, the
    # block devices, then what /sysroot holds and which unit should have filled it.
    "cat /proc/cmdline",
    "losetup -a",
    "lsblk -o name,fstype,size,mountpoint",
    "ls /sysroot /sysroot/usr",
    "journalctl -b --no-pager -o short-monotonic -u bootc-root-setup.service -u sysroot.mount -u medium-sr0 -n 30",
)


def at_emergency_shell(qmp, shots, boot):
    """True when the screen shows dracut's emergency mode.

    A guest that runs a live desktop but never answers SSH (brussels:xfce run
    45910882687) must not get these keys: they went into the installer's
    language search box.
    """
    ppm = shots / f"{boot}-0-boot-probe.ppm"
    try:
        qmp.screendump(ppm)
        text = ocr_fallback.ocr_text(to_png(ppm, ppm.with_suffix(".png")))
    except DriverError as exc:
        print(f"emergency probe: {exc}", file=sys.stderr)
        return False
    return "emergency" in text or "maintenance" in text


def emergency_status(qmp, shots, boot):
    """Enter dracut's emergency shell and photograph the cause of the failed boot.

    Returns False, having typed nothing, when the screen is not the emergency shell.
    """
    if not at_emergency_shell(qmp, shots, boot):
        return False
    qmp.send_keys("ret")
    time.sleep(3)
    for n, line in enumerate(EMERGENCY_LINES, 1):
        for key in qcodes("clear") + qcodes(line):
            qmp.send_keys(key)
        time.sleep(4)
        ppm = shots / f"{boot}-0-boot-failed-{n}.ppm"
        qmp.screendump(ppm)
        to_png(ppm, ppm.with_suffix(".png"))
    return True


# The arm64 lane runs under TCG. arm64-boot-probe.sh allows the same 2400 s
# for a login prompt there.
ARM64_SSH_TIMEOUT = 2400
ARM64_STAMP_TIMEOUT = 1800


def ssh_access_args(public_key, arch="amd64"):
    """QEMU arguments that give the harness SSH access, with no change to the medium.

    The medium ships no key and its images ship sshd disabled, so the first
    real run could not reach the guest ("guest sshd never answered"). systemd
    reads system credentials from SMBIOS type 11 strings in a VM:
    `tmpfiles.extra` writes one key file that sshd reads for every account,
    and `systemd.unit-dropin.multi-user.target` (systemd 256) starts sshd.
    On systemd 255 (Ubuntu 24.04) that credential does nothing; there the
    medium's medium-e2e-ssh.service starts sshd when the
    `ssh.ephemeral-authorized_keys-all` credential is present.
    The same VM boots the installed system later, so stages 5 to 7 get the
    same access. The medium bytes stay the bytes under test.
    """
    key = public_key.strip()
    if not key or "\n" in key:
        raise DriverError("the SSH public key must be one line")
    tmpfiles = (
        f"f+ /etc/ssh/installer-e2e_authorized_keys 0644 root root - {key}\n"
        "f+ /etc/ssh/sshd_config.d/00-installer-e2e.conf 0600 root root - "
        "AuthorizedKeysFile /etc/ssh/installer-e2e_authorized_keys .ssh/authorized_keys\n"
        # sshd keeps the FIRST value of an option. Brussels (freedesktop-sdk)
        # sets `AuthorizedKeysFile .ssh/authorized_keys` in sshd_config BEFORE
        # its `Include /etc/ssh/sshd_config.d/*.conf`, so the line above never
        # wins there ("Permission denied (publickey...)", brussels:xfce run
        # 45918942685). The main file sets no AuthorizedKeysCommand, and these
        # drop-ins sort before 20-systemd-userdb.conf, so this one is taken.
        "f+ /etc/ssh/sshd_config.d/02-installer-e2e.conf 0600 root root - "
        "AuthorizedKeysCommand /usr/bin/cat /etc/ssh/installer-e2e_authorized_keys\n"
        "f+ /etc/ssh/sshd_config.d/03-installer-e2e.conf 0600 root root - AuthorizedKeysCommandUser root\n"
    )
    if arch == "arm64":
        # The serial port of `virt` is ttyAMA0; the harness writes the guest
        # journal to ttyS0.
        tmpfiles += "L+ /dev/ttyS0 - - - - /dev/ttyAMA0\n"
    # Debian and Ubuntu name the unit ssh.service; a missing unit is no error.
    dropin = "[Unit]\nWants=sshd.service ssh.service\n"
    out = []
    for name, text in (
        # The credential that Utah's harness uses: systemd 256 lets sshd
        # accept this key for every account, with no file in /etc. The two
        # below cover an image whose sshd has no userdb drop-in.
        ("ssh.ephemeral-authorized_keys-all", key + "\n"),
        ("tmpfiles.extra", tmpfiles),
        ("systemd.unit-dropin.multi-user.target", dropin),
    ):
        value = base64.b64encode(text.encode()).decode()
        out += ["-smbios", f"type=11,value=io.systemd.credential.binary:{name}={value}"]
    return out




def ssh_result(ssh_port, key_path, *remote, user="liveuser", timeout=120, stdin=None):
    """Run one command in the guest; return the CompletedProcess. STDIN is text for the command."""
    return subprocess.run(
        [*ssh_base(ssh_port, key_path, user), "--", *remote],
        input=stdin,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def ssh_run(ssh_port, key_path, *remote, user="liveuser", timeout=120, stdin=None):
    """Run one command in the guest; return (rc, stdout). STDIN is text for the command.

    `ssh_run.stderr` holds the stderr of the last call."""
    ssh_run.stderr = ""
    proc = ssh_result(ssh_port, key_path, *remote, user=user, timeout=timeout, stdin=stdin)
    ssh_run.stderr = proc.stderr or ""
    return proc.returncode, proc.stdout


def wait_ssh(ssh_port, key_path, timeout=SSH_TIMEOUT, vm=None, progress=None):
    """Wait until the guest sshd answers. Raises DriverError on timeout.

    A QEMU that has exited cannot answer: say so at once, not after the
    whole timeout."""
    deadline = time.monotonic() + timeout
    last = ""
    while time.monotonic() < deadline:
        if vm is not None and vm.poll() is not None:
            raise DriverError(f"QEMU exited with status {vm.returncode} before sshd answered")
        if progress is not None:
            progress()
        try:
            proc = subprocess.run(
                [*ssh_base(ssh_port, key_path), "--", "true"],
                capture_output=True, text=True, timeout=30, check=False,
            )
        except subprocess.TimeoutExpired:
            last = "ssh did not end in 30 s"
            continue
        if proc.returncode == 0:
            return
        last = proc.stderr.strip()[-300:]
        time.sleep(5)
    # The live account can be missing while root answers: say why.
    try:
        rc, state = ssh_run(
            ssh_port,
            key_path,
            "id liveuser; systemctl status --no-pager medium-live-setup display-manager | tail -60; "
            "systemctl --failed --no-legend; journalctl -b -p warning --no-pager | tail -60",
            user="root",
            timeout=60,
        )
    except subprocess.TimeoutExpired:
        rc, state = 1, "no answer for root either"
    raise DriverError(f"guest sshd never answered; ssh: {last}; root: {rc}: {state[-6000:]}")


SECURE_BOOT_VAR = "/sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c"

# The SecureBoot value of each lane, read in the guest: boot -> {"live", "installed"}.
SECURE_BOOT_RECORDS = {}


def secure_boot_state(args):
    """The SecureBoot EFI variable as the running guest reads it.

    The flag and the firmware file prove nothing by themselves. efivarfs puts
    four attribute bytes before the data, and the data is one byte: 1 is on.
    Returns `{"enabled": bool, "value": int or None}`, with the reason in
    `error` when the variable cannot be read. Never raises.
    """
    try:
        rc, out = ssh_run(
            args.ssh_port, args.ssh_key, f"od -An -v -tu1 {SECURE_BOOT_VAR} 2>&1", user="root", timeout=60
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        return {"enabled": False, "value": None, "error": f"no answer: {exc}"}
    data = out.split()
    if rc != 0 or len(data) != 5 or not all(byte.isdigit() for byte in data):
        return {"enabled": False, "value": None, "error": f"SecureBoot variable not read (rc {rc}): {out.strip()[-300:]}"}
    value = int(data[-1])
    return {"enabled": value == 1, "value": value}


def secure_boot_fault(args, boot, phase):
    """Why this phase does not run with Secure Boot on; None when it does or the lane does not ask."""
    if not getattr(args, "secure_boot", False):
        return None
    state = secure_boot_state(args)
    SECURE_BOOT_RECORDS.setdefault(boot, {})[phase] = state
    print(f"secure boot: {boot} {phase}: {json.dumps(state)}", file=sys.stderr)
    if phase == "installed":
        chain = SECURE_BOOT_RECORDS[boot]["esp"] = esp_chain(args)
        print(f"secure boot: {boot} installed ESP: {json.dumps(chain)}", file=sys.stderr)
    if state["enabled"]:
        return None
    return f"--secure-boot, but the {phase} system does not run with Secure Boot on: " + (
        state.get("error") or f"SecureBoot is {state['value']}"
    )


# What the installed ESP starts (tunaOS#6597). Only shim has a .vendor_cert
# section, and only systemd-boot has the LoaderInfo text. The ESP can be an
# automount, so this reads its own read-only view of the FAT partition.
ESP_CHAIN = r"""
set -u
esp=$(lsblk -nrpo NAME,PARTTYPE | awk '$2=="c12a7328-f81f-11d2-ba4b-00a0c93ec93b"{print $1; exit}')
[ -n "$esp" ] || { echo "no ESP"; exit 1; }
sync
m=$(mktemp -d)
mount "$esp" "$m" || exit 1
trap 'umount "$m"' EXIT
find "$m/EFI" -type f -iname '*.efi' | sort | while read -r f; do
  kind=other
  if grep -aqF .vendor_cert "$f"; then kind=shim
  elif grep -aqF 'LoaderInfo: systemd-boot' "$f"; then kind=systemd-boot
  fi
  echo "file $kind $(sha256sum < "$f" | cut -d' ' -f1) ${f#"$m"/}"
done
efibootmgr -v 2>/dev/null | grep -E '^Boot(Current|Order|[0-9A-F]{4})' | sed 's/^/nvram /'
"""


def esp_chain(args):
    """The boot files and boot entries of the installed system. Never raises.

    Evidence only: it judges nothing. SecureBoot=1 in the installed system says
    that firmware accepted the chain; this says which files the chain has."""
    try:
        rc, out = ssh_run(args.ssh_port, args.ssh_key, ESP_CHAIN, user="root", timeout=60)
    except (subprocess.TimeoutExpired, OSError) as exc:
        return {"error": f"no answer: {exc}"}
    rows = [line.split(None, 3) for line in out.splitlines() if line.startswith("file ")]
    files = {row[3]: {"kind": row[1], "sha256": row[2]} for row in rows if len(row) == 4}
    nvram = [line[len("nvram "):] for line in out.splitlines() if line.startswith("nvram ")]
    if rc != 0 or not files:
        return {"error": f"the ESP was not read (rc {rc}): {out.strip()[-300:]}"}
    return {"files": files, "nvram": nvram}


def start_swtpm(work, name):
    """Start a software TPM2 with state under work; return its socket path."""
    if not shutil.which("swtpm"):
        raise DriverError("--tpm needs swtpm on PATH")
    state = Path(work) / "swtpm-state"
    state.mkdir(parents=True, exist_ok=True)
    sock = Path(work) / f"{name}-swtpm.sock"
    sock.unlink(missing_ok=True)
    log = Path(work) / f"{name}-swtpm.log"
    with log.open("w") as stream:
        proc = subprocess.Popen(
            [
                "swtpm",
                "socket",
                "--tpm2",
                "--tpmstate",
                f"dir={state}",
                "--ctrl",
                f"type=unixio,path={sock}",
            ],
            stdout=stream,
            stderr=subprocess.STDOUT,
        )
    for _ in range(50):
        if sock.exists() or proc.poll() is not None:
            break
        time.sleep(0.2)
    if not sock.exists():
        raise DriverError(f"swtpm never created its socket (exit {proc.poll()})")
    return proc, str(sock)


# Stage 7 runs `bootc switch` as a unit of its own in the guest and asks for
# its progress over short SSH calls (tunaOS#5390). One SSH call that waited
# for the whole switch got no answer for 2400 s on brussels:xfce (run
# 47129219542) and left no output: no line of bootc, no journal, no sign of
# whether the pull moved, the guest was starved or SSH died.
SWITCH_UNIT = "e2e-bootc-switch"
# bootc runs in a second unit that systemd starts directly (tunaOS#6532). On
# SELinux that puts it in install_t, as `sudo bootc` and uupd.service do, so it
# may write a label that the booted policy does not have. Under /bin/sh in a
# unit it stays unconfined_service_t and the kernel refuses that label.
SWITCH_BOOTC_UNIT = "bootc-e2e-switch"
SWITCH_LOG = "/var/log/e2e-bootc-switch.log"
SWITCH_RC = "/run/e2e-bootc-switch.rc"
SWITCH_BUDGET = 2400
SWITCH_POLL = 60
# The guest journal goes on to the serial port (the installed system has no
# serial console of its own), so serial-<boot>-installed.log keeps the last
# lines of the guest when SSH stops answering.
SERIAL_JOURNAL = (
    "systemctl is-active -q e2e-serial-journal || "
    "systemd-run --unit=e2e-serial-journal --quiet /bin/sh -c "
    "'exec journalctl -f -n 20 -o short-monotonic > /dev/ttyS0'"
)
# One line per poll: exit code (empty while bootc runs), boot id, bytes in
# on the network, size of the composefs repository, load and free memory,
# and the last line bootc wrote.
SWITCH_SAMPLE = (
    f"printf 'rc=%s boot=%s rx_MiB=%s repo_MiB=%s load=%s avail_MiB=%s last=%s\\n' "
    f'"$(cat {SWITCH_RC} 2>/dev/null)" "$(cut -c1-8 /proc/sys/kernel/random/boot_id)" '
    # /proc/net/dev pads short interface names with spaces ("    lo:") and
    # not long ones ("enp0s2:"): strip the padding before the split.
    "\"$(awk 'NR > 2 {sub(/^ +/, \"\"); split($0, f, /[: ]+/); if (f[1] != \"lo\") s += f[2]} "
    "END {print int(s / 1048576)}' /proc/net/dev)\" "
    '"$(du -sxm /sysroot/composefs 2>/dev/null | cut -f1)" "$(cut -d" " -f1-3 /proc/loadavg)" '
    "\"$(awk '/MemAvailable/ {print int($2 / 1024)}' /proc/meminfo)\" "
    f'"$(tail -n 1 {SWITCH_LOG} 2>/dev/null | sed \'s/\\x1b\\[[0-9;]*m//g\' | cut -c1-240)"'
)
SWITCH_DIAGNOSTICS = (
    f"echo '--- switch unit'; systemctl status {SWITCH_UNIT} --no-pager -l 2>&1 | head -n 20; "
    f"echo '--- switch output'; tail -n 80 {SWITCH_LOG} 2>&1; "
    "echo '--- bootc journal'; "
    f"journalctl -b --no-pager -o short-monotonic -u 'bootc*' -u {SWITCH_UNIT} 2>&1 | tail -n 120; "
    "echo '--- bootc processes'; for p in $(pgrep -x 'bootc|skopeo'); do "
    "echo \"pid $p: $(tr '\\0' ' ' < /proc/$p/cmdline)\"; grep -E '^(State|Threads|VmRSS)' /proc/$p/status; "
    "cat /proc/$p/wchan 2>/dev/null; echo; cat /proc/$p/stack 2>/dev/null | head -n 12; done; "
    "echo '--- top'; ps -eo pid,stat,etime,pcpu,rss,wchan:24,args --sort=-pcpu 2>&1 | head -n 20; "
    "echo '--- memory and pressure'; free -m; cat /proc/pressure/cpu /proc/pressure/io /proc/pressure/memory 2>&1; "
    "echo '--- disk'; df -h / /sysroot /var 2>&1; du -sxm /sysroot/composefs/* 2>&1 | tail -n 10; "
    "echo '--- kernel'; dmesg 2>&1 | grep -iE 'oom|blocked for more|hung_task|segfault|i/o error|ext4|erofs|overlay' | tail -n 30; "
    "echo '--- selinux'; getenforce 2>&1; ls -Z /usr/bin/bootc 2>&1; "
    "dmesg 2>&1 | grep -iE 'avc:|selinux' | tail -n 20; "
    "echo '--- network'; ip -br addr 2>&1; cat /proc/net/dev; "
    "command -v curl >/dev/null && timeout 30 curl -s -o /dev/null -w 'ghcr.io %{http_code} in %{time_total}s\\n' https://ghcr.io/v2/; "
    "echo '--- journal tail'; journalctl -b --no-pager -o short-monotonic -n 400 2>&1 "
    "| grep -vE 'audit|xfwl4::core::cursor' | tail -n 40; true"
)


def watched_bootc_switch(
    root, target, budget=SWITCH_BUDGET, poll=SWITCH_POLL, clock=time.monotonic, sleep=time.sleep, transport="",
):
    """Run `bootc switch [--transport TRANSPORT] TARGET` in the guest as a unit and follow it.

    root(command, timeout) runs a command as root over SSH and returns (rc,
    output); it returns (1, "no answer") when SSH times out. Returns a dict:
    rc (the exit code of bootc, or None when it did not end in BUDGET
    seconds), output (its last lines), samples (one line per poll, with the
    seconds since the start) and, when the switch did not succeed,
    diagnostics (the bootc journal, processes, memory, disk, kernel and
    network state of the guest)."""
    # The reference goes inside a quoted shell word: allow no quote in it.
    if not re.fullmatch(r"[\w./:@+-]+", target):
        raise DriverError(f"not an image reference: {target!r}")
    if transport and not re.fullmatch(r"[\w-]+", transport):
        raise DriverError(f"not a transport: {transport!r}")
    switch_args = f"--transport {transport} {target}" if transport else target
    start = (
        f"rm -f {SWITCH_RC} {SWITCH_LOG}; ({SERIAL_JOURNAL}) 2>&1; "
        f"systemd-run --unit={SWITCH_UNIT} --quiet "
        f"-p StandardOutput=append:{SWITCH_LOG} -p StandardError=append:{SWITCH_LOG} "
        # No "$" here: systemd expands variables in the command of a unit.
        # Only the echo goes to SWITCH_RC. A redirect after `fi` also took
        # the stdout of bootc ("Queued for next boot: ..."), so the file
        # never read as a bare number and the harness waited the whole
        # budget after a switch that had succeeded (tunaOS#5406).
        f"/bin/sh -c 'if systemd-run --unit={SWITCH_BOOTC_UNIT} --quiet --wait --pipe --collect "
        "--setenv=RUST_LOG=info --setenv=NO_COLOR=1 "
        f"bootc switch {switch_args}; then echo 0 > {SWITCH_RC}; else echo 1 > {SWITCH_RC}; fi'"
        " 2>&1"
    )
    result = {"rc": None, "output": "", "samples": []}
    begin = clock()
    rc, out = root(start, timeout=60)
    if rc != 0:
        result["output"] = f"the switch unit did not start: {out[-500:]}"
    else:
        while clock() - begin < budget:
            sleep(poll)
            code, line = root(SWITCH_SAMPLE, timeout=60)
            elapsed = int(clock() - begin)
            line = line.strip() if code == 0 else "no answer"
            result["samples"].append(f"t={elapsed}s {line}")
            match = re.match(r"rc=(\d+) ", line)
            if match:
                result["rc"] = int(match.group(1))
                break
        _, tail = root(f"tail -n 20 {SWITCH_LOG}", timeout=60)
        result["output"] = tail
    if result["rc"] != 0:
        _, diagnostics = root(SWITCH_DIAGNOSTICS, timeout=180)
        result["diagnostics"] = diagnostics
    return result


def root_shell(args):
    """root(command, timeout) in the guest over SSH: (rc, output), or (1, "no answer") on a timeout.

    `root.stderr` holds the stderr of the last call ("" after a timeout): ssh
    exits 255 with empty stdout for a refusal, a wrong key and a reset alike,
    and only stderr tells them apart."""

    def root(command, timeout=120):
        root.stderr = ""
        try:
            result = ssh_run(args.ssh_port, args.ssh_key, command, user="root", timeout=timeout)
        except subprocess.TimeoutExpired:
            return 1, "no answer"
        root.stderr = getattr(ssh_run, "stderr", "")
        return result

    root.stderr = ""
    return root


def reboot_to(root, unlock, record, want):
    """Restart the guest, wait for the new boot and check that it started WANT; raises DriverError."""
    _, before = root("cat /proc/sys/kernel/random/boot_id")
    root("systemctl reboot", timeout=30)
    deadline = time.monotonic() + 600
    last = "no attempt"
    while time.monotonic() < deadline:
        time.sleep(10)
        unlock()
        code, now = root("cat /proc/sys/kernel/random/boot_id", timeout=30)
        err = (getattr(root, "stderr", "") or "").strip()[-200:]
        last = f"rc={code} output={now.strip()[:200]!r} stderr={err!r}"
        if code == 0 and now.strip() and now != before:
            break
    else:
        # Run 53208474194: a greeter on screen and no boot id left the cause open.
        raise DriverError(f"the VM did not come back after the reboot; last ssh answer: {last}")
    now_status = root("bootc status --format=json")[1]
    got = bootc_digest(now_status)
    # The candidate is the digest of an image index; imageDigest is
    # the manifest of this architecture. The booted reference names
    # the index (run 45669552583).
    booted = (json.loads(now_status).get("status") or {}).get("booted") or {}
    ref = ((booted.get("image") or {}).get("image") or {}).get("image", "")
    record.setdefault("booted", []).append({"digest": got, "image": ref})
    if got != want and not ref.endswith("@" + want):
        raise DriverError(f"booted {got} ({ref}), expected {want}")


def switch_and_roll_back(args, root, status_json, baseline, record, unlock, after_boot):
    """`bootc switch` to args.candidate, restart, `bootc rollback`, restart (stage 7, seed-switch-rollback).

    STATUS_JSON is the `bootc status` of the running system and BASELINE its
    digest. The evidence goes into RECORD. unlock() runs while a boot is
    awaited. after_boot(name, system) runs after each boot of the right digest,
    and raises DriverError when that system is wrong. Any failure raises."""
    image = json.loads(status_json)["spec"]["image"]["image"]
    repo = image.split("@")[0]
    if ":" in repo.rsplit("/", 1)[-1]:
        repo = repo.rsplit(":", 1)[0]
    target = f"{repo}@{args.candidate}"
    record["candidate"] = target

    switch = watched_bootc_switch(root, target)
    record["switch-samples"] = switch["samples"]
    record["switch-output"] = switch["output"][-3000:]
    if "diagnostics" in switch:
        # The first sections (processes, wait channels) name a hang;
        # keep the head (run 47172222668 cut them off from the tail).
        record["switch-diagnostics"] = switch["diagnostics"][:16000]
    if switch["rc"] is None:
        raise DriverError(f"bootc switch did not end in {SWITCH_BUDGET} s; last sample: {switch['samples'][-1:] or 'none'}")
    if switch["rc"] != 0:
        raise DriverError(f"bootc switch failed: {switch['output'][-1500:]}")
    reboot_to(root, unlock, record, args.candidate)
    after_boot("switch", "candidate")
    rc, log = root("bootc rollback 2>&1", timeout=300)
    if rc != 0:
        raise DriverError(f"bootc rollback failed: {log[-1500:]}")
    reboot_to(root, unlock, record, baseline)
    after_boot("switch-rollback", "baseline")


def bootc_digest(status_json):
    """Booted image digest from `bootc status --format=json` output."""
    try:
        status = json.loads(status_json)
    except json.JSONDecodeError as exc:
        raise DriverError(f"bootc status is not JSON: {exc}") from exc
    # BootcHost has status.booted; a list of deployments is the older shape.
    booted = (status.get("status") or {}).get("booted")
    if booted is not None and booted.get("image"):
        booted = booted["image"]
    if booted is None:
        deployments = status.get("status", {}).get("deployments", [])
        booted = next((d for d in deployments if d.get("booted")), None)
        if booted is None:
            booted = deployments[0] if deployments else None
    if booted is None:
        raise DriverError("bootc status lists no deployments")
    digest = booted.get("digest") or booted.get("imageDigest") or ""
    if not digest:
        raise DriverError("booted deployment carries no digest")
    return digest


def run_cell(args):
    """Boot both media, run the 7 stages, write evidence. Returns exit code."""
    work = Path(args.work)
    shots = work / "screenshots"
    evidence = work / "evidence"
    if args.dry_run:
        print(f"e2e {args.cell}: medium {args.medium} work {args.work}")
        print(f"build: installer-medium/build-medium.sh {args.cell} {args.medium}")
        for boot in ["cdrom", "usb"] if args.boot == "both" else [args.boot]:
            net = "offline=1" if args.offline else "offline=0"
            frontend = "ocr-fallback" if args.no_atspi else "atspi"
            display = "virgl" if args.virgl else "vga"
            secure_boot = "on" if getattr(args, "secure_boot", False) else "off"
            firmware = "AAVMF" if getattr(args, "arch", "amd64") == "arm64" else "OVMF"
            print(
                f"boot {boot}: qemu {firmware} swtpm={'on' if args.tpm else 'off'} {net} input={frontend} "
                f"display={display} secure-boot={secure_boot}"
            )
            migrate = getattr(args, "btrfs_migrate", False)
            for stage in plan_for_cell({"filesystem": args.filesystem}):
                if migrate and stage["id"] != "live-boot":
                    continue  # the lane ends after the migration probe
                print(f"  stage {stage['id']}: {stage['title']}")
                for check in stage["checks"]:
                    print(f"    check: {check}")
                if stage["id"] == "live-boot" and getattr(args, "btrfs_seed", False):
                    print("  probe seed-sprout: the live root is a btrfs sprout that can migrate")
                if migrate:
                    who = "fishermand" if getattr(args, "fishermand_install", False) else "io.tunaos.Install.Migrate"
                    print(f"  probe seed-migrate: {who} moves the live root to the target disk")
                    print("  probe seed-reboot: the target disk starts without the medium and keeps the live file")
                    print("  probe seed-switch-rollback: bootc switch and bootc rollback keep the live file")
                    print("  probe seed-upgrade-rollback: bootc upgrade and bootc rollback keep the live file")
            print(f"  screenshots: {shots}/{boot}-*.png")
            if args.record_fps:
                print(
                    f"  recording: {work}/recordings/{boot}-live.mp4, "
                    f"{boot}-installed.mp4 at {args.record_fps} fps"
                )
        print(
            f"publish: chunk-publish.py {args.cell} {args.medium} "
            f"(by digest, after all stages pass)"
        )
        print("sign: cosign sign --keyless (workflow identity), attach receipt")
        print(
            f"lifecycle: baseline={args.baseline or 'unset'} candidate={args.candidate or 'unset'}"
        )
        return 0
        # Real run below. Needs KVM/QEMU/OVMF/swtpm: CI only, never local.
    work.mkdir(parents=True, exist_ok=True)
    shots.mkdir(parents=True, exist_ok=True)
    evidence.mkdir(parents=True, exist_ok=True)
    RUN_META["cell"] = args.cell
    RUN_META["disk_cache"] = getattr(args, "disk_cache", None) or "none"
    results = {
        "cell": args.cell,
        "boot": {},
        "offline": bool(args.offline),
        "disk_cache": RUN_META["disk_cache"],
        "secure_boot": bool(getattr(args, "secure_boot", False)),
    }
    boots = ["cdrom", "usb"] if args.boot == "both" else [args.boot]
    for boot in boots:
        # Every lane runs: the CD-ROM and USB paths fail for different
        # reasons, and one run must show both.
        results["boot"][boot] = run_boot(args, boot, shots, evidence)
        # Nothing reads a finished lane's target disk again: its screenshots
        # and evidence are already written. The installed system and the
        # stage 7 candidate fill it to tens of GB, and with it kept the USB
        # lane ran the hosted runner out of disk during its install
        # (brussels:xfce, run 47538228973: "Free space left: 0 MB").
        (work / f"target-{boot}.qcow2").unlink(missing_ok=True)
    (evidence / "results.json").write_text(json.dumps(results, indent=2))
    return 0 if all(v == 0 for v in results["boot"].values()) else 1


def run_boot(args, boot, shots, evidence):
    """One boot lane (cdrom or usb) through the 7 stages. Returns exit code."""
    work = Path(args.work)
    disk = work / f"target-{boot}.qcow2"
    if not disk.exists():
        # Larger than the medium: the installer copies the medium to the
        # target, and gnome-setup shows "No Usable Disks Detected" for a
        # 20 GB target under a 24 GB medium (run 45606046787). The file is
        # sparse.
        subprocess.run(
            ["qemu-img", "create", "-f", "qcow2", str(disk), args.target_size], check=True
        )
    swtpm_proc, tpm_sock = (None, None)
    vm = None
    # Opt-in: an args namespace built by hand (the tests) has no such field.
    record_fps = getattr(args, "record_fps", 0)
    arch = getattr(args, "arch", "amd64")
    seed_records = []
    try:
        if getattr(args, "vtpm", args.tpm):
            swtpm_proc, tpm_sock = start_swtpm(work, boot)
        vars_copy = work / f"ovmf-vars-{boot}.fd"
        shutil.copyfile(args.ovmf_vars, vars_copy)

        def start(source, log):
            cmd = build_qemu_cmd(
                args.medium,
                disk,
                work,
                args.ssh_port,
                source,
                args.ovmf_code,
                # Only the install must do without a network: `bootc switch`
                # fetches the candidate.
                offline=args.offline and source != "disk",
                tpm_sock=tpm_sock,
                virgl=args.virgl,
                disk_cache=getattr(args, "disk_cache", None),
                kvm=args.kvm,
                extra=ssh_access_args(Path(f"{args.ssh_key}.pub").read_text(), arch),
                arch=arch,
                ovmf_vars=vars_copy,
                serial=log,
                record=bool(record_fps),
                events=visual_receipt.wanted(getattr(args, "cell", None)),
                secure_boot=getattr(args, "secure_boot", False),
            )
            # QEMU's own messages (its GL display among them) go on to the
            # job log as before and into a file per boot, which the stages
            # read for host display faults.
            proc = subprocess.Popen(cmd, stderr=subprocess.PIPE)
            threading.Thread(
                target=tee_lines,
                args=(proc.stderr, work / log.replace("serial-", "qemu-", 1)),
                daemon=True,
            ).start()
            if record_fps:
                stop_recording(boot)
                name = "installed" if source == "disk" else "live"
                RECORDERS[boot] = ScreenRecorder(
                    work / RECORD_QMP,
                    work / "recordings" / f"{boot}-{name}.mp4",
                    record_fps,
                    proc=proc,
                ).start()
            return proc

        def restart_from_disk():
            """The same machine with the medium taken out: firmware variables, TPM and disk stay."""
            nonlocal vm, swtpm_proc, tpm_sock
            stop(vm, graceful=180)
            stop_recording(boot)
            if getattr(args, "vtpm", args.tpm):
                stop(swtpm_proc)
                swtpm_proc, tpm_sock = start_swtpm(work, boot)
            vm = start("disk", f"serial-{boot}-installed.log")

        vm = start(boot, f"serial-{boot}.log")
        time.sleep(10)
        # One screenshot a minute while the guest boots: the firmware, the
        # boot menu and a kernel that stops are visible on the screen only.
        seen = {"at": 0.0, "n": 0}

        def boot_progress():
            if time.monotonic() - seen["at"] < 60:
                return
            seen["at"] = time.monotonic()
            seen["n"] += 1
            try:
                ppm = shots / f"{boot}-0-boot-{seen['n']:02d}.ppm"
                Qmp(work / "qmp.sock").screendump(ppm)
                to_png(ppm, ppm.with_suffix(".png"))
            except (DriverError, OSError) as exc:
                print(f"boot screenshot: {exc}", file=sys.stderr)

        try:
            slow = {"timeout": ARM64_SSH_TIMEOUT} if arch == "arm64" else {}
            wait_ssh(args.ssh_port, args.ssh_key, vm=vm, progress=boot_progress, **slow)
        except DriverError:
            # Root can answer where the live account does not. No answer at all
            # adds no record: the live-boot failure already says so.
            if getattr(args, "btrfs_seed", False) and vm.poll() is None:
                record = seed_sprout_record(args)
                seed_records = [record] if "check-exit" in record else []
            raise
        return run_stages(args, boot, shots, evidence, restart_from_disk)
    except (DriverError, subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as exc:
        print(f"boot {boot} failed: {exc}", file=sys.stderr)
        # The screen is the only evidence of a boot that SSH never reached.
        try:
            ppm = shots / f"{boot}-0-boot-failed.ppm"
            Qmp(work / "qmp.sock").screendump(ppm)
            to_png(ppm, ppm.with_suffix(".png"))
            if vm is not None and vm.poll() is None:
                emergency_status(Qmp(work / "qmp.sock"), shots, boot)
        except (DriverError, OSError) as shot_exc:
            print(f"screenshot of the failed boot: {shot_exc}", file=sys.stderr)
        error = failed_boot_error(exc, work / f"serial-{boot}.log")
        return finish(evidence, boot, [{"id": "live-boot", "status": "fail", "error": error}, *seed_records], 1)
    finally:
        stop(vm)
        stop_recording(boot)
        stop(swtpm_proc)


def stop_recording(boot):
    """Finish the recording of a boot lane; a broken recording never fails a stage."""
    rec = RECORDERS.pop(boot, None)
    if rec is None:
        return
    try:
        out = rec.stop()
        print(f"recording {boot}: {out or 'no video'} ({rec.frames} frames)", file=sys.stderr)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"recording {boot}: {exc}", file=sys.stderr)


SERIAL_TAIL_LINES = 80
SERIAL_TAIL_CHARS = 12000
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def failed_boot_error(exc, serial_log):
    """The error of a boot that never reached stage 1, with what the guest said last.

    A guest that SSH never reached still writes to the serial port when the
    live entry has a console (the `live_kargs` input: console=ttyS0 and the
    journal forwarded to it). The last lines of that log are the first look
    at the cause, so the next owner does not need a diagnosis run
    (albacore:kde run 45931354890). No log, or an empty one (an entry with
    no console), changes nothing."""
    try:
        text = Path(serial_log).read_text(errors="replace")
    except OSError:
        return str(exc)
    lines = ANSI_RE.sub("", text).replace("\r", "").splitlines()
    lines = [line for line in lines if line.strip()][-SERIAL_TAIL_LINES:]
    if not lines:
        return str(exc)
    tail = "\n".join(lines)[-SERIAL_TAIL_CHARS:]
    return f"{exc}\n--- last {len(lines)} lines of {Path(serial_log).name} ---\n{tail}"


def stop(proc, graceful=0):
    """End a child process; with graceful, wait that long for it to end by itself."""
    if proc is None:
        return
    try:
        if graceful:
            proc.wait(timeout=graceful)
            return
    except subprocess.TimeoutExpired:
        pass
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=30)


def run_stages(args, boot, shots, evidence, restart_from_disk):
    """Stages 1-7 against the running VM. Returns exit code.

    An SSH command that outlives its timeout ends this lane with the stage it
    stopped in failed, never the harness: the other lane still runs (run
    46703632252 lost its USB lane to an uncaught TimeoutExpired).
    """
    stage_results = TimedStages()
    # The screen reader choice of the first page (tunaOS#5012): its own field,
    # never a stage verdict.
    a11y = {"status": "not run"}
    try:
        return _run_stages(args, boot, shots, evidence, restart_from_disk, stage_results, a11y)
    except subprocess.TimeoutExpired as exc:
        cmd = exc.cmd if isinstance(exc.cmd, str) else " ".join(map(str, exc.cmd or ()))
        print(f"boot {boot}: a guest command timed out: {cmd[-300:]}", file=sys.stderr)
        stalled = stalled_stage(stage_results)
        stage_results.append(
            {
                "id": stalled,
                "status": "fail",
                "error": f"a guest command over SSH did not end in {exc.timeout} s: {cmd[-300:]}",
            }
        )
        # Only a stalled live boot: a later stage has the record already.
        if stalled == "live-boot":
            add_seed_record(args, stage_results)
        return finish(evidence, boot, stage_results, a11y=a11y, code=1)


def stalled_stage(stage_results):
    """The id of the first stage with no result yet: where a lane stopped."""
    done = {r.get("id") for r in stage_results}
    return next((i for i in stage_ids() if i not in done), "switch-rollback")


def _run_stages(args, boot, shots, evidence, restart_from_disk, stage_results, a11y):
    qmp = Qmp(Path(args.work) / "qmp.sock")

    # What QEMU's display did, for the record (finish). Once QEMU's GL display
    # broke or its frame stopped changing, the guest's own picture is kept
    # once next to the VNC one. It does not replace it: with the host's GL
    # broken, niri's screenshot came out white too (run 46158455238), so the
    # guest's GPU is broken as well, not only the VNC copy.
    display = DISPLAY_RECORDS.setdefault(boot, {"source": "vnc"})
    if args.virgl:
        display["firmware"] = f"{OVMF_RAM_VARS}, variables in RAM"
    frame = {"digest": None, "since": time.monotonic()}

    def shot(name):
        ppm = shots / f"{boot}-{name}.ppm"
        record_mark(boot, name)
        try:
            qmp.screendump(ppm)
        except DriverError as exc:
            print(f"screenshot {name} failed: {exc}", file=sys.stderr)
            return None
        png = to_png(ppm, ppm.with_suffix(".png"))
        if not args.virgl or png is None or png.suffix != ".png":
            return png
        digest = hashlib.sha256(png.read_bytes()).hexdigest()
        if digest != frame["digest"]:
            frame.update(digest=digest, since=time.monotonic())
        stale = time.monotonic() - frame["since"] > STALE_FRAME_AFTER
        # The log of the VM that runs now (the live one, then the installed one).
        logs = sorted(shots.parent.glob(f"qemu-{boot}*.log"), key=lambda p: p.stat().st_mtime)
        faults = host_display_fault(logs[-1]) if logs else []
        if faults:
            display["host-display-fault"] = {"lines": len(faults), "first": faults[0][:200]}
        if stale:
            display["stale-vnc-frame"] = name
        if (faults or stale) and "guest-picture" not in display:
            own = guest_picture(args, png.with_name(f"{boot}-{name}-guest.png"))
            display["guest-picture"] = own.name if own else "none: the guest gave no picture"
        return png

    # Before the install: a lane without Secure Boot cannot prove the chain.
    fault = secure_boot_fault(args, boot, "live")
    if fault:
        shot("1-live-boot")
        stage_results.append({"id": "live-boot", "status": "fail", "error": fault})
        return finish(evidence, boot, stage_results, a11y=a11y, code=1)

    typed_at = [0.0]
    tpm_fallback = []

    def type_passphrase():
        if time.monotonic() - typed_at[0] < 45:
            return
        if type_disk_passphrase(
            qmp, shots / f"{boot}-unlock-probe.ppm", getattr(args, "keyboard", None), shot
        ):
            typed_at[0] = time.monotonic()
            shot(f"unlock-typed-{int(typed_at[0]) % 100000}")

    def unlock():
        """A no-TPM install asks for the disk passphrase at every boot."""
        if args.tpm:
            if not tpm_fallback:
                keys = getattr(args, "recovery_key_candidates", None) or [getattr(args, "recovery_key", None)]
                tpm_fallback.append(TpmFallback(keys, time.monotonic(), getattr(args, "keyboard", None)))
            if tpm_fallback[0].step(qmp, shots / f"{boot}-unlock-probe.ppm", time.monotonic()):
                shot(f"unlock-recovery-key-{tpm_fallback[0].typed}")
                # The TPM opened the first installed boot and not this one.
                # Both lanes of tromso:kde asked, and the CD-ROM lane passed
                # (run 50838111534, tunaOS#5927).
                if stage_results and stage_results[-1].get("id") == "switch-rollback":
                    stage_results[-1]["disk-passphrase-asked"] = True
            return
        type_passphrase()

    # The greeter restart of the visual receipt has its own fallback: a key
    # that it types must still be there for stage 7.
    receipt_tpm = []

    def receipt_unlock():
        """unlock() for that restart; True when a TPM lane asked for the passphrase."""
        if not args.tpm:
            type_passphrase()
            return False
        if not receipt_tpm:
            keys = getattr(args, "recovery_key_candidates", None) or [getattr(args, "recovery_key", None)]
            receipt_tpm.append(TpmFallback(keys, time.monotonic(), getattr(args, "keyboard", None)))
        if receipt_tpm[0].step(qmp, shots / f"{boot}-unlock-probe.ppm", time.monotonic()):
            shot(f"unlock-receipt-recovery-key-{receipt_tpm[0].typed}")
        return receipt_tpm[0].asked

    def receipt_typed():
        """Changes when either unlock path types: no splash frame after that."""
        return typed_at[0], receipt_tpm[0].typed if receipt_tpm else 0

    def splash_grab(number):
        ppm = shots / f"{boot}-6-visual-splash-{number:03d}.ppm"
        qmp.screendump(ppm)
        return to_png(ppm, ppm.with_suffix(".png"))

    # sshd answers before the session starts: wait for the stamp.
    deadline = time.monotonic() + getattr(args, "stamp_timeout", STAMP_TIMEOUT)
    while True:
        rc, stamp = ssh_run(
            args.ssh_port, args.ssh_key, STAMP_LOOKUP, timeout=60
        )
        if rc == 0 or time.monotonic() > deadline:
            break
        time.sleep(10)
    app = "installer"
    if rc == 0:
        for line in stamp.splitlines():
            if line.startswith("app_id="):
                app = line.split("=", 1)[1].strip() or app
    # Stage 1: live boot. SSH answered, so the medium booted; the stage
    # passes only when the frontend also wrote its readiness stamp.
    live = shot("1-live-boot")
    if rc != 0:
        _, session = ssh_run(
            args.ssh_port,
            args.ssh_key,
            LIVE_BOOT_DIAGNOSTICS,
            timeout=120,
        )
        stage_results.append(
            {
                "id": "live-boot",
                "status": "fail",
                "error": "no readiness stamp below $XDG_RUNTIME_DIR",
                "guest": session,
            }
        )
        add_seed_record(args, stage_results)
        return finish(evidence, boot, stage_results, a11y=a11y, code=1)
    # A stamp with nothing on the screen is no live boot: niri answers frame
    # callbacks with no renderer (runs 45637943733 and 45651256265, black).
    # COSMIC stamps before its window maps, so the check waits.
    for _ in range(6):
        if live is not None and not blank(live):
            break
        time.sleep(10)
        live = shot("1-live-boot")
    else:
        stage_results.append(
            {
                "id": "live-boot",
                "status": "fail",
                "error": "readiness stamp, but the screen shows no desktop (one color or only console text)",
                "app": app,
                "guest": daemon_state(args),
            }
        )
        add_seed_record(args, stage_results)
        return finish(evidence, boot, stage_results, a11y=a11y, code=1)
    live_record = {"id": "live-boot", "status": "pass", "app": app}
    if getattr(args, "keyboard", None):
        # Before the pages and before locale-at-start (tunaOS#5090).
        if not app.startswith((RUNE_APP_PREFIX, NATIVE_APP_PREFIX)) or not (
            args.installer_account or installer_made_account(app, args.cell)
        ):
            error = f"--keyboard handles only an installer on Rune that makes the account, not {app} on {args.cell}"
        else:
            error = set_live_keyboard(args, ssh_run, lambda: restart_installer(args, RESTART_INSTALLER))
        if error:
            live_record.update({"status": "fail", "error": error, "guest": daemon_state(args)})
            stage_results.append(live_record)
            add_seed_record(args, stage_results)
            return finish(evidence, boot, stage_results, a11y=a11y, code=1)
        live_record["keyboard-chosen"] = args.keyboard
        shot("1-live-boot-keyboard")
    # What the live session knows about language and keyboard (tunaOS#5064):
    # recorded before and after the pages, never a verdict.
    live_record["locale-at-start"] = locale_state(args, "liveuser")
    live_record["flatpak"] = flatpak_state(args)
    if RUN_META["cell"].endswith(":niri"):
        live_record["windows"] = niri_windows(args)
    stage_results.append(live_record)
    # Before the pages: an install changes the disks that the probe reads.
    add_seed_record(args, stage_results)
    if getattr(args, "btrfs_migrate", False):
        # The migration takes the target disk, so no installer stage can follow.
        sprout = next((r for r in stage_results if r.get("id") == "seed-sprout"), {})
        if sprout.get("status") == "pass":
            record = seed_migrate_record(args, sprout)
            shot("seed-migrate")
        else:
            record = {
                "id": "seed-migrate",
                "status": "fail",
                "error": "the live root is no sprout that can migrate (see seed-sprout): no disk was touched",
            }
        stage_results.append(record)
        if record["status"] == "pass":
            migrated = record
            # The guest script enrolled the disk in the TPM on a TPM lane only.
            disk_unlock = MigrateUnlock(args, qmp, shot, shots / f"{boot}-unlock-probe.ppm", type_passphrase)
            record = seed_reboot_record(args, boot, migrated, qmp, shot, restart_from_disk, disk_unlock)
            shot("seed-reboot")
            stage_results.append(record)
            if record["status"] == "pass":
                record = seed_switch_rollback_record(args, migrated, shot, disk_unlock)
                stage_results.append(record)
                if record["status"] == "pass":
                    record = seed_upgrade_rollback_record(args, migrated, shot, disk_unlock)
                    stage_results.append(record)
        # finish() makes a `todo` record a code of its own, as in stage 7.
        return finish(evidence, boot, stage_results, a11y=a11y, code=1 if record["status"] == "fail" else 0)
    if getattr(args, "installer_account", False):
        error = ask_for_account(args, app)
        if error:
            stage_results.append(
                {"id": "installer-pages", "status": "fail", "error": error, "guest": daemon_state(args)}
            )
            return finish(evidence, boot, stage_results, a11y=a11y, code=1)
        shot("2-asks-for-account")
    # Stages 2-4: installer pages, install, unlock. AT-SPI matchers by
    # default; QEMU keys plus OCR where the toolkit has no AT-SPI.
    if args.no_atspi and app.startswith((RUNE_APP_PREFIX, NATIVE_APP_PREFIX)):
        error = f"--no-atspi cannot drive {app}: its step counter has no page name to read; use --atspi"
        stage_results.append({"id": "installer-pages", "status": "fail", "error": error})
        code = 1
    elif args.no_atspi:
        code = middle_stages_ocr(args, shot, qmp, stage_results, app, a11y)
    else:
        code = middle_stages_atspi(args, shot, qmp, stage_results, app, a11y)
    live_record["locale-at-end"] = locale_state(args, "liveuser")
    if code != 0:
        return finish(evidence, boot, stage_results, a11y=a11y, code=code)
    # Leave the live session and take the medium out, as a user does. With the
    # medium still attached the firmware can start it again.
    try:
        ssh_run(args.ssh_port, args.ssh_key, "sudo systemctl poweroff", timeout=30)
    except (subprocess.TimeoutExpired, OSError):
        pass
    restart_from_disk()
    installed, proof = wait_installed_system(args, shot, unlock=unlock)
    if tpm_fallback:
        tpm_fallback[0].verdict(next((r for r in stage_results if r.get("id") == "unlock"), None), installed)
    if installed:
        proof = f"{proof}\n--- locale handoff on the installed system\n{locale_state(args, 'root')}"
        if tpm_fallback and tpm_fallback[0].asked:
            try:
                _, diag = ssh_run(args.ssh_port, args.ssh_key, TPM_DIAGNOSTICS, user="root", timeout=60)
            except subprocess.TimeoutExpired:
                diag = "no answer"
            proof = f"{proof}\n--- TPM unlock on the installed system\n{diag}"
    shot("5-first-boot-setup")
    if not installed:
        capture_emergency_shell(qmp, shot)
        stage_results.append(
            {
                "id": "first-boot-setup",
                "status": "fail",
                "error": "the VM did not boot the installed system",
                "guest": proof,
            }
        )
        return finish(evidence, boot, stage_results, a11y=a11y, code=1)
    fault = secure_boot_fault(args, boot, "installed")
    if fault:
        stage_results.append({"id": "first-boot-setup", "status": "fail", "error": fault, "guest": proof})
        return finish(evidence, boot, stage_results, a11y=a11y, code=1)
    # The install made the account: log in as it. On a GNOME or Pantheon
    # cell the first-boot app makes the account, except Snapper GNOME, whose
    # installer carries the user page (tunaOS#5661).
    if getattr(args, "installer_account", False) or installer_made_account(app, args.cell):
        if getattr(args, "installer_account", False):
            # Read before the login: the job log names who made the account.
            print(f"installer account at the first boot: {account_state(args)}", file=sys.stderr)
        result = installer_account_login(args, shot, qmp, proof)
        result = apply_el10_cmdline_check(args, result)
        stage_results.append(result)
    else:
        done, log, login = drive_initial_setup(args, shot, lambda *k: qmp.send_keys(*k))
        greeter_cards = None
        if done and login:
            # elementary: the greeter shows the new account after "Finish Setup".
            time.sleep(20)
            if is_pantheon_cell(args.cell):
                # A greeter that still paints reads 0 cards: take the picture
                # again until it settles, and do not judge one that stays blank.
                png, unpainted = settled_shot(shot, "5-greeter")
                greeter_cards = [check_pantheon_greeter(args, png, "5-greeter", blank=unpainted)]
            else:
                png = shot("5-greeter")
            try:
                qmp.send_keys(*E2E_PASSWORD, "ret")
            except DriverError as exc:
                log.append(f"login: {exc}")
        time.sleep(60)
        _, dark = settled_shot(shot, "5-session")
        first_boot = "" if done else first_boot_diagnostics(args)
        _, sessions = ssh_run(
            args.ssh_port, args.ssh_key, "loginctl list-sessions --no-legend; id tester", user="root"
        )
        seated = user_session(sessions)
        result = {
            "id": "first-boot-setup",
            "steps": log,
            "note": EL10_REBOOT_TODO if args.filesystem == "xfs" else "",
            "guest": f"{proof}\n{sessions}",
        }
        _apply_stage5_outcome(result, done and seated, dark, "5-session: the screen is blank", greeter_cards)
        result = apply_el10_cmdline_check(args, result)
        if first_boot:
            result["first-boot-diagnostics"] = first_boot
        if dark:
            result["blank-diagnosis"] = desktop_diagnosis(args)
        if not seated:
            result["login-diagnostics"] = login_diagnostics(args)
        stage_results.append(result)
    # Stage 6: desktop plus bootc status.
    root = root_shell(args)
    rc, out = root("bootc status --format=json")
    if rc != 0:
        stage_results.append(
            {"id": "desktop-status", "status": "fail", "error": "bootc status failed", "guest": out}
        )
        return finish(evidence, boot, stage_results, a11y=a11y, code=1)
    try:
        digest = bootc_digest(out)
    except DriverError as exc:
        stage_results.append({"id": "desktop-status", "status": "fail", "error": str(exc)})
        return finish(evidence, boot, stage_results, a11y=a11y, code=1)
    _, system = root(
        "getenforce; systemctl is-active graphical.target display-manager; "
        "loginctl list-sessions --no-legend; systemctl --failed --no-legend; "
        "lsblk -o NAME,SIZE,TYPE,FSTYPE,PARTLABEL,MOUNTPOINTS; cat /etc/crypttab"
    )
    _, mac_probe = root(MAC_PROBE)
    mac = mac_state(mac_probe)
    png, dark = settled_shot(shot, "6-desktop-status")
    key_opens = recovery_key_opens_the_disk(args)
    unlock_verdict(stage_results, key_opens, getattr(args, "recovery_key_source", None))
    if getattr(args, "vtpm", False) and not args.tpm:
        nothing_sealed_verdict(stage_results, disk_has_tpm_token(args))
    # The desktop of a user is up when a session of class `user` is on a seat.
    # A greeter alone is the first-boot setup or a login that nobody drove.
    # The user's session stays listed when a greeter takes the display (#6047).
    covered = login_screen(system)
    desktop = user_session(system) and not covered
    flavor = args.cell.split(":")[-1]
    shell_missing = []
    if desktop and flavor in SHELL_PROCESSES:
        _, processes = root(f"ps -u {E2E_USER} -o args= 2>&1")
        shell_missing = missing_shell(flavor, processes)
    picture_ok, picture_evidence = True, {}
    if desktop and not shell_missing:
        picture_ok, picture_evidence = picture_verdict(flavor, png)
    result = {
        "id": "desktop-status",
        # A session record is no desktop when the picture is one colour
        # (albacore:kde run 46083819054: tester on seat0, screen black), and a
        # greeter session is none either (gurnard:pantheon run 46112524928).
        "status": "fail" if dark or not desktop or shell_missing or not picture_ok else "pass",
        "recovery-key-opens-the-disk": key_opens,
        "bootc-status": "pass",
        "user-session": desktop,
        "booted": digest,
        "mac": mac,
        # The medium installs the live layer of the cell image, so the
        # booted digest is not the digest of the published image.
        "published": args.baseline,
        "guest": system,
        "installed-system": proof,
    }
    if dark:
        result["error"] = "6-desktop-status: the screen is blank"
        result["blank-diagnosis"] = desktop_diagnosis(args)
    elif covered:
        result["error"] = "the login screen is on the display: a greeter session started after the session of the user"
        result["login-diagnostics"] = login_diagnostics(args)
    elif not desktop:
        result["error"] = "no session of the user on a seat: the screen is a greeter or the login failed"
    elif shell_missing:
        result["error"] = f"the session runs but its desktop shell does not: no {', '.join(shell_missing)}"
        result["shell-diagnostics"] = root(SHELL_DIAGNOSTICS, timeout=90)[1]
    elif picture_evidence:
        result.update(picture_evidence)
        if not picture_ok:
            if picture_evidence.get("cosmic-panel-on-screen") is False:
                why = "the COSMIC panel is not on the screen"
            elif picture_evidence.get("top-bar-clock") is False:
                why = "no clock in the top bar"
            else:
                why = "the dock shows no launchers"
            result["error"] = f"the picture is no desktop: {why}"
            result["shell-diagnostics"] = root(SHELL_DIAGNOSTICS, timeout=90)[1]
    evidence_checks.apply_unlock_keymap(result, live_record, args.tpm)
    stage_results.append(result)
    # Stage 7 passes only on a real desktop of stage 6.
    desktop = desktop and not shell_missing and picture_ok
    if a11y.get("pressed"):
        _, seen = root(A11Y_READ, timeout=180)
        a11y.update(a11y_result(seen))
        # A picture of the installed desktop with the reader on, for a person.
        settled_shot(shot, "6-screen-reader")
    if desktop and flavor in COSMIC_FLAVORS:
        add_language_page(result, cosmic_language_page(shot, qmp, root))
    # Last: the language walk needs cosmic-initial-setup still running.
    if desktop:
        result["first-run-windows"] = first_run_picture(flavor, shot, qmp, root)
    # After first_run_picture: a first-run window would cover the wallpaper.
    if desktop and visual_receipt.wanted(args.cell):
        result["visual-receipt"] = visual_receipt.record(
            args.cell, boot, root, shot, medium=args.medium, booted=digest,
            baseline=args.baseline, evidence=evidence, unlock=receipt_unlock,
            greeter_wait=lambda: wait_for_greeter(args, timeout=SWITCH_GREETER_TIMEOUT),
            login=lambda take: receipt_login_keys(args, boot, take, qmp),
            watch=visual_receipt.BootWatch(Path(args.work) / EVENTS_QMP, splash_grab, receipt_typed),
        )
        # Kept here too: a receipt that could not be written must not lose it.
        if receipt_tpm and receipt_tpm[0].asked:
            result["visual-receipt"]["disk-passphrase-asked"] = True
    # Stage 7: bootc switch plus rollback (Utah phase rules).
    if not args.candidate:
        stage_results.append(
            {"id": "switch-rollback", "status": "todo", "note": "no --candidate digest given"}
        )
        return finish(evidence, boot, stage_results, a11y=a11y, code=0)
    record = {"id": "switch-rollback", "status": "fail", "baseline": digest}
    stage_results.append(record)

    def picture(name, system):
        png, dark = greeter_shot(args, shot, f"7-{name}", record)
        if dark:
            raise DriverError(f"7-{name}: the screen of the {system} is blank")
        if is_pantheon_cell(args.cell):
            record.setdefault("greeter-cards", []).append(
                check_pantheon_greeter(args, png, f"7-{name}")
            )

    try:
        switch_and_roll_back(args, root, out, digest, record, unlock, picture)
        if desktop:
            record["status"] = "pass"
        elif result["user-session"]:
            record["error"] = f"stage 6 saw no desktop: {result['error']}"
        else:
            # The switch and the rollback booted, but stage 6 saw no desktop:
            # a picture of a greeter proves no desktop (like a black screen).
            record["error"] = "stage 6 found no user session; the picture is a login screen"
        _apply_stage7_card_checks(record, desktop)
        if record["status"] == "fail" and any(not c["ok"] for c in record.get("greeter-cards", [])):
            return finish(evidence, boot, stage_results, a11y=a11y, code=1)
    except (DriverError, KeyError, ValueError) as exc:
        card_errors = [c["error"] for c in record.get("greeter-cards", []) if not c["ok"]]
        record["error"] = "; ".join([*card_errors, str(exc)])
        shot("7-failed")
        switched_boot_diagnostics(args, root, record)
        return finish(evidence, boot, stage_results, a11y=a11y, code=1)
    return finish(evidence, boot, stage_results, a11y=a11y, code=0)


# What stage 7 reads from the switched or rolled-back boot when it fails: the
# deployment, the failed units and the boot and display-manager journal. Run
# 51796566060 (yellowfin:gnome) failed "no greeter appeared after 307 s" with
# nothing but the error text to say why. Each section is bounded on its own, so
# a long journal cannot push the deployment and failed units out of the record.
SWITCH_GUEST_DIAGNOSTICS = (
    "echo '--- bootc status'; bootc status --format=json 2>&1 | head -c 4000; "
    "echo; echo '--- failed units'; systemctl --failed --no-legend 2>&1 | head -c 2000; "
    "echo '--- boot journal'; journalctl -b --no-pager -p warning -n 60 2>&1 | tail -c 3000; "
    "echo '--- display manager journal'; "
    "journalctl -b --no-pager -n 60 -u gdm -u sddm -u lightdm -u greetd -u cosmic-greeter 2>&1 "
    "| tail -c 3000"
)


def switched_boot_diagnostics(args, root, record):
    """Attach the state of a failed stage 7 boot to RECORD when SSH answers; never raises."""
    try:
        if root("true", timeout=30)[0] != 0:
            record["guest"] = "no answer: ssh does not answer on the switched boot"
            return
        record["blank-diagnosis"] = desktop_diagnosis(args)
        record["login-diagnostics"] = login_diagnostics(args)
        record["guest"] = root(SWITCH_GUEST_DIAGNOSTICS, timeout=90)[1]
    except (subprocess.TimeoutExpired, subprocess.SubprocessError, OSError) as exc:
        record.setdefault("guest", f"no answer: {exc}")












def seed_sprout_record(args):
    """The `seed-sprout` record: is the live root a sprout that can migrate?

    An SSH failure is a failed record, never an exception, so the later stages
    still run. Root is asked when the live account does not answer."""
    facts = {}
    for user in ("liveuser", "root"):
        try:
            _, out = ssh_run(args.ssh_port, args.ssh_key, SEED_PROBE, user=user, timeout=60)
        except (subprocess.TimeoutExpired, OSError):
            continue
        facts = seed_facts(out)
        if facts:
            break
    record = {"id": "seed-sprout", "status": "fail", **facts}
    if not facts:
        record["error"] = "SSH gave no answer to the seed probe"
        return record
    problems = [
        f"/run/medium-{name} is missing or empty" for name in ("seed-dev", "seed-zram") if not facts.get(name)
    ]
    if facts.get("check-exit") != "0":
        problems.append(
            f"medium-migrate-btrfs --check exited {facts.get('check-exit') or 'with no status'}: "
            f"{facts.get('check') or 'no message'}"
        )
    if problems:
        record["error"] = "; ".join(problems)
    else:
        record["status"] = "pass"
    return record


def add_seed_record(args, stage_results):
    """Append the seed record once, on a --btrfs-seed run only."""
    if getattr(args, "btrfs_seed", False) and not any(r.get("id") == "seed-sprout" for r in stage_results):
        stage_results.append(seed_sprout_record(args))










def seed_migrate_record(args, sprout):
    """The `seed-migrate` record: move the live root to the target disk.

    SPROUT is the seed-sprout record. sudo, because the service asks polkit
    about any other user, and an SSH session is no active local session.
    A timeout or an SSH failure is a failed record, never an exception."""
    start, stopped = time.monotonic(), None
    lane = "tpm" if getattr(args, "tpm", False) else "no-tpm"
    installer = "fishermand" if getattr(args, "fishermand_install", False) else "probe"
    command = f"sudo -n bash -c {shlex.quote(MIGRATE_PROBE)} migrate-probe {MIGRATE_LIMIT} {lane}"
    command += " fishermand 2>&1" if installer == "fishermand" else " 2>&1"
    try:
        _, out = ssh_run(args.ssh_port, args.ssh_key, command, timeout=MIGRATE_SSH_LIMIT, stdin=f"{E2E_PASSWORD}\n")
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout or ""
        # subprocess gives bytes here, also with text=True.
        out = out.decode(errors="replace") if isinstance(out, bytes) else out
        stopped = f"the migration probe did not end in {MIGRATE_SSH_LIMIT} s"
    except OSError as exc:
        out, stopped = "", f"SSH did not start the migration probe: {exc}"
    facts = seed_facts(out)
    replies, output = migrate_replies(facts.pop("replies", ""))
    if stopped is None and not facts:
        stopped = f"the migration probe gave no answer: {out.strip()[-300:] or 'no output'}"
    problems = [stopped] if stopped else migrate_problems(facts, replies, output, sprout, installer == "fishermand")
    record = {
        "id": "seed-migrate",
        "status": "fail" if problems else "pass",
        "installer": installer,
        **facts,
        "replies": replies,
        "elapsed-seconds": round(time.monotonic() - start, 1),
    }
    if problems:
        record["error"] = "; ".join(problems)
        record["run-output"] = output
        try:
            _, diagnostics = ssh_run(args.ssh_port, args.ssh_key, MIGRATE_DIAGNOSTICS, timeout=60)
            record.update(seed_facts(diagnostics))
        except (subprocess.TimeoutExpired, OSError) as exc:
            record["journal"] = f"no answer: {exc}"
    return record






def read_reboot_facts(args, marker):
    """(facts, probe) of the reboot probe, which runs again while its answer is cut short.

    A complete answer ends the loop, whatever its facts say. If there is none,
    the result is the attempt that got furthest. PROBE has `complete`,
    `attempts`, `ssh-status` (a number or "timeout") and `ssh-stderr`."""
    deadline = time.monotonic() + REBOOT_PROBE_LIMIT
    command, best, count = reboot_probe(marker), None, 0
    while True:
        count += 1
        limit = min(REBOOT_PROBE_ATTEMPT_LIMIT, deadline - time.monotonic())
        try:
            proc = ssh_result(args.ssh_port, args.ssh_key, command, user="root", timeout=limit)
            status, out, err = proc.returncode, proc.stdout, proc.stderr
        except subprocess.TimeoutExpired as exc:
            # subprocess gives bytes here, also with text=True.
            status, out, err = "timeout", *(
                text.decode(errors="replace") if isinstance(text, bytes) else text or ""
                for text in (exc.stdout, exc.stderr)
            )
        facts = seed_facts(out)
        complete = status not in (255, "timeout") and facts.get("end") == REBOOT_PROBE_END
        if complete or best is None or len(facts) >= len(best[0]):
            best = facts, {"complete": complete, "ssh-status": status, "ssh-stderr": err.strip()[-500:]}
        if complete or count == REBOOT_PROBE_ATTEMPTS or time.monotonic() + REBOOT_PROBE_PAUSE >= deadline:
            return best[0], {**best[1], "attempts": count}
        time.sleep(REBOOT_PROBE_PAUSE)










class MigrateUnlock:
    """What types the passphrase at a boot of the migrated disk; call it while the boot is awaited.

    Without a TPM every boot asks, and TYPE_PASSPHRASE answers. On a TPM lane no
    boot may ask: TpmFallback notices a prompt and types the passphrase, so that
    the system still starts and says why. The record fails all the same."""

    def __init__(self, args, qmp, shot, ppm, type_passphrase):
        self.tpm = bool(getattr(args, "tpm", False))
        self.qmp, self.shot, self.ppm, self.type_passphrase = qmp, shot, ppm, type_passphrase
        self.fallback = None

    def __call__(self):
        if not self.tpm:
            self.type_passphrase()
            return
        now = time.monotonic()
        if self.fallback is None:
            self.fallback = TpmFallback([E2E_PASSWORD], now)
        if self.fallback.step(self.qmp, self.ppm, now):
            self.shot(f"unlock-tpm-lane-typed-{int(now) % 100000}")

    def boot_asked(self):
        """True when this boot of a TPM lane asked for the passphrase. The next boot starts anew."""
        asked = self.fallback is not None and self.fallback.asked
        self.fallback = None
        return asked




def tpm_facts(args, asked, booted):
    """The TPM fields of a record of a TPM lane. BOOTED: each awaited boot came up."""
    # No prompt and no system: the boot stopped somewhere else.
    facts = {"tpm-unlock": "fail" if asked else ("pass" if booted else "not seen")}
    if asked:
        try:
            facts["tpm-diagnostics"] = ssh_run(args.ssh_port, args.ssh_key, TPM_DIAGNOSTICS, user="root", timeout=60)[1]
        except (subprocess.TimeoutExpired, OSError) as exc:
            facts["tpm-diagnostics"] = f"no answer: {exc}"
    return facts


def seed_reboot_record(args, boot, migrated, qmp, shot, restart_from_disk, unlock):
    """The `seed-reboot` record: does the migrated disk start without the medium?

    MIGRATED is the passed seed-migrate record; UNLOCK is a MigrateUnlock. A
    timeout, an SSH failure or a VM that does not start is a failed record,
    never an exception."""
    start, facts, probe, error, installed = time.monotonic(), {}, {}, None, False
    fault = None
    try:
        try:
            ssh_run(args.ssh_port, args.ssh_key, "sudo systemctl poweroff", timeout=30)
        except (subprocess.TimeoutExpired, OSError):
            pass  # The guest goes away under the command.
        restart_from_disk()
        installed, proof = wait_installed_system(args, shot, unlock=unlock)
        if installed:
            fault = secure_boot_fault(args, boot, "installed")
            facts, probe = read_reboot_facts(args, migrated.get("marker", ""))
            if probe.pop("complete"):
                error = "; ".join(seed_reboot_problems(facts, migrated))
            else:
                # Facts that did not arrive prove nothing about the disk.
                error = (
                    f"the reboot probe was cut short, attempts: {probe['attempts']}; "
                    f"last section: {last_section(facts)}; SSH status: {probe['ssh-status']}; "
                    f"stderr: {probe['ssh-stderr'][-300:] or 'none'}"
                )
        else:
            capture_emergency_shell(qmp, shot)
            error = failed_boot_error(
                f"the VM did not start the migrated system; last answer: {proof or 'none'}",
                Path(args.work) / f"serial-{boot}-installed.log",
            )
    except (DriverError, subprocess.SubprocessError, OSError) as exc:
        error = f"the restart from the migrated disk stopped: {exc}"
    if fault:
        error = f"{error}; {fault}" if error else fault
    tpm = {}
    if unlock.tpm:
        asked = unlock.boot_asked()
        tpm = tpm_facts(args, asked, installed)
        if asked:
            error = f"{TPM_ASKED}; {error}" if error else TPM_ASKED
    record = {
        "id": "seed-reboot",
        "status": "fail" if error else "pass",
        **facts,
        **probe,
        **tpm,
        "elapsed-seconds": round(time.monotonic() - start, 1),
    }
    if error:
        record["error"] = error
        record["reboot-summary"] = reboot_summary(facts, probe, migrated)
    return record


def migrated_boot_check(args, migrated, shot, unlock, record, asked):
    """after_boot(name, system) for the records on the migrated disk.

    A restart must show no passphrase prompt on a TPM lane and keep the sha256
    of the file written live. ASKED is a one-item list that holds whether a
    prompt was seen. The check raises DriverError."""

    def after_boot(name, system):
        shot(f"seed-{name}")
        asked[0] = unlock.boot_asked()
        if asked[0]:
            raise DriverError(f"{system}: {TPM_ASKED}")
        facts, probe = read_reboot_facts(args, migrated.get("marker", ""))
        if not probe["complete"]:
            raise DriverError(
                f"{system}: the marker file was not read, the probe was cut short; SSH status: {probe['ssh-status']}; "
                f"stderr: {probe['ssh-stderr'][-300:] or 'none'}"
            )
        sha = facts.get("sha", "")
        record.setdefault("marker-shas", []).append(sha)
        if not sha or sha != migrated.get("sha-before"):
            raise DriverError(
                f"{system}: the file written live has another sha256: {short_hash(migrated.get('sha-before'))} live, "
                f"{short_hash(sha)} now; {facts.get('marker-error') or 'no message'}"
            )

    return after_boot


def run_migrated_record(args, record, shot, unlock, asked, failed_shot, steps, boots=2):
    """Run STEPS(root, status_json, baseline) and finish RECORD as pass or fail; never raises.

    BOOTS is the number of restarts that a pass shows."""
    start, root = time.monotonic(), root_shell(args)
    try:
        rc, status = root("bootc status --format=json")
        if rc != 0:
            raise DriverError(f"bootc status failed: {status[-500:]}")
        record["baseline"] = bootc_digest(status)
        steps(root, status, record["baseline"])
        record["status"] = "pass"
    # LookupError, TypeError and AttributeError: a `bootc status` of another shape.
    except (
        DriverError, LookupError, TypeError, AttributeError, ValueError, subprocess.SubprocessError, OSError,
    ) as exc:
        record["error"] = str(exc)
        if not asked[0] and unlock.boot_asked():
            asked[0] = True
            record["error"] += f"; {TPM_ASKED}"
        shot(failed_shot)
    if unlock.tpm:
        record.update(tpm_facts(args, asked[0], len(record.get("booted", [])) == boots))
    record["elapsed-seconds"] = round(time.monotonic() - start, 1)
    return record


def seed_switch_rollback_record(args, migrated, shot, unlock):
    """The `seed-switch-rollback` record: `bootc switch` and `bootc rollback` on the migrated disk.

    It runs after a passed seed-reboot. Each restart must start the right
    digest, keep the file that was written live and, on a TPM lane, show no
    passphrase prompt. A failure is a failed record, never an exception. It
    proves `bootc switch`, not `bootc upgrade` (see seed_upgrade_rollback_record)."""
    record = {"id": "seed-switch-rollback", "status": "fail"}
    if not getattr(args, "candidate", None):
        return {**record, "status": "todo", "note": "no --candidate digest given"}
    asked = [False]
    after_boot = migrated_boot_check(args, migrated, shot, unlock, record, asked)

    def steps(root, status, baseline):
        switch_and_roll_back(args, root, status, baseline, record, unlock, after_boot)

    return run_migrated_record(args, record, shot, unlock, asked, "seed-switch-failed", steps)


# The reference of the upgrade check lives in the guest, so nothing is
# published or retagged on GHCR: an OCI layout the check fills with the
# baseline first and with the candidate later. The baseline is the booted
# deployment, the medium's own unpublished build (image-installer.yml), so it
# comes from the guest's storage and never from GHCR (failure-catalog row 303).
UPGRADE_REF_DIR = "/var/tmp/e2e-upgrade-ref"
UPGRADE_REF = f"{UPGRADE_REF_DIR}:ref"
UPGRADE_BASELINE_IMAGE = "localhost/e2e-upgrade-baseline"
# The composefs backend refuses an image with the content of the booted
# deployment ("the same fs-verity digest", run 53068571703), so there the
# reference gets the baseline with one file more. `create` starts nothing.
UPGRADE_MARK_BASELINE = (
    "set -e; f=$(mktemp); echo e2e >$f; "
    f"c=$(podman create {UPGRADE_BASELINE_IMAGE} true); podman cp $f $c:/usr/share/e2e-upgrade-baseline; "
    f"podman commit -q $c {UPGRADE_BASELINE_IMAGE}; podman rm $c; rm $f"
)


def upgrade_and_roll_back(args, root, status_json, baseline, record, unlock, after_boot):
    """`bootc upgrade` after the reference changed, restart, `bootc rollback`, restart (seed-upgrade-rollback).

    The system first follows a local OCI reference that holds the baseline
    image, exported from the booted deployment with `bootc image copy-to-storage`
    (BASELINE is its digest; GHCR does not hold that build). The reference then
    gets the candidate image, so `bootc upgrade` (not `bootc switch`) has new
    content to pull. The arguments are those of switch_and_roll_back. Any
    failure raises."""
    system = json.loads(status_json)
    image = system["spec"]["image"]["image"]
    repo = image.split("@")[0]
    if ":" in repo.rsplit("/", 1)[-1]:
        repo = repo.rsplit(":", 1)[0]
    if not re.fullmatch(r"[\w./:-]+", repo) or not re.fullmatch(r"sha256:[0-9a-f]{64}", args.candidate):
        raise DriverError(f"not an image reference: {repo!r} {args.candidate!r}")
    record["candidate"] = f"{repo}@{args.candidate}"
    composefs = bool(system["status"]["booted"].get("composefs"))

    def layout_digest(name, output):
        got = output.strip().splitlines()[-1] if output.strip() else ""
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", got):
            raise DriverError(f"the layout holds no digest after the {name} fill: {output[-1500:]}")
        record[f"reference-{name}"] = got
        return got

    def fill_baseline():
        # UPGRADE_REF_DIR is a constant, so the rm -rf has no variable part.
        rc, out = root(
            f"rm -rf {UPGRADE_REF_DIR} && bootc image copy-to-storage --target {UPGRADE_BASELINE_IMAGE} 2>&1",
            timeout=1800,
        )
        record["baseline-export-output"] = out[-3000:]
        if rc != 0:
            raise DriverError(f"bootc image copy-to-storage failed: {out[-1500:]}")
        if composefs:
            rc, out = root(f"({UPGRADE_MARK_BASELINE}) 2>&1", timeout=900)
            record["baseline-mark-output"] = out[-3000:]
            if rc != 0:
                raise DriverError(f"the baseline could not get another content: {out[-1500:]}")
        rc, out = root(
            f"skopeo copy containers-storage:{UPGRADE_BASELINE_IMAGE} oci:{UPGRADE_REF} 2>&1 "
            f"&& skopeo inspect --format '{{{{.Digest}}}}' oci:{UPGRADE_REF}",
            timeout=1800,
        )
        record["baseline-copy-output"] = out[-3000:]
        # The storage copy is a second full image on the disk: drop it, pass or fail.
        _, gone = root(f"podman rmi {UPGRADE_BASELINE_IMAGE} 2>&1; podman image prune -f 2>&1", timeout=300)
        record["baseline-remove-output"] = gone[-1000:]
        if rc != 0:
            raise DriverError(f"skopeo copy of the baseline to the local reference failed: {out[-1500:]}")
        return layout_digest("baseline", out)

    def fill_candidate(digest):
        rc, out = root(
            f"rm -rf {UPGRADE_REF_DIR} && skopeo copy docker://{repo}@{digest} oci:{UPGRADE_REF} 2>&1 "
            f"&& skopeo inspect --format '{{{{.Digest}}}}' oci:{UPGRADE_REF}",
            timeout=1800,
        )
        record["candidate-copy-output"] = out[-3000:]
        if rc != 0:
            raise DriverError(f"the local reference could not be filled with the candidate: {out[-1500:]}")
        return layout_digest("candidate", out)

    # bootc reports the digest of the manifest it pulled from the layout.
    before = fill_baseline()
    switch = watched_bootc_switch(root, UPGRADE_REF, transport="oci")
    record["switch-output"] = switch["output"][-3000:]
    if switch["rc"] is None:
        raise DriverError(f"bootc switch to the local reference did not end in {SWITCH_BUDGET} s")
    if switch["rc"] != 0:
        raise DriverError(f"bootc switch to the local reference failed: {switch['output'][-1500:]}")
    reboot_to(root, unlock, record, before)
    after_boot("upgrade-follow", "local reference")
    after = fill_candidate(args.candidate)
    if after == before:
        raise DriverError(f"the candidate and the baseline are the same image: {after}")
    rc, log = root("bootc upgrade 2>&1", timeout=SWITCH_BUDGET)
    record["upgrade-output"] = log[-3000:]
    if rc != 0:
        raise DriverError(f"bootc upgrade failed: {log[-1500:]}")
    reboot_to(root, unlock, record, after)
    after_boot("upgrade", "upgraded")
    rc, log = root("bootc rollback 2>&1", timeout=300)
    if rc != 0:
        raise DriverError(f"bootc rollback failed: {log[-1500:]}")
    reboot_to(root, unlock, record, before)
    after_boot("upgrade-rollback", "rolled back")


def seed_upgrade_rollback_record(args, migrated, shot, unlock):
    """The `seed-upgrade-rollback` record: `bootc upgrade` and `bootc rollback` on the migrated disk.

    It runs after a passed seed-switch-rollback. The checks of each restart are
    those of that record: the right digest, the live file with its sha256 and,
    on a TPM lane, no passphrase prompt. A failure is a failed record, never an
    exception."""
    record = {"id": "seed-upgrade-rollback", "status": "fail"}
    if not getattr(args, "candidate", None):
        return {**record, "status": "todo", "note": "no --candidate digest given"}
    asked = [False]
    after_boot = migrated_boot_check(args, migrated, shot, unlock, record, asked)

    def steps(root, status, baseline):
        upgrade_and_roll_back(args, root, status, baseline, record, unlock, after_boot)

    return run_migrated_record(args, record, shot, unlock, asked, "seed-upgrade-failed", steps, boots=3)


def login_diagnostics(args):
    """The installed system's login state as text; never raises."""
    try:
        _, out = ssh_run(args.ssh_port, args.ssh_key, LOGIN_DIAGNOSTICS, user="root", timeout=90)
    except (subprocess.TimeoutExpired, subprocess.SubprocessError, OSError) as exc:
        return f"no answer: {exc}"
    return out




def login_summary(args, pictures):
    """The short facts of a login without a session, most useful first; never raises.

    `pictures` maps a name to a picture path. Their words stand before the
    journal, which the cut in failed_lane_log.py may shorten.
    """
    try:
        _, out = ssh_run(
            args.ssh_port, args.ssh_key, LOGIN_SUMMARY, user="root", timeout=20 * LOGIN_SUMMARY.count("timeout 20 ") + 30
        )
    except (subprocess.TimeoutExpired, subprocess.SubprocessError, OSError) as exc:
        out = f"no answer: {type(exc).__name__}"
    read = []
    if ocr_fallback.ocr_available():
        read = [f"{name} words: {picture_words(png)}" for name, png in pictures.items()]
    facts, label, journal = out.partition(f"{LOGIN_SUMMARY_JOURNAL[0]}: ")
    return "\n".join(part for part in (facts.strip(), *read, (label + journal).strip()) if part)


def account_state(args):
    """Whether the installed system finds the test account, as words; never raises."""
    try:
        rc, _ = ssh_run(args.ssh_port, args.ssh_key, ACCOUNT_PROBE, user="root", timeout=30)
    except (subprocess.TimeoutExpired, subprocess.SubprocessError, OSError):
        rc = None
    verdict = {0: "exists", 2: "does not exist"}.get(rc, "could not be checked")
    return f"the account {E2E_USER} {verdict}"




# What stage 1 reads from a live system whose frontend wrote no readiness stamp.
LIVE_BOOT_DIAGNOSTICS = (
    RUNTIME_DIR +
    "stat -c '%a %U:%G %n' / /etc /etc/ssh; loginctl list-sessions --no-legend; systemctl --failed --no-legend; "
    "systemctl is-active display-manager medium-live-setup; "
    # Why the frontend did not start: its autostart entry, the Flatpak
    # store, and what the session logged about it.
    "cat /usr/lib/medium-live/desktop; ls /etc/xdg/autostart | grep -i installer; "
    "flatpak list --system --columns=application 2>&1 | head -20; "
    "pgrep -af 'medium-live-installer|bwrap|tuna-installer'; "
    "find $XDG_RUNTIME_DIR -name 'tuna-installer-ready' 2>/dev/null; "
    # A session that runs no XDG autostart starts the launcher as a
    # user unit (Tuna Desktop, tunaOS#5028): did it run, and did the
    # user manager know the display.
    "systemctl --user --no-pager status 'medium-live-installer*' 2>&1 | head -20; "
    "systemctl --user show-environment 2>&1 | grep -E '^(WAYLAND_DISPLAY|DISPLAY|XDG_SESSION_TYPE|XDG_CURRENT_DESKTOP)='; "
    "journalctl --user -b --no-pager 2>&1 | grep -iE 'installer|flatpak|medium-live' | tail -40; "
    # An X11 session (LightDM, XFCE) sends the output of its autostart
    # programs to this file, not to the journal (tunaOS#5289).
    "tail -n 40 ~/.xsession-errors 2>/dev/null; "
    # And what the system itself logged: a session that never started
    # leaves its reason here, not in the user journal.
    # systemd-resolved's "degraded feature set" lines filled all 40
    # (wolffish:cosmic, image-installer run 48546032680).
    "sudo -n journalctl -b -p warning --no-pager 2>&1 | grep -v 'Using degraded feature set' | tail -40; "
    # The live session's own log: the compositor and session manager
    # write their reason here. wolffish:cosmic logged only
    # "cosmic-comp ... failed with code 1" in the lines above
    # (image-installer run 48546032680).
    "echo '--- live session journal'; "
    "journalctl _UID=$(id -u) -b --no-pager -o short-monotonic 2>&1 "
    "| grep -v 'Using degraded feature set' | tail -80"
)




def picture_verdict(flavor, png):
    """(ok, evidence) for the desktop shell of the flavor as the picture shows it."""
    if flavor in COSMIC_FLAVORS:
        panel = cosmic_panel(png)
        return panel is not False, {"cosmic-panel-on-screen": panel}
    if flavor != "pantheon":
        return True, {}
    clock = top_bar_clock(png) if png else None
    icons = dock_icon_count(png) if png else None
    evidence = {"top-bar-clock": clock, "dock-launcher-icons": icons}
    return clock is not False and (icons is None or icons >= MIN_DOCK_LAUNCHERS), evidence


















def first_run_picture(flavor, shot, qmp, root):
    """Close the first-run windows and take `6-desktop`; never raises.

    The picture is for people (scripts/desktop_screenshots.py): the record
    this returns is a note and changes no stage status."""
    try:
        _, out = root(f"pkill -e -u {E2E_USER} -f '{FIRST_RUN_PROCESSES}' 2>&1", timeout=60)
        if flavor.split("-")[0] in ESCAPE_DESKTOPS:
            qmp.send_keys("esc")
        time.sleep(5)
        _, dark = settled_shot(shot, "6-desktop")
        note = out.strip() or "no first-run process"
        return {"note": f"{note}; 6-desktop is blank" if dark else note}
    except Exception as exc:  # noqa: BLE001 - nothing here may touch the verdict
        return {"note": f"{type(exc).__name__}: {exc}"[:300]}












def locale_state(args, user):
    """The guest's language and keyboard state as text; never raises."""
    try:
        _, out = ssh_run(args.ssh_port, args.ssh_key, LOCALE_STATE, user=user, timeout=60)
    except (subprocess.TimeoutExpired, OSError) as exc:
        return f"no answer: {exc}"
    return out




def flatpak_state(args):
    """The live session's rpak and Flatpak facts as text; never raises."""
    try:
        rc, out = ssh_run(args.ssh_port, args.ssh_key, FLATPAK_STATE, timeout=60)
    except (subprocess.TimeoutExpired, OSError) as exc:
        return f"no answer: {exc}"
    # The script ends with `true`: another status is from ssh itself.
    return out if rc == 0 else f"no answer: ssh exit {rc}\n{out}"








def apply_el10_cmdline_check(args, result):
    """Fail first-boot when the installed boot carries a live kernel argument.

    A soft reboot keeps /proc/cmdline (tunaOS#4909), so the live entry's
    tunaos.live would start the live-only units in the installed system.
    Non-xfs cells do not take the soft-reboot path: leave their result alone.
    """
    if getattr(args, "filesystem", "") != "xfs":
        return result
    try:
        rc, installed_cmdline = ssh_run(
            args.ssh_port, args.ssh_key, "cat /proc/cmdline", user="root", timeout=30
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        result["status"] = "fail"
        result["error"] = f"could not read /proc/cmdline of the installed boot: {exc}"
        return result
    if rc != 0 or not installed_cmdline.strip():
        result["status"] = "fail"
        result["error"] = (
            "could not read /proc/cmdline of the installed boot: "
            f"ssh exit {rc}: {installed_cmdline.strip()[-300:]}"
        )
        return result
    stray_live = live_kernel_args(installed_cmdline)
    result["installed_cmdline"] = installed_cmdline.strip()
    result["live_kernel_args"] = stray_live
    if stray_live:
        result["status"] = "fail"
        result["error"] = (
            "the installed boot carries live kernel arguments: " + " ".join(stray_live)
        )
    return result








def disk_prompt_on_screen(qmp, ppm):
    """True when the boot screen asks for the disk passphrase."""
    try:
        qmp.screendump(ppm)
        text = ocr_fallback.ocr_text(to_png(ppm, ppm.with_suffix(".png")))
    except DriverError as exc:
        print(f"disk prompt: {exc}", file=sys.stderr)
        return False
    return any(word in text for word in DISK_PROMPT_WORDS)


def type_disk_passphrase(qmp, ppm, layout=None, shot=None):
    """Type the disk passphrase when the screen asks for it; True when typed.

    With a LAYOUT (--keyboard) the prompt is photographed before the typing and
    again before Return (tunaOS#5090)."""
    if not disk_prompt_on_screen(qmp, ppm):
        return False
    if not layout:
        qmp.send_keys(*E2E_PASSWORD, "ret")
        return True
    turn = int(time.monotonic()) % 100000
    shot(f"unlock-keyboard-{layout}-prompt-{turn}")
    qmp.send_keys(*layout_keys(E2E_PASSWORD, layout))
    shot(f"unlock-keyboard-{layout}-typed-{turn}")
    qmp.send_keys("ret")
    return True




class TpmFallback:
    """On a TPM cell: type the recovery key when the installed boot asks for a passphrase."""

    def __init__(self, keys, start, layout=None):
        self.layout = layout
        self.keys = [k for k in keys if k]
        self.start = start
        self.asked = False
        self.typed = 0
        self.last = 0.0

    def step(self, qmp, ppm, now):
        """One look at the screen; True when a key was typed."""
        if now - self.start < TPM_GRACE or now - self.last < 45:
            return False
        if not disk_prompt_on_screen(qmp, ppm):
            return False
        self.asked, self.last = True, now
        if self.typed >= len(self.keys):
            return False
        # Never logged: the key goes to the guest keyboard only.
        if self.layout:
            qmp.send_keys(*layout_keys(self.keys[self.typed], self.layout), "ret")
        else:
            qmp.type_line(self.keys[self.typed])
        self.typed += 1
        return True

    def verdict(self, record, installed):
        """Write the TPM result of the first installed boot into the stage 4 record."""
        if record is None:
            return
        # No prompt and no installed system: the boot stopped somewhere else.
        record["tpm-unlock"] = "fail" if self.asked else ("pass" if installed else "not seen")
        if self.asked:
            record["status"] = "fail"
            record["tpm-note"] = (
                "the installed system asked for the disk passphrase; "
                + ("the harness typed the recovery key" if self.typed else "no recovery key was read to type")
            )




def capture_emergency_shell(qmp, shot):
    """Open the dracut emergency shell and print the failing unit's story to serial.

    Blind keystrokes: harmless on any other screen. Never raises."""
    try:
        qmp.send_keys("ret")
        time.sleep(4)
        for line in EMERGENCY_COMMANDS:
            qmp.type_line(line)
            time.sleep(2)
        time.sleep(10)
    except (DriverError, OSError) as exc:
        print(f"emergency capture: {exc}", file=sys.stderr)
    shot("5-emergency-shell")


def wait_installed_system(args, shot=lambda _name: None, timeout=900, unlock=lambda: None):
    """Wait for SSH on the installed system. Returns (ok, last probe output)."""
    deadline = time.monotonic() + timeout
    out, count, next_shot = "", 0, time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            rc, out = ssh_run(args.ssh_port, args.ssh_key, INSTALLED_PROBE, user="root", timeout=30)
        except subprocess.TimeoutExpired:
            rc = 1
        if rc == 0 and is_installed_system(out):
            return True, out.strip()
        unlock()
        if time.monotonic() > next_shot:
            count += 1
            shot(f"5-boot-{count:02d}")
            next_shot = time.monotonic() + 60
        time.sleep(10)
    return False, out.strip()


def log_snapshot(driver):
    """Actionable AT-SPI lines to the CI log; timeouts save the full JSON."""
    for line in summarize(driver.last_nodes):
        print(f"atspi: {line}", file=sys.stderr)


















def settled_shot(shot, name, tries=6, pause=20):
    """A picture of a screen that has settled: (png, blank).

    A picture taken while the system still boots is black for a while
    (bonito:kde run 45836370728, usb-7-switch-rollback.png), so a blank
    picture is taken again, up to `tries` times. A screen that stays one
    colour is blank: stages 5-7 fail on it, whatever the records say
    (albacore:kde run 46083819054)."""
    png = None
    for attempt in range(tries):
        png = shot(name)
        if png is not None and not blank(png):
            return png, False
        if attempt + 1 < tries:
            time.sleep(pause)
    return png, True






def desktop_diagnosis(args):
    try:
        _, out = ssh_run(args.ssh_port, args.ssh_key, DESKTOP_DIAG, user="root", timeout=DESKTOP_DIAG_TIMEOUT)
    except (subprocess.TimeoutExpired, subprocess.SubprocessError, OSError):
        return "no answer"
    return out[:20000]










def daemon_state(args):
    """The installer daemon and the disks, for the record of a stage."""
    try:
        _, out = ssh_run(args.ssh_port, args.ssh_key, daemon_state_command(), timeout=90)
    except (subprocess.TimeoutExpired, OSError) as exc:
        return f"no answer: {exc}"
    return cap_sections(out)




def marker_first(args):
    """Write the file that a btrfs install must keep, before the install starts."""
    if args.filesystem == "btrfs":
        ssh_run(args.ssh_port, args.ssh_key, f"test -f {LIVE_MARKER} || echo live > {LIVE_MARKER}")






# Values for the account page and the passphrase page. The VM is thrown away;
# the same password lets stage 5 and stage 6 log in.




























def first_boot_diagnostics(args):
    """The state of the first-boot app as text; never raises."""
    try:
        return ssh_run(args.ssh_port, args.ssh_key, FIRST_BOOT_DIAGNOSTICS, user="root", timeout=60)[1]
    except (subprocess.TimeoutExpired, OSError) as exc:
        return f"no answer: {exc}"


def drive_initial_setup(args, shot, keys, max_steps=25, timeout=600):
    """First boot: make the account in the first-boot app.

    Returns (done, log, login): login is True when the app ends at the
    greeter and the new account must log in."""
    from atspi_match import is_sensitive, is_showing

    def guest(verb, *words):
        with GUEST_DUMP_SOURCE.open() as script:
            return subprocess.run(
                initial_setup_command(args, verb, *words),
                stdin=script, capture_output=True, text=True, timeout=60, check=False,
            )

    log, filled, rows = [], {}, {}
    city, city_turn = None, 0
    deadline = time.monotonic() + timeout
    dump_errors, last_error = 0, ""
    while time.monotonic() < deadline and len(log) < max_steps:
        try:
            proc = guest("dump")
            nodes = [n for n in parse_tree(proc.stdout) if is_showing(n)]
        except (ValueError, TypeError, subprocess.TimeoutExpired) as exc:
            # A dump that never works used to end silently with `steps: []`
            # after the whole timeout (snapper:gnome run 48599498654, #5661).
            # Name the reason once per kind, and stop when it never changes.
            dump_errors += 1
            reason = dump_failure(locals().get("proc"), exc)
            if reason != last_error:
                log.append(f"atspi dump failed: {reason}")
                last_error = reason
            if dump_errors >= DUMP_ERROR_LIMIT and not any(not e.startswith("atspi dump") for e in log):
                break
            time.sleep(5)
            continue
        dump_errors = 0
        buttons = [n for n in nodes if n.get("role") in PRESS_ROLES and is_sensitive(n)]
        for want, login in GIS_LAST.items():
            last = next((n for n in buttons if (n["name"] or "").startswith(want)), None)
            if last is not None:
                shot("5-setup-last")
                guest("press", last["path"])
                log.append(f"pressed {last['name']!r}")
                return True, log, login
        wrote, label = False, ""
        for node in nodes:
            if node.get("role") == "label":
                label = node.get("name") or node.get("text") or ""
            if node.get("role") not in ENTRY_ROLES or not is_sensitive(node) or node.get("text"):
                continue
            value = setup_entry_value(node, label)
            key = (node["path"], (node.get("name") or label).lower())
            if value is None or filled.get(key, 0) >= 3:
                continue
            filled[key] = filled.get(key, 0) + 1
            guest("settext", node["path"], value)
            wrote = True
            if value == E2E_CITY:
                city = node["path"]
                guest("focus", city)
                keys(*CITY_KEYS[0])
                log.append(f"typed city {value!r}")
                shot("5-setup-city")
        if wrote:
            time.sleep(2)
            continue
        # elementary keeps "Select" off until a row of its list is chosen:
        # select the row, then the keyboard (Return on the focused row).
        held = any(n.get("role") in PRESS_ROLES and n["name"] == "Select" and not is_sensitive(n) for n in nodes)
        row = setup_row(nodes) if held else None
        if row is not None:
            turn = rows[row["path"]] = rows.get(row["path"], 0) + 1
            if turn % 2:
                guest("select", row["path"])
            else:
                guest("focus", row["path"])
                with contextlib.suppress(DriverError):
                    keys("ret")
            log.append(f"chose row {row['name']!r}")
            time.sleep(2)
            continue
        node = next((n for want in GIS_NAMES for n in buttons if n["name"] == want), None)
        if node is None and city is not None and city_turn < len(CITY_KEYS) - 1:
            # The city is typed and Next is still off: take the match another way.
            city_turn += 1
            guest("focus", city)
            keys(*CITY_KEYS[city_turn])
            log.append(f"city keys {CITY_KEYS[city_turn]!r}")
            time.sleep(3)
            continue
        if node is None and city is None:
            # A page with no button to go on and one empty entry: the Time Zone
            # page, whose entry the AT-SPI tree may not name (the placeholder
            # is no name). Type the city there.
            blank = [n for n in nodes if n.get("role") in ENTRY_ROLES and is_sensitive(n) and not n.get("text")]
            if len(blank) == 1 and filled.get(("city", blank[0]["path"]), 0) < 1:
                city = blank[0]["path"]
                filled[("city", city)] = 1
                guest("settext", city, E2E_CITY)
                guest("focus", city)
                keys(*CITY_KEYS[0])
                log.append(f"typed city {E2E_CITY!r} into {blank[0].get('role')!r} {blank[0].get('name')!r}")
                shot("5-setup-city")
                time.sleep(3)
                continue
        if node is None:
            entries = [(n.get("role"), n.get("name"), n.get("text"), n.get("states")) for n in nodes if n.get("role") in ENTRY_ROLES]
            log.append(f"no button: {[n['name'] for n in nodes if n['name']][:25]!r} entries={entries!r}")
            time.sleep(5)
            continue
        guest("press", node["path"])
        log.append(f"pressed {node['name']!r}")
        shot(f"5-setup-{len(log):02d}")
        time.sleep(4)
    return False, log, False




# The guest can stop answering SSH for a while: during the copy step of the
# install ("Copying the installer image", systemd-repart) the AT-SPI dumps of
# grouper:kde, guppy:gnome and guppy:kde got "Connection timed out during
# banner exchange", then one ssh ran past its 60 s limit. That TimeoutExpired
# was not caught, so the harness crashed and the USB lane never ran (run
# 46703632252). A poll that gets no answer reads as an empty screen; the stage
# fails only when no answer comes for SSH_STALL_TIMEOUT.
GUEST_TOOL_TIMEOUT = 60
SSH_STALL_TIMEOUT = 600


def host_load():
    """The runner's load and pressure, one line: is the host starving QEMU."""
    out = []
    for path in ("/proc/loadavg", "/proc/pressure/cpu", "/proc/pressure/io"):
        try:
            first = Path(path).read_text().splitlines()[0]
        except (OSError, IndexError):
            continue
        out.append(f"{Path(path).name}: {first}")
    return "; ".join(out) or "unknown"


class GuestAtspi:
    """The AT-SPI tool in the guest over SSH: dump, press and act.

    An SSH run that times out, or that ends with ssh's own status 255, is a
    guest that did not answer. Such polls return no nodes; the first poll
    after SSH_STALL_TIMEOUT s of only such polls raises DriverError.
    """

    def __init__(self, args, stall_timeout=SSH_STALL_TIMEOUT, clock=time.monotonic):
        self.args = args
        self.stall_timeout = stall_timeout
        self.clock = clock
        self.silent_since = None
        self.misses = 0
        self.last_miss = ""

    def _run(self, cmd):
        """Run one guest tool command. Returns (returncode, stdout, stderr)."""
        try:
            with GUEST_DUMP_SOURCE.open() as script:
                proc = subprocess.run(
                    cmd, stdin=script, capture_output=True, text=True,
                    timeout=GUEST_TOOL_TIMEOUT, check=False,
                )
        except subprocess.TimeoutExpired:
            return self._missed(f"ssh did not end in {GUEST_TOOL_TIMEOUT} s")
        if proc.returncode == 255:
            # ssh's own failure (no connection, no banner): the tool never ran.
            return self._missed(proc.stderr.strip()[-300:] or "ssh exited 255")
        self.silent_since, self.misses = None, 0
        return proc.returncode, proc.stdout, proc.stderr

    def _missed(self, why):
        now = self.clock()
        if self.silent_since is None:
            self.silent_since = now
        self.misses += 1
        self.last_miss = why
        # The host side of a starved guest: QEMU's main loop (SLIRP, which
        # carries SSH) competes with -smp 4 vCPU threads on a 4-CPU runner.
        print(
            f"atspi: the guest did not answer over SSH ({self.misses}): {why}; host: {host_load()}",
            file=sys.stderr,
        )
        silent = now - self.silent_since
        if silent >= self.stall_timeout:
            raise DriverError(
                f"the guest did not answer SSH for {int(silent)} s "
                f"({self.misses} polls in a row); last: {why}"
            )
        return 255, "", why

    def dump(self, app_name):
        rc, out, err = self._run(ssh_dump_command(self.args.ssh_port, self.args.ssh_key, app_name))
        if rc == 255 and not out:
            return []
        try:
            return parse_tree(out)
        except (ValueError, TypeError) as exc:
            # No tree yet (no session bus, no typelib) reads as an empty
            # screen; the reason goes to the log, and the poll loop times out.
            print(f"atspi dump: {exc}; stderr: {err.strip()[-300:]}", file=sys.stderr)
            return []

    def press(self, app_name, node):
        rc, _, err = self._run(
            ssh_press_command(self.args.ssh_port, self.args.ssh_key, app_name, node["path"])
        )
        if rc != 0:
            raise DriverError(f"press {node.get('name')!r}: {err.strip()[-200:]}")

    def act(self, app_name, verb, node, *words):
        rc, _, err = self._run(
            ssh_node_command(self.args.ssh_port, self.args.ssh_key, app_name, verb, node["path"], *words)
        )
        if rc != 0:
            print(f"{verb} {node.get('name')!r}: {err.strip()[-200:]}", file=sys.stderr)
        return rc == 0


def report_hostname(classify, cell):
    """Wrap a page classifier: print the proposed hostname once (#5533).

    Report-only. It never changes the page the classifier returns, and an
    error in the report is swallowed."""
    from atspi_match import Page, canon_space

    seen = set()

    def node_words(n):
        # GtkLabel repeats one string in name and text: keep each once.
        parts = (canon_space(n.get(k) or "") for k in ("name", "text", "description"))
        return " ".join(dict.fromkeys(p for p in parts if p))

    def wrapped(nodes):
        page = classify(nodes)
        if page is Page.INSTALL_CONFIRMATION:
            try:
                line = proposed_hostname.report_line("\n".join(node_words(n) for n in nodes), cell)
                if line and line not in seen:
                    seen.add(line)
                    print(line)
                    summary = os.environ.get("GITHUB_STEP_SUMMARY")
                    if summary:
                        with open(summary, "a") as fh:
                            fh.write(line + "\n\n")
            except Exception as exc:  # report-only: never affect the stage
                print(f"proposed hostname: not reported ({exc})", file=sys.stderr)
        return page

    return wrapped


def restart_installer(args, script, timeout=120):
    """Run SCRIPT, which starts our installer on Rune again. Returns the error, or ""."""
    done = ssh_result(args.ssh_port, args.ssh_key, "python3 -", stdin=script)
    if done.returncode != 0:
        return f"the installer did not start again: {done.stderr.strip()[-300:]}"
    print(f"installer: {done.stdout.strip()}", file=sys.stderr)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        rc, _ = ssh_run(args.ssh_port, args.ssh_key, STAMP_LOOKUP, timeout=60)
        if rc == 0:
            time.sleep(5)
            return ""
        time.sleep(3)
    return f"no readiness stamp in {timeout} s after the installer started again"


def ask_for_account(args, app, timeout=120):
    """Start our installer on Rune again with the account page. Returns the error, or ""."""
    if not app.startswith((RUNE_APP_PREFIX, NATIVE_APP_PREFIX)):
        return f"--installer-account is for our installer on Rune, not {app}"
    return restart_installer(args, ASK_FOR_ACCOUNT, timeout)


def middle_stages_atspi(args, shot, qmp, stage_results, app, a11y=None):
    """Stages 2-4 through AT-SPI matchers. Returns 0, else 1 with fail staged."""
    from atspi_match import Page, classify_page, classify_rune, lists_target

    guest = GuestAtspi(args)
    dump, press, act = guest.dump, guest.press, guest.act

    native = app.startswith((RUNE_APP_PREFIX, NATIVE_APP_PREFIX))
    classify = classify_rune if native else classify_page
    rc, _ = ssh_run(args.ssh_port, args.ssh_key, ENABLE_A11Y)
    if rc != 0:
        print("atspi: could not set org.a11y.Status IsEnabled", file=sys.stderr)

    # Buttons are pressed through the AT-SPI action interface in the guest.
    # A pointer click cannot work here: the session is Wayland, and the first
    # real run got the extents [0, 0, 42, 42] for the Next button
    # (run 45594835162). click_node gives a list of QMP commands and Qmp.run
    # takes them as arguments; the pointer path stays for a session that
    # reports screen coordinates.
    driver = Driver(
        dump,
        lambda commands: qmp.run(*commands),
        shot,
        width=SCREEN_W,
        height=SCREEN_H,
        press=press,
        classify=report_hostname(classify, args.cell),
    )
    # The stamp names the application id (org.gnome.Setup); the AT-SPI name
    # of the same process can be its program name. Take the first candidate
    # that has a tree.
    app = resolve_app(dump, app)
    # For evidence_checks.py: does the installer have the focus (tunaOS#5982)?
    for live_record in (r for r in stage_results if r.get("id") == "live-boot"):
        live_record["installer-windows"] = installer_windows(dump, app)
    # Stage 2: installer pages through the driver. The wizard shows other
    # pages before the disk page (language, keyboard, try or install):
    # walk_to_disk clicks through them.
    disk_page = {}

    keys = live_keys(args, ssh_run, lambda *k: qmp.send_keys(*k))

    def record(nodes):
        # The disk list fills after the page shows: keep the last reading.
        if not disk_page.get("target"):
            disk_page["names"] = [n["name"] for n in nodes if n.get("name")][:60]
            disk_page["target"] = lists_target(nodes)
            shot("2-installer-pages")

    def pages_status():
        return "pass" if disk_page.get("target") else "unverified"

    try:
        if native:
            # The walk of a native frontend runs to the install; stage 2 is
            # the disk page that it passes on the way.
            marker_first(args)
            walk_native(driver, app, shot, act, keys, record, a11y=a11y)
        else:
            walk_to_disk(driver, app, shot, act=act, need_account=installer_made_account(app, args.cell))
            for _ in range(15):
                driver.poll(app)
                record(driver.last_nodes)
                if disk_page.get("target"):
                    break
                time.sleep(driver.poll_interval)
    except DriverError as exc:
        log_snapshot(driver)
        shot("2-stopped")
        if disk_page:
            stage_results.append({"id": "installer-pages", "status": pages_status(), **disk_page})
            stage_results.append(
                {"id": "install", "status": "fail", "error": str(exc), "guest": daemon_state(args)}
            )
        else:
            stage_results.append(
                {
                    "id": "installer-pages",
                    "status": "fail",
                    "error": str(exc),
                    "guest": daemon_state(args),
                }
            )
        return 1
    if not disk_page:
        stage_results.append(
            {"id": "installer-pages", "status": "fail", "error": "the walk saw no disk page"}
        )
        return 1
    stage_results.append({"id": "installer-pages", "status": pages_status(), **disk_page})
    # Stage 3: install, with the btrfs live-file assert on btrfs cells.
    marker = LIVE_MARKER
    marker_first(args)
    try:
        if not native:
            if ocr_fallback.ocr_available():
                leave_overview(
                    shot, keys, lambda png: ocr_fallback.page_text(ocr_fallback.words(png))
                )
            walk_install(driver, app, shot, act, keys)
        # The copy runs; the next page is the recovery key or the done page,
        # with the disk passphrase page first where the TPM gets no key.
        after_copy = driver.wait_for(
            app, {Page.PASSPHRASE, Page.RECOVERY_KEY, Page.COMPLETE}, timeout=900
        )
        if after_copy is Page.PASSPHRASE:
            shot("3-passphrase")
            enter_disk_passphrase(driver, app, act, keys)
            driver.wait_for(app, {Page.RECOVERY_KEY, Page.COMPLETE}, timeout=120)
    except DriverError as exc:
        log_snapshot(driver)
        error = str(exc)
        if guest.misses:
            error += f" (SSH unanswered for the last {guest.misses} polls: {guest.last_miss})"
        stage_results.append(
            {"id": "install", "status": "fail", "error": error, "guest": daemon_state(args)}
        )
        return 1
    shot("3-install")
    checks = {"status": "pass", "daemon": daemon_state(args)}
    if args.filesystem == "btrfs":
        rc, _ = ssh_run(args.ssh_port, args.ssh_key, f"test -f {marker}")
        # The session is still the live one here, so the file says nothing
        # about the installed system: fishermand decides `reboot` for every
        # target until the migrate handoff exists (tunaOS#4908).
        checks["live-file-survives"] = "unverified" if rc == 0 else "fail"
    stage_results.append({"id": "install", **checks})
    # Stage 4: TPM unlock or recovery key by shape (never logged).
    shot("4-unlock")
    key = driver.recovery_key_value(app)
    # Leave the recovery key page as a user does (the check box, then Done),
    # and wait for the done page: a reboot before it could cut the
    # post-install step short. A failure here is in the stage record.
    done_page = False
    ack = None
    try:
        if driver.poll(app) is Page.RECOVERY_KEY:
            ack = acknowledge_recovery_key(driver, app, keys)
            if not ack["ready"]:
                shot("4-ack-timeout")
                print(f"unlock: the recovery key page is not ready: {ack}", file=sys.stderr)
            # Still raises when no button is sensitive, so the stage fails.
            driver.click_primary(app, names=RECOVERY_DONE_NAMES)
            time.sleep(5)
            shot("4-after-key")
        driver.wait_for(app, Page.COMPLETE, timeout=900)
        done_page = True
        shot("4-done")
    except DriverError as exc:
        print(f"unlock: the done page did not show: {str(exc)[:1500]}", file=sys.stderr)
    # The recovery key on screen is the only thing this stage reads. Whether
    # the TPM unlocks the disk shows at the next boot, in stage 6.
    stage_results.append(
        {
            "id": "unlock",
            # A key that the installer shows and does not save unlocks nothing
            # (bonito:kde run 45671929202): the page after it must show. Stage
            # 6 tries the key on the disk.
            "status": "pass" if key is not None and done_page else "fail",
            "recovery-key-present": key is not None,
            "done-page": done_page,
            "acknowledgement": ack,
            "tpm": bool(args.tpm),
        }
    )
    # The page shows the key in a label, maybe with more words around it.
    match = RECOVERY_KEY_RE.search(key or "")
    args.recovery_key = match.group(0) if match else None
    args.recovery_key_source = "atspi" if args.recovery_key else None
    return 0





















# How often, and how many times, stage 5 asks for regreet while the screen is blank.
REGREET_POLL, REGREET_TRIES = 10, 12


def regreet_is_up(args, shot, png, probe):
    """True when regreet runs and has painted. Waits only for greetd with a blank screen.

    brussels:xfce (run 51198760314, usb-5-greeter.png) was still blank when
    the password was typed (tunaOS#6082).
    """
    names = process_names(probe)
    for _ in range(REGREET_TRIES):
        if "regreet" in names or "greetd" not in names or png is None or not blank(png):
            break
        time.sleep(REGREET_POLL)
        _, probe = ssh_run(args.ssh_port, args.ssh_key, GREETER_PROBE, user="root")
        names = process_names(probe)
    if "regreet" not in names:
        return False
    settled_shot(shot, "5-greeter")
    return True


def greeter_is_not_x(probe):
    """True when GREETER_PROBE text shows GDM or regreet: no X server on :0 to ask."""
    return probe.startswith("active") or "regreet" in process_names(probe)


def log_in_at_greeter(args, shot, qmp, png, stale):
    """Log in as E2E_USER at the greeter of the installed system. Never raises DriverError."""
    # GDM lists the accounts and starts a user name prompt ("Not listed?")
    # from typed text: the password typed at the list ended up as the user
    # name (brussels:xfce run 46274988841: "selecting user
    # 'tunae2epassword25'"). Choose the row by its position, as the keys do.
    _, probe = ssh_run(args.ssh_port, args.ssh_key, GREETER_PROBE, user="root")
    try:
        layout = greeter_layout(args, ssh_run, greeter_is_not_x(probe))
        if probe.startswith("active"):
            pick_gdm_user(shot, qmp, gdm_user_rank(probe))
        elif stale or greeter_lists_users(png):
            pick_listed_user(shot, qmp, png)
        elif greeter_asks_user_name(probe):
            qmp.send_keys(*layout_keys(E2E_USER, layout), "ret")
            time.sleep(5)
            shot("5-greeter-user")
        elif regreet_is_up(args, shot, png, probe):
            # regreet opens with its Login button focused and one account
            # chosen. It asks for the password only after Login.
            qmp.send_keys("ret")
            time.sleep(5)
            shot("5-greeter-user")
        else:
            pick_greeter_user(shot, qmp, png)
        qmp.send_keys(*layout_keys(E2E_PASSWORD, layout), "ret")
    except DriverError as exc:
        print(f"login: {exc}", file=sys.stderr)
















def wait_for_greeter(args, timeout=GREETER_TIMEOUT):
    """Wait until seat0 has a login greeter, or a session that the image logged in.

    Returns {"ready", "greeter", "wizard", "seat0-user", "seconds"}. `greeter`
    is False when only a session of another account made the seat ready.
    `wizard` is True when a first-boot wizard held the seat for WIZARD_GRACE:
    it has the class of a greeter, but takes no login. sshd answers long
    before the greeter on the first boot of Snapper: snapd still loaded
    AppArmor profiles and no greeter existed after 120 s (run 48900317732). An
    SSH command that does not end is a busy guest, not an error.
    """
    start = time.monotonic()
    wizard_since, users = None, []

    def verdict(ready, greeter):
        return {
            "ready": ready,
            "greeter": greeter,
            "wizard": wizard_since is not None,
            "seat0-user": ", ".join(users),
            "seconds": seconds,
        }

    while True:
        try:
            _, listing = ssh_run(
                args.ssh_port, args.ssh_key, "loginctl list-sessions --no-legend", user="root", timeout=30
            )
        except (subprocess.TimeoutExpired, OSError):
            listing = ""
        now = time.monotonic()
        seconds = round(now - start)
        wizard = wizard_on_seat(listing)
        if wizard and wizard_since is None:
            wizard_since = now
        elif listing.strip() and not wizard:
            wizard_since = None
        # No answer keeps what the last answer said.
        if listing.strip():
            users = seat0_users(listing)
        greeter = greeter_on_seat(listing)
        if not wizard and (greeter or other_seat_sessions(listing)):
            return verdict(True, greeter)
        in_grace = wizard_since is not None and now - wizard_since < WIZARD_GRACE
        if not in_grace and (wizard or seconds >= timeout):
            return verdict(False, False)
        time.sleep(GREETER_POLL)


def check_pantheon_greeter(args, png, name, blank=False):
    """Count Pantheon greeter user cards in PNG and capture guest user-list evidence.

    Runs at stage 5 and stage 7 on pantheon cells (tunaOS#5977). Never raises;
    sets ok=False with status='unverified' when cards cannot be read, or when
    BLANK says the picture never settled, and status='fail' when 0 cards show
    for human accounts or cards exceed accounts.
    """
    evidence, probe_error = {}, None
    try:
        _, out = ssh_run(args.ssh_port, args.ssh_key, PANTHEON_GREETER_PROBE, user="root", timeout=90)
        evidence = seed_facts(out)
    except (subprocess.TimeoutExpired, subprocess.SubprocessError, OSError) as exc:
        probe_error = f"{type(exc).__name__}: {exc}"
    have_passwd = bool(evidence.get("passwd", "").strip())
    accounts = human_accounts(evidence.get("passwd", ""))
    cards = None if blank else pantheon_greeter_card_count(png, accounts or None)
    limit = len(accounts) if have_passwd else 1
    status, error = "pass", ""
    if blank:
        status = "unverified"
        error = f"{name}: greeter user card not read (the picture stayed blank)"
    elif cards is None:
        status = "unverified"
        error = f"{name}: greeter user card not read (OCR unavailable or failed)"
    elif cards == 0:
        if have_passwd and accounts:
            status = "fail"
            error = f"{name}: greeter shows 0 user cards for {len(accounts)} human account(s)"
        elif have_passwd:
            status = "unverified"
            error = f"{name}: greeter user card not read (0 cards; no human accounts in passwd)"
        else:
            status = "unverified"
            error = f"{name}: greeter user card not read (0 cards; passwd unavailable)"
    elif cards > limit:
        status = "fail"
        if have_passwd:
            error = f"{name}: greeter shows {cards} user cards for {len(accounts)} human account(s)"
        else:
            error = f"{name}: greeter shows {cards} user cards for {E2E_USER} (passwd unavailable)"
    record = {
        "picture": name,
        "cards": cards,
        "human-accounts": len(accounts) if have_passwd else None,
        "accounts": [user for user, _ in accounts],
        "ok": status == "pass",
        "status": status,
        "evidence": evidence,
    }
    if probe_error:
        record["probe-error"] = probe_error
    if error:
        record["error"] = error
    return record


def _apply_stage5_outcome(result, base_pass, dark, blank_error, greeter_cards):
    """Set stage 5 status, error and greeter-cards from blank and card checks.

    GREETER_CARDS is a list of check_pantheon_greeter records (as at stage 7)
    or None on a cell that has no card check."""
    checks = greeter_cards or []
    if greeter_cards is not None:
        result["greeter-cards"] = checks
    card_errors = [c["error"] for c in checks if not c["ok"]]
    if dark or any(c["status"] == "fail" for c in checks):
        result["status"] = "fail"
    elif any(c["status"] == "unverified" for c in checks) or not base_pass:
        result["status"] = "unverified"
    else:
        result["status"] = "pass"
    if dark or card_errors:
        result["error"] = "; ".join([*([blank_error] if dark else []), *card_errors])


def _apply_stage7_card_checks(record, desktop):
    """Apply Pantheon greeter card results to stage 7 RECORD after switch_and_roll_back."""
    card_checks = record.get("greeter-cards", [])
    card_errors = [c["error"] for c in card_checks if not c["ok"]]
    if not card_errors:
        return
    if any(c.get("status") == "fail" for c in card_checks):
        record["status"] = "fail"
    elif desktop:
        record["status"] = "unverified"
    record["error"] = "; ".join(
        [*([record["error"]] if not desktop and record.get("error") else []), *card_errors]
    )


def greeter_shot(args, shot, name, record):
    """The settled_shot of a login screen after a reboot of stage 7: (png, blank).

    SSH answers before the greeter exists, and a boot splash is not blank
    (albacore:gnome run 51318804315, usb-7-switch-rollback.png). The answer of
    wait_for_greeter goes to record["greeter-wait"]. A seat that is not ready
    raises DriverError.
    """
    wait = wait_for_greeter(args, timeout=SWITCH_GREETER_TIMEOUT)
    record.setdefault("greeter-wait", []).append({"picture": name, **wait})
    if not wait["ready"]:
        why = "a first-boot wizard holds seat0" if wait["wizard"] else "no greeter appeared"
        raise DriverError(f"{name}: {why} after {wait['seconds']} s; seat0 user: {wait['seat0-user'] or 'nobody'}")
    time.sleep(GREETER_PAINT)
    return settled_shot(shot, name)


def receipt_login_keys(args, boot, shot, qmp):
    """The GDM login of the visual receipt (#4103): choose the account, type its password.

    It types only when GDM runs. The screen recording is held from the password
    on; the returned callable releases it, once the session is proven.
    """
    _, probe = ssh_run(args.ssh_port, args.ssh_key, GREETER_PROBE, user="root")
    if not probe.startswith("active"):
        raise DriverError("GDM is not active: the password was not typed")
    # pick_gdm_user names its frame as stage 5 does: keep that file.
    pick_gdm_user(lambda _name: shot("6-visual-login-user"), qmp, gdm_user_rank(probe))
    recorder = RECORDERS.get(boot)
    if recorder is not None:
        recorder.hold(True)
    qmp.send_keys(*layout_keys(E2E_PASSWORD, greeter_layout(args, ssh_run, non_x_greeter=True)), "ret")
    return lambda: recorder.hold(False) if recorder is not None else None


def installer_account_login(args, shot, qmp, proof):
    """Stage 5 with an account that the install made: log in, return the stage result."""
    result = {
        "id": "first-boot-setup",
        "note": "login with the account that the install made",
        "guest": proof,
    }
    # Run 50945174477 (snapper:gnome) had a blank screen after the login on
    # both lanes: the install had made no account. A password typed before the
    # greeter exists is a separate risk, so these cells wait for the greeter. The
    # login passed on both lanes in run 52116840296 (tunaOS#5661).
    slow_first_boot = args.cell.startswith(USER_PAGE_CELLS)
    if slow_first_boot:
        wait = result["greeter-wait"] = wait_for_greeter(args)
        if wait["wizard"]:
            png, _ = settled_shot(shot, "5-greeter")
            result["status"] = "fail"
            result["error"] = (
                f"the first-boot wizard runs on seat0 ({wait['seat0-user']}): "
                f"the login was not typed; {account_state(args)}"
            )
            result["login-summary"] = login_summary(args, {"5-greeter": png})
            result["login-diagnostics"] = login_diagnostics(args)
            return result
        if not wait["ready"]:
            shot("5-greeter")
            result["status"] = "fail"
            result["error"] = f"no greeter appeared in {wait['seconds']} s: the login was not typed"
            result["blank-diagnosis"] = desktop_diagnosis(args)
            result["login-diagnostics"] = login_diagnostics(args)
            return result
        time.sleep(GREETER_PAINT)
    else:
        time.sleep(40)
    # The image may log in an account of its own on the first boot: leave
    # that session, so the greeter lists the account the install made.
    _, listing = ssh_run(args.ssh_port, args.ssh_key, "loginctl list-sessions --no-legend", user="root")
    stale = other_seat_sessions(listing)
    if slow_first_boot:
        # A greeter that ends within a second satisfies wait_for_greeter; the
        # password then goes to a blank screen (run 51566245507, usb).
        result["seat0-before-login"] = ", ".join(seat0_users(listing)) or "nobody"
    if stale:
        ssh_run(args.ssh_port, args.ssh_key, "loginctl terminate-session " + " ".join(stale), user="root")
        time.sleep(20)
    pantheon = is_pantheon_cell(args.cell)
    if slow_first_boot or pantheon:
        png, unpainted = settled_shot(shot, "5-greeter")
    else:
        png, unpainted = shot("5-greeter"), False
    pictures = {"5-greeter": png}
    greeter_cards = [check_pantheon_greeter(args, png, "5-greeter", blank=unpainted)] if pantheon else None
    if greeter_cards is not None:
        result["greeter-cards"] = greeter_cards
    log_in_at_greeter(args, shot, qmp, png, stale)
    time.sleep(60)
    png, dark = settled_shot(shot, "5-login")
    _, sessions = ssh_run(
        args.ssh_port, args.ssh_key, "loginctl list-sessions --no-legend; id tester", user="root"
    )
    seated = user_session(sessions)
    _apply_stage5_outcome(
        result,
        seated,
        dark,
        f"{Path(png).name if png else '5-login'}: the screen is blank after the login",
        greeter_cards,
    )
    result["guest"] = f"{proof}\n{sessions}"
    if dark:
        result["blank-diagnosis"] = desktop_diagnosis(args)
    if not seated:
        if slow_first_boot:
            holder = ", ".join(seat0_users(sessions)) or "nobody"
            unseated = f"no session of {E2E_USER} after the login: seat0 has {holder}; {account_state(args)}"
            result["error"] = f"{result['error']}; {unseated}" if result.get("error") else unseated
            result["login-summary"] = login_summary(args, {**pictures, "5-login": png})
        result["login-diagnostics"] = login_diagnostics(args)
    return result














def walk_ocr(shot, qmp, disk_page, max_steps=40, timeout=PAGE_TIMEOUT, tpm=False, a11y=None):
    """From the first page of a frontend with no AT-SPI tree to the running install.

    Read the words, act on the page that the header names, then press the
    accent button. The controls of a form row are right of its label: the
    radio button above the center of the forward button, an entry left of it
    (COSMIC, docs/screenshots of the frontend). With a TPM the encryption page
    takes the TPM choice and no passphrase.
    """
    deadline = time.monotonic() + timeout
    button, steps, typed, last, scrolls = None, 0, set(), "", 0
    tpm_chosen = False
    while time.monotonic() < deadline and steps < max_steps:
        png = shot(f"2-ocr-{steps:02d}")
        if png is None:
            time.sleep(5)
            continue
        found = ocr_fallback.words(png)
        text = ocr_fallback.page_text(found)
        last = ocr_fallback.step_name(found)
        if "installation failed" in text or "no disks found" in text:
            raise DriverError(f"the frontend reports a failure: {text[:400]}")
        if last.startswith(("installing", "recovery", "handoff", "done", "finished")):
            return steps
        button = (
            ocr_fallback.accent_button(ocr_fallback.raw_rgb(png), SCREEN_W, SCREEN_H) or button
        )
        if button is None:
            time.sleep(5)
            continue
        # The header line also holds the window title: "welcome bonito"
        # (run 45819747629 never pressed "Turn on").
        if a11y is not None and last.startswith("welcome") and "pressed" not in a11y:
            after = f"2-ocr-{steps:02d}-a11y"
            png = press_screen_reader(found, qmp, a11y, lambda name=after: shot(name)) or png
        if "disk" in last and "encryption" not in last:
            # OCR read "/dev/vda" as "/devi/vda" (run 45652764616) and as
            # "/devivda" (niri full screen, run 46308610826).
            row = next((w for w in found if re.search(r"/dev\w?/?vda", w[0])), None)
            # COSMIC writes the path small and grey on a translucent window:
            # OCR read "/dev/vda · 64 GiB · VirtIO" as "ae 64 gib virtlo" (run
            # 51954301733). Only the 64 GiB target is on the virtio bus.
            if row is None and re.search(r"\b64 gib\b", text):
                row = next((w for w in found if re.fullmatch(r"virt[il1|]o", w[0].lower())), None)
            disk_page["text"] = text[:600]
            if row is not None:
                disk_page["target"] = True
                qmp.run(*click_at(button[0], row[2] - 4, SCREEN_W, SCREEN_H))
                time.sleep(2)
                png = shot(f"2-ocr-{steps:02d}-disk") or png
        if tpm and not tpm_chosen and "encryption" in last:
            at = tpm_row(found)
            if at is not None:
                tpm_chosen = True
                qmp.run(*click_at(*at, SCREEN_W, SCREEN_H))
                time.sleep(2)
                png = shot(f"2-ocr-{steps:02d}-tpm") or png
        rgb = None
        # niri's passphrase entries have no label beside them: their
        # placeholders say "Enter passphrase" and "Confirm passphrase", and
        # "Passphrase" is the radio row and the card title (no-TPM run
        # 46190708959, usb-2-ocr-39.png: nothing was typed, Continue stayed
        # on the page 8 times). There the harness clicks the placeholder.
        placeholders = "enter passphrase" in text
        fields = (
            (("Username",), E2E_USER),
            (("Password",), E2E_PASSWORD),
            (("Confirm", "password"), E2E_PASSWORD),
            # niri's account page (run 45828155977, usb-2-ocr-06.png).
            (("Password", "again"), E2E_PASSWORD),
            (("Enter", "passphrase"), E2E_PASSWORD),
            (("Passphrase",), E2E_PASSWORD),
            (("Confirm", "passphrase"), E2E_PASSWORD),
        )
        if "account" in last or "encryption" in last:
            # The full-screen niri card hid every account label from the
            # first read (run 46703632252): read the page again for them.
            found = ocr_fallback.form_words(png, found, [label for label, _ in fields])
            placeholders = placeholders or ocr_fallback.label_at(found, "Enter", "passphrase") is not None
        # With no TPM row to click and no passphrase entries on the page, the
        # TPM is already active: the ("Passphrase",) label is then the radio
        # row, and a click on it turns the TPM off (run 48900317732,
        # yellowfin:niri). Decided per frame, not latched, so a frame whose
        # placeholders OCR missed does not stop a later one from filling them.
        tpm_on = tpm_chosen or (tpm and not placeholders)
        for label, value in fields:
            if tpm_on and "encryption" in last:
                # "Passphrase" is now the label of a radio row, not an entry.
                break
            if placeholders and label == ("Passphrase",):
                continue
            at = ocr_fallback.label_at(found, *label)
            if at is None or (last, label) in typed:
                continue
            typed.add((last, label))
            if placeholders and label[-1] == "passphrase":
                x = at[1] + 10
            else:
                # The entry right of the label, found by its color; else left
                # of the forward button (COSMIC).
                if rgb is None:
                    try:
                        rgb = ocr_fallback.raw_rgb(png)
                    except (OSError, subprocess.SubprocessError):
                        rgb = b""
                x = ocr_fallback.entry_x(rgb, SCREEN_W, at[0], at[1], button[0] - 40) if rgb else None
                x = x if x is not None else button[0] - 108
            qmp.run(*click_at(x, at[0], SCREEN_W, SCREEN_H))
            time.sleep(1)
            qmp.send_keys(*value)
            png = shot(f"2-ocr-{steps:02d}-{label[-1].lower()}") or png
        if last.startswith("account") and (last, ("Confirm", "password")) not in typed and scrolls < 8:
            # The form is longer than the window: the next fields are below.
            scrolls += 1
            qmp.run(*click_at(SCREEN_W // 2, 420, SCREEN_W, SCREEN_H)[:1])
            for _ in range(3):
                for down in (True, False):
                    event = {"type": "btn", "data": {"button": "wheel-down", "down": down}}
                    qmp.run({"execute": "input-send-event", "arguments": {"events": [event]}})
            time.sleep(2)
            continue
        button = (
            ocr_fallback.accent_button(ocr_fallback.raw_rgb(png), SCREEN_W, SCREEN_H) or button
        )
        steps += 1
        print(f"ocr: step {steps} page {last!r} press at {button}", file=sys.stderr)
        qmp.run(*click_at(*button, SCREEN_W, SCREEN_H))
        time.sleep(4)
    raise DriverError(f"the install did not start after {steps} steps; last page {last!r}")


def middle_stages_ocr(args, shot, qmp, stage_results, app, a11y=None):
    """Stages 2-4 without AT-SPI: QEMU keys plus tesseract OCR (niri, cosmic)."""
    if not ocr_fallback.ocr_available():
        stage_results.append(
            {
                "id": "installer-pages",
                "status": "fail",
                "error": "tesseract missing for OCR fallback",
            }
        )
        return 1
    # Stages 2 and 3 to the running install: the pointer on what OCR reads.
    marker_first(args)
    disk_page = {}
    try:
        steps = walk_ocr(shot, qmp, disk_page, tpm=bool(args.tpm), a11y=a11y)
    except DriverError as exc:
        status = "pass" if disk_page.get("target") else "fail"
        stage_results.append(
            {"id": "installer-pages", "status": status, "input": "ocr-fallback", **disk_page}
        )
        stage_results.append(
            {"id": "install", "status": "fail", "error": str(exc), "guest": daemon_state(args)}
        )
        return 1
    stage_results.append(
        {
            "id": "installer-pages",
            "status": "pass" if disk_page.get("target") else "unverified",
            "input": "ocr-fallback",
            "steps": steps,
            **disk_page,
        }
    )
    # Stage 3: watch the header of the frontend until the copy ends.
    deadline = time.monotonic() + 1800
    page = ""
    while time.monotonic() < deadline:
        png = shot("3-install-poll")
        found = ocr_fallback.words(png) if png is not None else []
        text = ocr_fallback.page_text(found)
        if "installation failed" in text or "installation did not" in text:
            stage_results.append(
                {
                    "id": "install",
                    "status": "fail",
                    "error": "OCR read an install failure",
                    "ocr": text[:600],
                    "guest": daemon_state(args),
                }
            )
            return 1
        page = ocr_fallback.step_name(found)
        # The last pages of COSMIC have no step counter.
        if ocr_install_ended(page, text):
            break
        time.sleep(10)
    else:
        stage_results.append(
            {
                "id": "install",
                "status": "fail",
                "error": f"OCR never read the end of the install; last page {page!r}",
                "guest": daemon_state(args),
            }
        )
        return 1
    shot("3-install")
    stage_results.append(
        {
            "id": "install",
            "status": "pass",
            "input": "ocr-fallback",
            "page": page,
            "daemon": daemon_state(args),
        }
    )
    # Stage 4: recovery key by shape from OCR words (never logged). OCR can
    # read one letter wrong: eight groups with most of their letters will do.
    png = shot("4-unlock")
    found = ocr_fallback.words(png) if png is not None else []
    seen = ocr_fallback.shows_recovery_key(found)
    # The keys go only to stage 6, which tries them on the disk; never logged.
    args.recovery_key_candidates = ocr_fallback.recovery_key_candidates(png, found) if png else []
    args.recovery_key_source = "ocr" if args.recovery_key_candidates else None
    # "Copy to clipboard", as a user who keeps the key in a password manager
    # does; the clipboard holds the exact key. OCR cannot tell l from i in
    # some fonts and all its readings agreed on a wrong key (bonito:niri CD,
    # run 46180862395: "bervldkf" read as "bervidkf").
    at = ocr_fallback.label_at(found, "copy", "to", "clipboard")
    if at is not None:
        qmp.run(*click_at(at[1] + 20, at[0], SCREEN_W, SCREEN_H))
        time.sleep(2)
        clip = clipboard_key(args)
        if clip:
            args.recovery_key_candidates = [
                clip, *(k for k in args.recovery_key_candidates if k != clip)
            ]
            args.recovery_key_source = "clipboard"
            # The page's own Copy button gave a key of the exact shape, so the
            # page shows one, even where the page pass dropped the key line
            # (bonito:niri run 46317100340, usb-4-unlock.png).
            seen = True
    args.recovery_key = args.recovery_key_candidates[0] if args.recovery_key_candidates else None
    done = False
    done_by = None
    # Leave the page as a user does: the box, then the accent button.
    at = ocr_fallback.label_at(found, "saved", "my")
    if at is not None:
        qmp.run(*click_at(at[1] + 20, at[0], SCREEN_W, SCREEN_H))
        button = wait_for_accent_button(shot)
        boot_before = guest_boot_id(args)
        if button:
            qmp.run(*click_at(*button, SCREEN_W, SCREEN_H))
            time.sleep(20)
        png = shot("4-after-key")
        after = ocr_fallback.page_text(ocr_fallback.words(png)) if png is not None else ""
        done = "could not" not in after and any(
            end in after for end in ("handoff", "is installed", "restart", "switch to the installed")
        )
        done_by = "page" if done else None
        # The handoff can be a reboot that the daemon picks (niri's page 14
        # runs it on entry): then no page is left to read, and the live
        # session is gone (run 46180862395, usb-4-after-key.png: the
        # installed system's boot messages).
        if not done and button and boot_before and guest_boot_id(args) != boot_before:
            done, done_by = True, "handoff reboot"
    stage_results.append(
        {
            "id": "unlock",
            "status": "pass" if seen and done else "fail",
            "recovery-key-present": seen,
            # How many keys the readings left (the disk picks, in stage 6).
            "recovery-key-readings": len(args.recovery_key_candidates),
            "done-page": done,
            "done-by": done_by,
            "tpm": bool(args.tpm),
            "input": "ocr-fallback",
        }
    )
    return 0






def guest_boot_id(args):
    """The live guest's boot id, or None when SSH does not answer."""
    try:
        rc, out = ssh_run(args.ssh_port, args.ssh_key, "cat /proc/sys/kernel/random/boot_id", timeout=20)
    except (subprocess.TimeoutExpired, OSError):
        return None
    return out.strip() if rc == 0 and out.strip() else None






def guest_wl_paste(args):
    """The guest's wl-paste, or the runner's copied in; None when neither runs there."""
    try:
        rc, out = ssh_run(args.ssh_port, args.ssh_key, GUEST_WL_PASTE_FIND, timeout=20)
    except (subprocess.TimeoutExpired, OSError):
        return None
    if rc == 0 and out.strip():
        return out.strip().splitlines()[0]
    local = shutil.which("wl-paste")
    if local is None:
        return None
    try:
        proc = subprocess.run(
            [*ssh_base(args.ssh_port, args.ssh_key), "--", GUEST_WL_PASTE_INSTALL],
            input=Path(local).read_bytes(),
            capture_output=True,
            timeout=60,
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError):
        return None
    return GUEST_WL_PASTE if proc.returncode == 0 else None


def clipboard_key(args):
    """The recovery key that the page copied to the clipboard, or None; never logged."""
    wl_paste = guest_wl_paste(args)
    if wl_paste is None:
        return None
    try:
        rc, out = ssh_run(args.ssh_port, args.ssh_key, clipboard_read(wl_paste), timeout=30)
    except (subprocess.TimeoutExpired, OSError):
        return None
    key = out.strip()
    return key if rc == 0 and RECOVERY_KEY_RE.fullmatch(key) else None






def finish(evidence, boot, stage_results, code, a11y=None):
    """Write per-boot evidence JSON (chunked path mirrors iso-builder CI).

    Publishing needs a zero exit, so a run with a stage that nobody verified
    is not a success.
    """
    # A run that stops before stage 6 never tried the key without the TPM.
    unlock = next((r for r in stage_results if r.get("id") == "unlock"), None)
    if unlock is not None and "recovery-key-opens-the-disk" not in unlock:
        unlock_verdict(stage_results, None, None)
    if code == 0 and any(s.get("status") != "pass" for s in stage_results):
        code = 3
    path = Path(evidence) / f"{boot}-stages.json"
    record = {"boot": boot, "stages": list(stage_results), "code": code, "disk_cache": RUN_META["disk_cache"]}
    if getattr(stage_results, "seconds", None):
        record["stage_seconds"] = dict(stage_results.seconds)
    # What the medium carries, so a record says which code it proves.
    if os.environ.get("E2E_FISHERMAN_REF"):
        record["fisherman_ref"] = os.environ["E2E_FISHERMAN_REF"]
    if a11y is not None:
        # Its own field: it never changes a stage verdict or the exit code.
        record["a11y"] = a11y
    if boot in SECURE_BOOT_RECORDS:
        record["secure_boot"] = dict(SECURE_BOOT_RECORDS[boot])
    if boot in DISPLAY_RECORDS:
        # Its own field too: a broken host display is not a frontend failure.
        record["display"] = dict(DISPLAY_RECORDS[boot])
        if code != 0 and "host-display-fault" in record["display"]:
            record["display"]["note"] = (
                "a stage failed after QEMU's GL display broke on the host: "
                "a host display fault, not a frontend failure"
            )
    # Its own field: a warning changes no stage and not the exit code (tunaOS#5982).
    judged = evidence_checks.judge(RUN_META["cell"], stage_results)
    record.update({"warnings": judged["warnings"], "known-failures": judged["known"]})
    evidence_checks.report(RUN_META["cell"], boot, judged)
    text = json.dumps(record, indent=2)
    # A failure record holds the names of the page, and one page shows the key.
    path.write_text(RECOVERY_KEY_RE.sub("<recovery key>", text))
    return code


def asks_passphrase_with_tpm(secure_boot):
    """Whether this install asks for a disk passphrase although there is a TPM.

    With Secure Boot off the installer service seals nothing
    (tuna-os/ohio#590), so gnome-setup (patch 0013) and our installers on
    Rune (tuna-os/installer#852) both ask."""
    return not secure_boot


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cell", default="tromso:kde")
    parser.add_argument("--medium", default="medium.iso")
    parser.add_argument("--work", default="e2e-out")
    parser.add_argument("--filesystem", choices=("xfs", "btrfs", "ext4"), default="btrfs")
    parser.add_argument("--boot", choices=("cdrom", "usb", "both"), default="both")
    parser.add_argument(
        "--arch",
        choices=("amd64", "arm64"),
        default="amd64",
        help="guest architecture: arm64 boots qemu-system-aarch64 (virt, AAVMF)",
    )
    parser.add_argument("--ssh-port", type=int, default=2222)
    parser.add_argument("--ssh-key", default="id_ed25519")
    parser.add_argument("--ovmf-code", default=None, help="OVMF code image (default: by --secure-boot)")
    parser.add_argument("--ovmf-vars", default=None, help="OVMF variable template (default: by --secure-boot)")
    parser.add_argument(
        "--secure-boot",
        action="store_true",
        default=False,
        help="boot OVMF with the Microsoft keys enrolled, and fail unless the guest reads SecureBoot=1",
    )
    parser.add_argument("--target-size", default="64G", help="size of the install target disk")
    parser.add_argument("--candidate", default="", help="digest for the bootc switch stage and the seed-upgrade-rollback record")
    parser.add_argument("--baseline", default="", help="expected booted digest before the switch")
    parser.add_argument("--tpm", dest="tpm", action="store_true", default=True)
    parser.add_argument("--no-tpm", dest="tpm", action="store_false")
    parser.add_argument("--offline", dest="offline", action="store_true", default=True)
    parser.add_argument("--online", dest="offline", action="store_false")
    parser.add_argument("--atspi", dest="no_atspi", action="store_false", default=False)
    parser.add_argument("--no-atspi", dest="no_atspi", action="store_true")
    parser.add_argument(
        "--disk-cache",
        choices=("none", "writeback", "unsafe"),
        default=None,
        help="QEMU cache mode for the target disk; unsafe skips flushes (disposable disks)",
    )
    parser.add_argument(
        "--stamp-timeout",
        type=int,
        default=None,
        help="seconds after SSH answers to wait for the frontend's readiness stamp "
        f"(a cell's installer_medium live_ready_timeout; default {STAMP_TIMEOUT}, arm64 {ARM64_STAMP_TIMEOUT})",
    )
    parser.add_argument(
        "--btrfs-seed",
        action="store_true",
        default=False,
        help="the medium is a btrfs seed (MEDIUM_BTRFS_SEED=1): record the state of the live sprout",
    )
    parser.add_argument(
        "--btrfs-migrate",
        action="store_true",
        default=False,
        help="after the live boot, move the live system to the target disk with "
        "io.tunaos.Install.Migrate, start that disk without the medium, switch to --candidate, roll back, upgrade to --candidate, roll back and stop there: "
        "no installer stage runs (GRUB cells only, implies --btrfs-seed)",
    )
    parser.add_argument(
        "--fishermand-install",
        action="store_true",
        default=False,
        help="with --btrfs-migrate: fishermand makes the partitions, moves the live system and makes an account, "
        "with the calls of an installer frontend (implies --btrfs-migrate)",
    )
    parser.add_argument(
        "--installer-account",
        action="store_true",
        default=False,
        help="our installer on Rune makes the account, on a cell where the first boot makes it; stage 5 logs in as it",
    )
    parser.add_argument(
        "--keyboard",
        choices=LAYOUTS,
        default=None,
        help="test only: install with this keyboard layout and type with it at the installed system (tunaOS#5090)",
    )
    parser.add_argument("--virgl", dest="virgl", action="store_true", default=False)
    parser.add_argument("--no-virgl", dest="virgl", action="store_false")
    parser.add_argument("--kvm", dest="kvm", action="store_true", default=True)
    parser.add_argument("--no-kvm", dest="kvm", action="store_false", help="force TCG emulation")
    parser.add_argument(
        "--record-fps",
        type=int,
        default=0,
        help="record each VM's screen to work/recordings/*.mp4 at this rate (0: off)",
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--list-stages", action="store_true")
    args = parser.parse_args(argv)
    if args.list_stages:
        print("\n".join(stage_ids()))
        return 0
    if args.secure_boot and args.virgl:
        parser.error(SECURE_BOOT_NEEDS_NO_VIRGL)
    arm64 = args.arch == "arm64"
    if arm64 and (args.secure_boot or args.virgl):
        parser.error(ARM64_HAS_NO_SECURE_BOOT_OR_VIRGL)
    if args.stamp_timeout is None:
        args.stamp_timeout = ARM64_STAMP_TIMEOUT if arm64 else STAMP_TIMEOUT
    args.btrfs_migrate = args.btrfs_migrate or args.fishermand_install
    if args.installer_account and (args.btrfs_migrate or args.no_atspi):
        parser.error("--installer-account needs the installer pages and AT-SPI")
    if args.keyboard and (args.btrfs_migrate or args.no_atspi):
        parser.error("--keyboard needs the installer pages and AT-SPI")
    if args.btrfs_migrate:
        if args.filesystem != "btrfs":
            parser.error(f"--btrfs-migrate needs a btrfs cell, not --filesystem {args.filesystem}")
        args.btrfs_seed = True
    # --tpm gives the VM a TPM. Whether the install seals the disk to it is
    # another matter, and args.tpm below means that.
    args.vtpm = args.tpm
    if args.tpm and not args.btrfs_migrate and asks_passphrase_with_tpm(args.secure_boot):
        args.tpm = False
    code, variables = AAVMF_FILES if arm64 else OVMF_FILES[args.secure_boot]
    args.ovmf_code = args.ovmf_code or code
    args.ovmf_vars = args.ovmf_vars or variables
    if args.dry_run:
        return run_cell(args)
    if os.geteuid() == 0:
        print("run as a normal user (QEMU/KVM need no root)", file=sys.stderr)
        return 2
    return run_cell(args)


if __name__ == "__main__":
    sys.exit(main())
