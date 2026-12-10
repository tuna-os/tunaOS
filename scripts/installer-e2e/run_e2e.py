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
import contextlib
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

# The split units sit beside this file; a loader that imports it by path
# (the tests do) has not put the directory on sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import ocr_fallback  # noqa: E402
from atspi_match import RECOVERY_KEY_RE
from driver import Driver, DriverError
from qmp_input import click_at
from stages import EL10_REBOOT_TODO, plan_for_cell, stage_ids
from tree_dump import (
    GUEST_DUMP_SOURCE,
    parse_tree,
    ssh_dump_command,
    ssh_node_command,
    ssh_press_command,
    summarize,
)
from run_e2e_vm import (  # noqa: F401  re-exported: tests and callers use run_e2e.<name>
    E2E_PASSWORD,
    E2E_USER,
    SCREEN_H,
    SCREEN_W,
    ANSI_RE,
    DISPLAY_RECORDS,
    EMERGENCY_LINES,
    GUEST_PICTURE,
    HOST_DISPLAY_FAULTS,
    OVMF_RAM_VARS,
    PAGE_TIMEOUT,
    QCODE,
    QCODES,
    RECORDERS,
    RECORD_QMP,
    RECORD_SIZE,
    SCREEN_H,
    SCREEN_W,
    SERIAL_JOURNAL,
    SERIAL_TAIL_CHARS,
    SERIAL_TAIL_LINES,
    SSH_TIMEOUT,
    STALE_FRAME_AFTER,
    STAMP_TIMEOUT,
    SWITCH_BUDGET,
    SWITCH_DIAGNOSTICS,
    SWITCH_LOG,
    SWITCH_POLL,
    SWITCH_RC,
    SWITCH_UNIT,
    _recv_exact,
    bootc_digest,
    build_netdev,
    build_qemu_cmd,
    failed_boot_error,
    firmware_args,
    guest_picture,
    host_display_fault,
    kvm_args,
    qcodes,
    record_mark,
    recorder_encoder,
    ssh_access_args,
    ssh_base,
    ssh_run,
    stalled_stage,
    start_swtpm,
    stop,
    stop_recording,
    tee_lines,
    to_png,
    vnc_screendump,
)
from run_e2e_walk import (  # noqa: F401  re-exported: tests and callers use run_e2e.<name>
    A11Y_READ,
    APP_FALLBACKS,
    CITY_KEYS,
    CITY_RE,
    E2E_CITY,
    ENTRY_ROLES,
    GIS,
    GIS_LAST,
    GIS_NAMES,
    GIS_PROCESS,
    GREETER_CARD,
    GREETER_PROBE,
    GUEST_TOOL_TIMEOUT,
    GuestAtspi,
    INSTALL_NAMES,
    LIGHTDM_SEAT_SECTIONS,
    LIVE_MARKER,
    NATIVE_APP_PREFIX,
    NATIVE_NAMES,
    ROW_ROLES,
    SSH_STALL_TIMEOUT,
    WALK_NAMES,
    a11y_result,
    disk_radio_by_label,
    entry_value,
    gdm_user_rank,
    greeter_asks_user_name,
    greeter_lists_users,
    greeter_word,
    host_load,
    initial_setup_command,
    key_press,
    lightdm_hides_users,
    log_snapshot,
    other_seat_sessions,
    photograph_progress,
    pick_gdm_user,
    pick_greeter_user,
    pick_listed_user,
    press_screen_reader,
    resolve_app,
    screen_reader_box,
    session_app_command,
    setup_entry_value,
    setup_row,
    tpm_row,
    walk_install,
    walk_native,
    walk_to_disk,
)
from run_e2e_probes import (  # noqa: F401  re-exported: tests and callers use run_e2e.<name>
    BLANK_SHARE,
    DAEMON_SECTIONS,
    DESKTOP_DIAG,
    DESKTOP_MIN_COLORS,
    DISK_PROMPT_WORDS,
    DOCK_BAND_TOP,
    EMERGENCY_COMMANDS,
    ENABLE_A11Y,
    GUEST_WL_PASTE,
    GUEST_WL_PASTE_FIND,
    GUEST_WL_PASTE_INSTALL,
    INSTALLED_PROBE,
    LOCALE_STATE,
    LOGIN_DIAGNOSTICS,
    MAC_PROBE,
    MIN_DOCK_LAUNCHERS,
    QT_ATSPI_NOISE,
    RECOVERY_KEY_CHECK,
    SECTION_MARK,
    SHELL_DIAGNOSTICS,
    SHELL_PROCESSES,
    STAMP_LOOKUP,
    TPM_DIAGNOSTICS,
    TPM_GRACE,
    _icon,
    _panel,
    _runs,
    blank,
    cap_sections,
    capture_emergency_shell,
    clipboard_read,
    daemon_state_command,
    dock_icon_count,
    finish,
    is_installed_system,
    mac_state,
    missing_shell,
    recovery_key_opens_the_disk,
    top_bar_clock,
    unlock_verdict,
    user_session,
)












class Qmp:
    """Minimal QMP client: one connection per call batch."""

    def __init__(self, sock):
        self.sock = Path(sock)

    def run(self, *commands):
        """Send QMP commands; return replies. Raises DriverError on error."""
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(15)
            try:
                s.connect(str(self.sock))
            except OSError as exc:
                raise DriverError(f"QMP connect failed: {exc}") from exc
            stream = s.makefile("rwb", buffering=0)

            def reply():
                while True:
                    line = stream.readline()
                    if not line:
                        raise DriverError("QMP connection closed")
                    msg = json.loads(line)
                    if "return" in msg or "error" in msg:
                        return msg

            # The greeting is {"QMP": ...}: it has no "return" key, so it is
            # read as a line. reply() waited for one and timed out on every
            # call (measured with a real QEMU, 2026-11-25).
            if not stream.readline():
                raise DriverError("QMP connection closed before the greeting")
            stream.write(b'{"execute": "qmp_capabilities"}\n')
            reply()
            out = []
            for cmd in commands:
                stream.write(json.dumps(cmd).encode() + b"\n")
                result = reply()
                if "error" in result:
                    raise DriverError(f"QMP {cmd['execute']}: {result['error']}")
                out.append(result)
            return out

    def screendump(self, ppm_path, png=True):
        """Save the guest screen; return the path written.

        PNG first (QEMU 7.1 or newer): QEMU 10.2 shears a PPM whose width is
        not divisible by 4 (pixman stride bug), and a PNG skips the convert
        step. The PNG lands next to `ppm_path` with a .png suffix; an older
        QEMU that refuses the format gets the PPM. `png=False` forces PPM
        (the recorder feeds ffmpeg PPM frames).

        A GL scanout (--virgl) has no surface for QMP: the VNC socket next to
        the QMP socket gives the same frame, as PPM."""
        ppm_path = Path(ppm_path)
        if png:
            png_path = ppm_path.with_suffix(".png")
            try:
                self.run(
                    {"execute": "screendump", "arguments": {"filename": str(png_path), "format": "png"}}
                )
                return png_path
            except DriverError as exc:
                if "no surface" not in str(exc):
                    print(f"screendump: png refused ({exc}); using ppm", file=sys.stderr)
        try:
            self.run(
                {"execute": "screendump", "arguments": {"filename": str(ppm_path), "format": "ppm"}}
            )
        except DriverError as exc:
            vnc = self.sock.with_name("vnc.sock")
            if "no surface" not in str(exc) or not vnc.exists():
                raise
            vnc_screendump(vnc, ppm_path)
        return ppm_path

    def send_keys(self, *keys):
        """Press QMP keys one at a time (OCR fallback path, no AT-SPI)."""
        for key in keys:
            self.run(
                {
                    "execute": "send-key",
                    "arguments": {
                        "keys": [{"type": "qcode", "data": key}],
                        "hold-time": 50,
                    },
                }
            )
            time.sleep(0.4)

    def type_line(self, text):
        """Type one line of ASCII (QMP qcodes, shift where needed) and press Return."""
        for ch in text:
            if ch in QCODES:
                qcodes = QCODES[ch]
            elif ch.isascii() and (ch.islower() or ch.isdigit()):
                qcodes = (ch,)
            elif ch.isascii() and ch.isupper():
                qcodes = ("shift", ch.lower())
            else:
                raise DriverError(f"no QMP key for {ch!r}")
            self.run(
                {
                    "execute": "send-key",
                    "arguments": {
                        "keys": [{"type": "qcode", "data": q} for q in qcodes],
                        "hold-time": 30,
                    },
                }
            )
            time.sleep(0.08)
        self.send_keys("ret")






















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
                frame = self.grab()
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


def watched_bootc_switch(root, target, budget=SWITCH_BUDGET, poll=SWITCH_POLL, clock=time.monotonic, sleep=time.sleep):
    """Run `bootc switch TARGET` in the guest as a unit and follow it.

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
    start = (
        f"rm -f {SWITCH_RC} {SWITCH_LOG}; ({SERIAL_JOURNAL}) 2>&1; "
        f"systemd-run --unit={SWITCH_UNIT} --quiet --setenv=RUST_LOG=info --setenv=NO_COLOR=1 "
        f"-p StandardOutput=append:{SWITCH_LOG} -p StandardError=append:{SWITCH_LOG} "
        # No "$" here: systemd expands variables in the command of a unit.
        # Only the echo goes to SWITCH_RC. A redirect after `fi` also took
        # the stdout of bootc ("Queued for next boot: ..."), so the file
        # never read as a bare number and the harness waited the whole
        # budget after a switch that had succeeded (tunaOS#5406).
        f"/bin/sh -c 'if bootc switch {target}; then echo 0 > {SWITCH_RC}; else echo 1 > {SWITCH_RC}; fi'"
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
            print(
                f"boot {boot}: qemu OVMF swtpm={'on' if args.tpm else 'off'} {net} input={frontend} display={display}"
            )
            for stage in plan_for_cell({"filesystem": args.filesystem}):
                print(f"  stage {stage['id']}: {stage['title']}")
                for check in stage["checks"]:
                    print(f"    check: {check}")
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
    results = {"cell": args.cell, "boot": {}, "offline": bool(args.offline)}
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
    try:
        if args.tpm:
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
                extra=ssh_access_args(Path(f"{args.ssh_key}.pub").read_text()),
                ovmf_vars=vars_copy,
                serial=log,
                record=bool(record_fps),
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
            if args.tpm:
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

        wait_ssh(args.ssh_port, args.ssh_key, vm=vm, progress=boot_progress)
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
        return finish(evidence, boot, [{"id": "live-boot", "status": "fail", "error": error}], 1)
    finally:
        stop(vm)
        stop_recording(boot)
        stop(swtpm_proc)










def run_stages(args, boot, shots, evidence, restart_from_disk):
    """Stages 1-7 against the running VM. Returns exit code.

    An SSH command that outlives its timeout ends this lane with the stage it
    stopped in failed, never the harness: the other lane still runs (run
    46703632252 lost its USB lane to an uncaught TimeoutExpired).
    """
    stage_results = []
    # The screen reader choice of the first page (tunaOS#5012): its own field,
    # never a stage verdict.
    a11y = {"status": "not run"}
    try:
        return _run_stages(args, boot, shots, evidence, restart_from_disk, stage_results, a11y)
    except subprocess.TimeoutExpired as exc:
        cmd = exc.cmd if isinstance(exc.cmd, str) else " ".join(map(str, exc.cmd or ()))
        print(f"boot {boot}: a guest command timed out: {cmd[-300:]}", file=sys.stderr)
        stage_results.append(
            {
                "id": stalled_stage(stage_results),
                "status": "fail",
                "error": f"a guest command over SSH did not end in {exc.timeout} s: {cmd[-300:]}",
            }
        )
        return finish(evidence, boot, stage_results, a11y=a11y, code=1)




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

    typed_at = [0.0]
    tpm_fallback = []

    def unlock():
        """A no-TPM install asks for the disk passphrase at every boot."""
        if args.tpm:
            if not tpm_fallback:
                keys = getattr(args, "recovery_key_candidates", None) or [getattr(args, "recovery_key", None)]
                tpm_fallback.append(TpmFallback(keys, time.monotonic()))
            if tpm_fallback[0].step(qmp, shots / f"{boot}-unlock-probe.ppm", time.monotonic()):
                shot(f"unlock-recovery-key-{tpm_fallback[0].typed}")
            return
        if time.monotonic() - typed_at[0] < 45:
            return
        if type_disk_passphrase(qmp, shots / f"{boot}-unlock-probe.ppm"):
            typed_at[0] = time.monotonic()
            shot(f"unlock-typed-{int(typed_at[0]) % 100000}")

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
            "sudo -n journalctl -b -p warning --no-pager 2>&1 | tail -40",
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
        return finish(evidence, boot, stage_results, a11y=a11y, code=1)
    live_record = {"id": "live-boot", "status": "pass", "app": app}
    # What the live session knows about language and keyboard (tunaOS#5064):
    # recorded before and after the pages, never a verdict.
    live_record["locale-at-start"] = locale_state(args, "liveuser")
    stage_results.append(live_record)
    # Stages 2-4: installer pages, install, unlock. AT-SPI matchers by
    # default; QEMU keys plus OCR where the toolkit has no AT-SPI.
    if args.no_atspi:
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
    # A native frontend made the account in the install: log in as it. On a
    # GNOME or Pantheon cell the first-boot app makes the account.
    if app.startswith(NATIVE_APP_PREFIX):
        time.sleep(40)
        # The image may log in an account of its own on the first boot: leave
        # that session, so the greeter lists the account the install made.
        _, listing = ssh_run(args.ssh_port, args.ssh_key, "loginctl list-sessions --no-legend", user="root")
        stale = other_seat_sessions(listing)
        if stale:
            ssh_run(args.ssh_port, args.ssh_key, "loginctl terminate-session " + " ".join(stale), user="root")
            time.sleep(20)
        png = shot("5-greeter")
        log_in_at_greeter(args, shot, qmp, png, stale)
        time.sleep(60)
        png, dark = settled_shot(shot, "5-login")
        _, sessions = ssh_run(
            args.ssh_port, args.ssh_key, "loginctl list-sessions --no-legend; id tester", user="root"
        )
        seated = user_session(sessions)
        result = {
            "id": "first-boot-setup",
            "status": "pass" if seated and not dark else ("fail" if dark else "unverified"),
            "note": "login with the account that the install made",
            "guest": f"{proof}\n{sessions}",
        }
        if dark:
            result["error"] = f"{Path(png).name if png else '5-login'}: the screen is blank after the login"
            result["blank-diagnosis"] = desktop_diagnosis(args)
        if not seated:
            result["login-diagnostics"] = login_diagnostics(args)
        stage_results.append(result)
    else:
        done, log, login = drive_initial_setup(args, shot, lambda *k: qmp.send_keys(*k))
        if done and login:
            # elementary: the greeter shows the new account after "Finish Setup".
            time.sleep(20)
            shot("5-greeter")
            try:
                qmp.send_keys(*E2E_PASSWORD, "ret")
            except DriverError as exc:
                log.append(f"login: {exc}")
        time.sleep(60)
        _, dark = settled_shot(shot, "5-session")
        _, sessions = ssh_run(
            args.ssh_port, args.ssh_key, "loginctl list-sessions --no-legend; id tester", user="root"
        )
        seated = user_session(sessions)
        result = {
            "id": "first-boot-setup",
            "status": "fail" if dark else ("pass" if done and seated else "unverified"),
            "steps": log,
            "note": EL10_REBOOT_TODO if args.filesystem == "xfs" else "",
            "guest": f"{proof}\n{sessions}",
        }
        if dark:
            result["error"] = "5-session: the screen is blank"
            result["blank-diagnosis"] = desktop_diagnosis(args)
        if not seated:
            result["login-diagnostics"] = login_diagnostics(args)
        stage_results.append(result)
    # Stage 6: desktop plus bootc status.
    def root(command, timeout=120):
        try:
            return ssh_run(args.ssh_port, args.ssh_key, command, user="root", timeout=timeout)
        except subprocess.TimeoutExpired:
            return 1, "no answer"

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
    # The desktop of a user is up when a session of class `user` is on a seat.
    # A greeter alone is the first-boot setup or a login that nobody drove.
    desktop = user_session(system)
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
    elif not desktop:
        result["error"] = "no session of the user on a seat: the screen is a greeter or the login failed"
    elif shell_missing:
        result["error"] = f"the session runs but its desktop shell does not: no {', '.join(shell_missing)}"
        result["shell-diagnostics"] = root(SHELL_DIAGNOSTICS, timeout=90)[1]
    elif picture_evidence:
        result.update(picture_evidence)
        if not picture_ok:
            result["error"] = "the picture is no desktop: " + (
                "no clock in the top bar" if picture_evidence.get("top-bar-clock") is False else "the dock shows no launchers"
            )
            result["shell-diagnostics"] = root(SHELL_DIAGNOSTICS, timeout=90)[1]
    stage_results.append(result)
    # Stage 7 passes only on a real desktop of stage 6.
    desktop = desktop and not shell_missing and picture_ok
    if a11y.get("pressed"):
        _, seen = root(A11Y_READ, timeout=180)
        a11y.update(a11y_result(seen))
        # A picture of the installed desktop with the reader on, for a person.
        settled_shot(shot, "6-screen-reader")
    # Stage 7: bootc switch plus rollback (Utah phase rules).
    if not args.candidate:
        stage_results.append(
            {"id": "switch-rollback", "status": "todo", "note": "no --candidate digest given"}
        )
        return finish(evidence, boot, stage_results, a11y=a11y, code=0)
    record = {"id": "switch-rollback", "status": "fail", "baseline": digest}
    stage_results.append(record)
    try:
        image = json.loads(out)["spec"]["image"]["image"]
        repo = image.split("@")[0]
        if ":" in repo.rsplit("/", 1)[-1]:
            repo = repo.rsplit(":", 1)[0]
        target = f"{repo}@{args.candidate}"
        record["candidate"] = target

        def reboot_to(want):
            _, before = root("cat /proc/sys/kernel/random/boot_id")
            root("systemctl reboot", timeout=30)
            deadline = time.monotonic() + 600
            while time.monotonic() < deadline:
                time.sleep(10)
                unlock()
                code, now = root("cat /proc/sys/kernel/random/boot_id", timeout=30)
                if code == 0 and now.strip() and now != before:
                    break
            else:
                raise DriverError("the VM did not come back after the reboot")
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
        reboot_to(args.candidate)
        if settled_shot(shot, "7-switch")[1]:
            raise DriverError("7-switch: the screen of the candidate is blank")
        rc, log = root("bootc rollback 2>&1", timeout=300)
        if rc != 0:
            raise DriverError(f"bootc rollback failed: {log[-1500:]}")
        reboot_to(digest)
        if settled_shot(shot, "7-switch-rollback")[1]:
            raise DriverError("7-switch-rollback: the screen of the baseline is blank")
        if desktop:
            record["status"] = "pass"
        else:
            # The switch and the rollback booted, but stage 6 saw no desktop:
            # a picture of a greeter proves no desktop (like a black screen).
            record["error"] = "stage 6 found no user session; the picture is a login screen"
    except (DriverError, KeyError, ValueError) as exc:
        record["error"] = str(exc)
        shot("7-failed")
        return finish(evidence, boot, stage_results, a11y=a11y, code=1)
    return finish(evidence, boot, stage_results, a11y=a11y, code=0)





def login_diagnostics(args):
    """The installed system's login state as text; never raises."""
    try:
        _, out = ssh_run(args.ssh_port, args.ssh_key, LOGIN_DIAGNOSTICS, user="root", timeout=90)
    except (subprocess.TimeoutExpired, OSError) as exc:
        return f"no answer: {exc}"
    return out

















def picture_verdict(flavor, png):
    """(ok, evidence) for the desktop shell of the flavor as the picture shows it."""
    if flavor != "pantheon":
        return True, {}
    clock = top_bar_clock(png) if png else None
    icons = dock_icon_count(png) if png else None
    evidence = {"top-bar-clock": clock, "dock-launcher-icons": icons}
    return clock is not False and (icons is None or icons >= MIN_DOCK_LAUNCHERS), evidence












def locale_state(args, user):
    """The guest's language and keyboard state as text; never raises."""
    try:
        _, out = ssh_run(args.ssh_port, args.ssh_key, LOCALE_STATE, user=user, timeout=60)
    except (subprocess.TimeoutExpired, OSError) as exc:
        return f"no answer: {exc}"
    return out












def disk_prompt_on_screen(qmp, ppm):
    """True when the boot screen asks for the disk passphrase."""
    try:
        qmp.screendump(ppm)
        text = ocr_fallback.ocr_text(to_png(ppm, ppm.with_suffix(".png")))
    except DriverError as exc:
        print(f"disk prompt: {exc}", file=sys.stderr)
        return False
    return any(word in text for word in DISK_PROMPT_WORDS)


def type_disk_passphrase(qmp, ppm):
    """Type the disk passphrase when the screen asks for it; True when typed."""
    if not disk_prompt_on_screen(qmp, ppm):
        return False
    qmp.send_keys(*E2E_PASSWORD, "ret")
    return True




class TpmFallback:
    """On a TPM cell: type the recovery key when the installed boot asks for a passphrase."""

    def __init__(self, keys, start):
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
        _, out = ssh_run(args.ssh_port, args.ssh_key, DESKTOP_DIAG, user="root", timeout=120)
    except subprocess.TimeoutExpired:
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


















def drive_initial_setup(args, shot, keys, max_steps=25, timeout=600):
    """First boot: make the account in the first-boot app.

    Returns (done, log, login): login is True when the app ends at the
    greeter and the new account must log in."""
    from atspi_match import PRESS_ROLES, is_sensitive, is_showing

    def guest(verb, *words):
        with GUEST_DUMP_SOURCE.open() as script:
            return subprocess.run(
                initial_setup_command(args, verb, *words),
                stdin=script, capture_output=True, text=True, timeout=60, check=False,
            )

    log, filled, rows = [], {}, {}
    city, city_turn = None, 0
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and len(log) < max_steps:
        try:
            proc = guest("dump")
            nodes = [n for n in parse_tree(proc.stdout) if is_showing(n)]
        except (ValueError, TypeError, subprocess.TimeoutExpired):
            time.sleep(5)
            continue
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










def middle_stages_atspi(args, shot, qmp, stage_results, app, a11y=None):
    """Stages 2-4 through AT-SPI matchers. Returns 0, else 1 with fail staged."""
    from atspi_match import Page, classify_native, classify_page, lists_target

    guest = GuestAtspi(args)
    dump, press, act = guest.dump, guest.press, guest.act

    native = app.startswith(NATIVE_APP_PREFIX)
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
        classify=classify_native if native else classify_page,
    )
    # The stamp names the application id (org.gnome.Setup); the AT-SPI name
    # of the same process can be its program name. Take the first candidate
    # that has a tree.
    app = resolve_app(dump, app)
    # Stage 2: installer pages through the driver. The wizard shows other
    # pages before the disk page (language, keyboard, try or install):
    # walk_to_disk clicks through them.
    disk_page = {}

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
            walk_native(driver, app, shot, act, qmp.send_keys, record, a11y=a11y)
        else:
            walk_to_disk(driver, app, shot)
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
            walk_install(driver, app, shot, act, qmp.send_keys)
        # The copy runs; the next page is the recovery key or the done page.
        driver.wait_for(app, {Page.RECOVERY_KEY, Page.COMPLETE}, timeout=900)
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
    try:
        if driver.poll(app) is Page.RECOVERY_KEY:
            # gnome-setup, then the native frontends. A GTK check box has no
            # accessible action on EL10 (run 45651057509): it takes Space.
            for name in ("I backed up my recovery key", "I have saved my recovery key"):
                try:
                    driver.click_named(app, name, role="check box")
                    break
                except DriverError:
                    if key_press(driver, app, qmp.send_keys, name, "check box"):
                        break
            time.sleep(2)
            driver.click_primary(app, names=("Done", "Next", "Continue"))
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
            "tpm": bool(args.tpm),
        }
    )
    # The page shows the key in a label, maybe with more words around it.
    match = RECOVERY_KEY_RE.search(key or "")
    args.recovery_key = match.group(0) if match else None
    args.recovery_key_source = "atspi" if args.recovery_key else None
    return 0



















def log_in_at_greeter(args, shot, qmp, png, stale):
    """Log in as E2E_USER at the greeter of the installed system. Never raises DriverError."""
    # GDM lists the accounts and starts a user name prompt ("Not listed?")
    # from typed text: the password typed at the list ended up as the user
    # name (brussels:xfce run 46274988841: "selecting user
    # 'tunae2epassword25'"). Choose the row by its position, as the keys do.
    _, probe = ssh_run(args.ssh_port, args.ssh_key, GREETER_PROBE, user="root")
    try:
        if probe.startswith("active"):
            pick_gdm_user(shot, qmp, gdm_user_rank(probe))
        elif stale or greeter_lists_users(png):
            pick_listed_user(shot, qmp, png)
        elif greeter_asks_user_name(probe):
            qmp.send_keys(*E2E_USER, "ret")
            time.sleep(5)
            shot("5-greeter-user")
        else:
            pick_greeter_user(shot, qmp, png)
        qmp.send_keys(*E2E_PASSWORD, "ret")
    except DriverError as exc:
        print(f"login: {exc}", file=sys.stderr)




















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
        for label, value in fields:
            if tpm_chosen and "encryption" in last:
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
        if page.startswith(("recovery", "handoff", "done", "finished")) or any(
            end in text for end in ("recovery key", " is installed", "restart now")
        ):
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
        time.sleep(2)
        png = shot("4-ticked")
        button = png and ocr_fallback.accent_button(
            ocr_fallback.raw_rgb(png), SCREEN_W, SCREEN_H
        )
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






def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cell", default="tromso:kde")
    parser.add_argument("--medium", default="medium.iso")
    parser.add_argument("--work", default="e2e-out")
    parser.add_argument("--filesystem", choices=("xfs", "btrfs", "ext4"), default="btrfs")
    parser.add_argument("--boot", choices=("cdrom", "usb", "both"), default="both")
    parser.add_argument("--ssh-port", type=int, default=2222)
    parser.add_argument("--ssh-key", default="id_ed25519")
    parser.add_argument("--ovmf-code", default="/usr/share/OVMF/OVMF_CODE_4M.fd")
    parser.add_argument("--ovmf-vars", default="/usr/share/OVMF/OVMF_VARS_4M.fd")
    parser.add_argument("--target-size", default="64G", help="size of the install target disk")
    parser.add_argument("--candidate", default="", help="digest for the bootc switch stage")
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
        default=STAMP_TIMEOUT,
        help="seconds after SSH answers to wait for the frontend's readiness stamp "
        "(a cell's installer_medium live_ready_timeout)",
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
    if args.dry_run:
        return run_cell(args)
    if os.geteuid() == 0:
        print("run as a normal user (QEMU/KVM need no root)", file=sys.stderr)
        return 2
    return run_cell(args)


if __name__ == "__main__":
    sys.exit(main())
