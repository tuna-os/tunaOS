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
import collections
import contextlib
import difflib
import hashlib
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import evidence_checks
import ocr_fallback
import proposed_hostname
from atspi_match import PRESS_ROLES, RECOVERY_KEY_RE, qualify
from driver import Driver, DriverError
from qmp_input import abs_move, click_at
from stages import EL10_REBOOT_TODO, plan_for_cell, stage_ids
from tree_dump import (
    GUEST_DUMP_SOURCE,
    GUEST_PYTHON_ENV,
    parse_tree,
    ssh_dump_command,
    ssh_node_command,
    ssh_press_command,
    summarize,
)

SCREEN_W, SCREEN_H = 1280, 800
SSH_TIMEOUT = 600
STAMP_TIMEOUT = 300
PAGE_TIMEOUT = 600


def build_netdev(ssh_port, offline=True):
    """SLIRP netdev value; restrict=on keeps the SSH forward, drops egress."""
    restrict = ",restrict=on" if offline else ""
    return f"user,id=net0{restrict},hostfwd=tcp:127.0.0.1:{ssh_port}-:22"


def kvm_args(kvm=True):
    """Hardware accel when /dev/kvm allows it, TCG fallback otherwise.

    kvm=False (--no-kvm) forces TCG even where /dev/kvm exists."""
    node = Path("/dev/kvm")
    # The CPU model matters: EL10 userspace needs x86-64-v3, and QEMU's
    # default model (qemu64) is x86-64-v1, so an EL10 cell cannot start init
    # on it. `host` passes the runner's CPU through; `max` is the TCG
    # equivalent.
    if kvm and node.exists() and os.access(node, os.R_OK | os.W_OK):
        return ["-accel", "kvm", "-cpu", "host"]
    return ["-accel", "tcg", "-cpu", "max"]


# The whole OVMF build (code and variables in one image) for GPU cells: under
# `-bios` its variables live in RAM, so an EFI variable write is no block
# write. With a pflash variable store, the install's bootloader step (EFI boot
# entries) is a synchronous block write in a vCPU thread, whose wait runs
# QEMU's main-loop work there too, virtio-gpu's virgl GL among it: QEMU then
# logs "eglMakeCurrent failed: EGL_BAD_ACCESS" and the guest's GL output
# stops (bonito:niri hosted runs 46172959439 and 46158455238: the first fault
# in the bootloader step, both lanes). Run 46180862395 with this image: no
# fault in either lane. The cost: the boot entry does not outlive the
# restart into the installed system, which boots by the removable path.
OVMF_RAM_VARS = "/usr/share/ovmf/OVMF.fd"

# The two halves of Ubuntu's ovmf package, by --secure-boot. `ms` is the
# variable store with the Microsoft keys enrolled and Secure Boot active;
# `secboot` is the build that stops when QEMU has no SMM (README.Debian of
# ovmf 2024.02-2ubuntu0.10, tunaOS#4955).
OVMF_FILES = {
    False: ("/usr/share/OVMF/OVMF_CODE_4M.fd", "/usr/share/OVMF/OVMF_VARS_4M.fd"),
    True: ("/usr/share/OVMF/OVMF_CODE_4M.secboot.fd", "/usr/share/OVMF/OVMF_VARS_4M.ms.fd"),
}

SECURE_BOOT_NEEDS_NO_VIRGL = (
    "--secure-boot does not work with --virgl: a virgl lane boots "
    f"-bios {OVMF_RAM_VARS}, which has no Secure Boot variable store"
)


def firmware_args(ovmf_code, ovmf_vars=None, virgl=False):
    """OVMF as two pflash drives: the code read-only, the variables writable.

    `-bios OVMF_CODE_4M.fd` does not start: the file is the code half of a
    split build ("qemu: could not load PC BIOS", run 45557106112). The
    variable store is a per-lane copy, so the boot entry that the install
    writes is still there after the reboot into the installed system.
    GPU cells (virgl) boot OVMF_RAM_VARS instead.
    """
    if virgl:
        return ["-bios", OVMF_RAM_VARS]
    out = ["-drive", f"if=pflash,format=raw,unit=0,readonly=on,file={ovmf_code}"]
    if ovmf_vars:
        out += ["-drive", f"if=pflash,format=raw,unit=1,file={ovmf_vars}"]
    return out


def build_qemu_cmd(
    medium,
    target_disk,
    work,
    ssh_port,
    boot,
    ovmf_code,
    offline=True,
    tpm_sock=None,
    virgl=False,
    kvm=True,
    extra=(),
    ovmf_vars=None,
    serial=None,
    record=False,
    disk_cache=None,
    secure_boot=False,
):
    """QEMU command booting the medium bytes as CD-ROM or as a USB disk."""
    if secure_boot and virgl:
        raise ValueError(SECURE_BOOT_NEEDS_NO_VIRGL)
    work = Path(work)
    target_device = "virtio-blk-pci,drive=target,serial=TARGET"
    if boot == "disk":
        # Stage 7 reboots this disk-only VM in place. The USB lane failed at
        # that reboot while CD-ROM passed with identical digests (run
        # 49576158474); make the installed disk first in QEMU's boot order
        # instead of relying on the lane-specific OVMF BootOrder.
        target_device += ",bootindex=0"
    cmd = [
        "qemu-system-x86_64",
        "-machine",
        # Only SMM may write the variable store, so the guest cannot turn
        # Secure Boot off behind the firmware's back.
        *(["q35,smm=on", "-global", "driver=cfi.pflash01,property=secure,value=on"] if secure_boot else ["q35"]),
        # cosmic-comp is killed for memory in 4 GiB (installer-smoke.yml, run
        # 31216208138); the live root is a tmpfs overlay on top of that.
        "-m",
        "8192",
        "-smp",
        "4",
        *kvm_args(kvm),
        *firmware_args(ovmf_code, ovmf_vars, virgl=virgl),
        # q35 has no USB controller of its own: without one QEMU stops with
        # "No 'usb-bus' bus found for device 'usb-tablet'".
        "-device",
        "qemu-xhci,id=xhci",
        "-device",
        "usb-tablet",
        "-netdev",
        build_netdev(ssh_port, offline),
        "-device",
        "virtio-net-pci,netdev=net0",
        "-drive",
        # --disk-cache=unsafe skips flushes: the disk is disposable.
        f"file={target_disk},format=qcow2,if=none,id=target" + (f",cache={disk_cache}" if disk_cache else ""),
        "-device",
        target_device,
        "-serial",
        f"file:{work}/{serial or f'serial-{boot}.log'}",
        "-qmp",
        f"unix:{work}/qmp.sock,server=on,wait=off",
    ]
    if record:
        # The recorder has a monitor of its own: QEMU serves one client per
        # QMP socket, and ten screendumps a second on the stage socket would
        # queue the stages' own commands behind them.
        cmd += ["-qmp", f"unix:{work}/{RECORD_QMP},server=on,wait=off"]
    if boot == "cdrom":
        cmd += ["-cdrom", str(medium)]
    elif boot == "usb":
        cmd += [
            "-drive",
            f"file={medium},format=raw,if=none,id=usb,readonly=on",
            "-device",
            "usb-storage,drive=usb,serial=MEDIUM",
        ]
    elif boot != "disk":
        raise ValueError(f"boot must be cdrom, usb or disk, got {boot!r}")
    if tpm_sock:
        cmd += [
            "-chardev",
            f"socket,id=chrtpm,path={tpm_sock}",
            "-tpmdev",
            "emulator,id=tpm0,chardev=chrtpm",
            "-device",
            "tpm-crb,tpmdev=tpm0",
        ]
    if virgl:
        # QEMU 8.2 screendump has no console surface for a GL scanout ("no
        # surface", karnataka pod, medium run 45822993049). egl-headless still
        # copies each frame into that surface for the VNC server, so the
        # screenshots come from a VNC socket (Qmp.screendump).
        cmd += ["-display", "egl-headless,gl=on", "-device", "virtio-vga-gl"]
        cmd += ["-vnc", f"unix:{work}/vnc.sock"]
    else:
        cmd += ["-display", "none", "-vga", "virtio"]
    cmd.extend(extra)
    return cmd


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


# QMP qcodes of the ASCII characters that are not a plain lowercase letter or digit.
QCODES = {
    " ": ("spc",),
    "/": ("slash",),
    ".": ("dot",),
    "-": ("minus",),
    "_": ("shift", "minus"),
    "=": ("equal",),
    ";": ("semicolon",),
    "|": ("shift", "backslash"),
    ">": ("shift", "dot"),
    "&": ("shift", "7"),
    "*": ("shift", "8"),
    ":": ("shift", "semicolon"),
}


def _recv_exact(sock, size):
    data = bytearray()
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise DriverError("VNC: the server closed the connection")
        data += chunk
    return bytes(data)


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


def vnc_screendump(sock_path, ppm_path, timeout=30):
    """One full frame from QEMU's VNC server (RFB 3.8, no auth, raw) as PPM."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        s.connect(str(sock_path))
        if not _recv_exact(s, 12).startswith(b"RFB 003."):
            raise DriverError("VNC: no RFB server")
        s.sendall(b"RFB 003.008\n")
        types = _recv_exact(s, _recv_exact(s, 1)[0])
        if 1 not in types:
            raise DriverError(f"VNC: no 'None' security type in {list(types)}")
        s.sendall(b"\x01")
        if _recv_exact(s, 4) != b"\0\0\0\0":
            raise DriverError("VNC: security handshake failed")
        s.sendall(b"\x01")  # ClientInit: shared
        init = _recv_exact(s, 24)
        width, height = int.from_bytes(init[0:2], "big"), int.from_bytes(init[2:4], "big")
        _recv_exact(s, int.from_bytes(init[20:24], "big"))  # desktop name
        # 32 bpp, depth 24, little endian, true colour, 8 bits each: B G R X.
        pixel = bytes([32, 24, 0, 1, 0, 255, 0, 255, 0, 255, 16, 8, 0, 0, 0, 0])
        s.sendall(b"\x00\0\0\0" + pixel)
        s.sendall(b"\x02\0\x00\x01" + (0).to_bytes(4, "big", signed=True))  # raw only
        s.sendall(b"\x03\x00" + b"\0\0\0\0" + width.to_bytes(2, "big") + height.to_bytes(2, "big"))
        frame = bytearray(width * height * 4)
        while True:
            kind = _recv_exact(s, 1)[0]
            if kind == 2:  # Bell
                continue
            if kind == 3:  # ServerCutText
                head = _recv_exact(s, 7)
                _recv_exact(s, int.from_bytes(head[3:7], "big"))
                continue
            if kind != 0:
                raise DriverError(f"VNC: unexpected message type {kind}")
            count = int.from_bytes(_recv_exact(s, 3)[1:3], "big")
            for _ in range(count):
                rect = _recv_exact(s, 12)
                x, y, w, h = (int.from_bytes(rect[i : i + 2], "big") for i in (0, 2, 4, 6))
                if int.from_bytes(rect[8:12], "big", signed=True) != 0:
                    raise DriverError("VNC: the server sent an encoding other than raw")
                data = _recv_exact(s, w * h * 4)
                for row in range(h):
                    if y + row >= height:
                        break
                    start = ((y + row) * width + x) * 4
                    end = start + min(w, width - x) * 4
                    frame[start:end] = data[row * w * 4 : row * w * 4 + (end - start)]
            break
    rgb = bytearray(width * height * 3)
    rgb[0::3] = frame[2::4]
    rgb[1::3] = frame[1::4]
    rgb[2::3] = frame[0::4]
    Path(ppm_path).write_bytes(b"P6\n%d %d\n255\n" % (width, height) + bytes(rgb))


RECORD_QMP = "qmp-record.sock"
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


def ssh_access_args(public_key):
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


def ssh_base(ssh_port, key_path, user="liveuser"):
    """Base SSH argv to the guest (BatchMode: never prompt in CI)."""
    return [
        "ssh",
        "-p",
        str(ssh_port),
        "-i",
        str(key_path),
        "-o",
        "StrictHostKeyChecking=no",
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=10",
        f"{user}@127.0.0.1",
    ]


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
    """Run one command in the guest; return (rc, stdout). STDIN is text for the command."""
    proc = ssh_result(ssh_port, key_path, *remote, user=user, timeout=timeout, stdin=stdin)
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
    if state["enabled"]:
        return None
    return f"--secure-boot, but the {phase} system does not run with Secure Boot on: " + (
        state.get("error") or f"SecureBoot is {state['value']}"
    )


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
    "echo '--- network'; ip -br addr 2>&1; cat /proc/net/dev; "
    "command -v curl >/dev/null && timeout 30 curl -s -o /dev/null -w 'ghcr.io %{http_code} in %{time_total}s\\n' https://ghcr.io/v2/; "
    "echo '--- journal tail'; journalctl -b --no-pager -o short-monotonic -n 400 2>&1 "
    "| grep -vE 'audit|xfwl4::core::cursor' | tail -n 40; true"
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


def root_shell(args):
    """root(command, timeout) in the guest over SSH: (rc, output), or (1, "no answer") on a timeout."""

    def root(command, timeout=120):
        try:
            return ssh_run(args.ssh_port, args.ssh_key, command, user="root", timeout=timeout)
        except subprocess.TimeoutExpired:
            return 1, "no answer"

    return root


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
    after_boot("switch", "candidate")
    rc, log = root("bootc rollback 2>&1", timeout=300)
    if rc != 0:
        raise DriverError(f"bootc rollback failed: {log[-1500:]}")
    reboot_to(baseline)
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
            print(
                f"boot {boot}: qemu OVMF swtpm={'on' if args.tpm else 'off'} {net} input={frontend} "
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
                    print("  probe seed-migrate: io.tunaos.Install.Migrate moves the live root to the target disk")
                    print("  probe seed-reboot: the target disk starts without the medium and keeps the live file")
                    print("  probe seed-switch-rollback: bootc switch and bootc rollback keep the live file")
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
    seed_records = []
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

        try:
            wait_ssh(args.ssh_port, args.ssh_key, vm=vm, progress=boot_progress)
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
        if type_disk_passphrase(qmp, shots / f"{boot}-unlock-probe.ppm"):
            typed_at[0] = time.monotonic()
            shot(f"unlock-typed-{int(typed_at[0]) % 100000}")

    def unlock():
        """A no-TPM install asks for the disk passphrase at every boot."""
        if args.tpm:
            if not tpm_fallback:
                keys = getattr(args, "recovery_key_candidates", None) or [getattr(args, "recovery_key", None)]
                tpm_fallback.append(TpmFallback(keys, time.monotonic()))
            if tpm_fallback[0].step(qmp, shots / f"{boot}-unlock-probe.ppm", time.monotonic()):
                shot(f"unlock-recovery-key-{tpm_fallback[0].typed}")
                # The TPM opened the first installed boot and not this one.
                # Both lanes of tromso:kde asked, and the CD-ROM lane passed
                # (run 50838111534, tunaOS#5927).
                if stage_results and stage_results[-1].get("id") == "switch-rollback":
                    stage_results[-1]["disk-passphrase-asked"] = True
            return
        type_passphrase()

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
        # finish() makes a `todo` record a code of its own, as in stage 7.
        return finish(evidence, boot, stage_results, a11y=a11y, code=1 if record["status"] == "fail" else 0)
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
    fault = secure_boot_fault(args, boot, "installed")
    if fault:
        stage_results.append({"id": "first-boot-setup", "status": "fail", "error": fault, "guest": proof})
        return finish(evidence, boot, stage_results, a11y=a11y, code=1)
    # The install made the account: log in as it. On a GNOME or Pantheon
    # cell the first-boot app makes the account, except Snapper GNOME, whose
    # installer carries the user page (tunaOS#5661).
    if installer_made_account(app, args.cell):
        result = installer_account_login(args, shot, qmp, proof)
        result = apply_el10_cmdline_check(args, result)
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
        first_boot = "" if done else first_boot_diagnostics(args)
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
        result = apply_el10_cmdline_check(args, result)
        if first_boot:
            result["first-boot-diagnostics"] = first_boot
        if dark:
            result["error"] = "5-session: the screen is blank"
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
    # Stage 7: bootc switch plus rollback (Utah phase rules).
    if not args.candidate:
        stage_results.append(
            {"id": "switch-rollback", "status": "todo", "note": "no --candidate digest given"}
        )
        return finish(evidence, boot, stage_results, a11y=a11y, code=0)
    record = {"id": "switch-rollback", "status": "fail", "baseline": digest}
    stage_results.append(record)

    def picture(name, system):
        if greeter_shot(args, shot, f"7-{name}", record)[1]:
            raise DriverError(f"7-{name}: the screen of the {system} is blank")

    try:
        switch_and_roll_back(args, root, out, digest, record, unlock, picture)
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


# The account the first-boot setup makes (and the login the harness drives).
E2E_USER, E2E_PASSWORD = "tester", "tunae2epassword25"


# Runs a command as a user, from root over SSH. freedesktop-sdk builds
# util-linux with -Dbuild-runuser=disabled, so the BuildStream images
# (ohio:tuna) have no runuser: stage 5's AT-SPI dump got "runuser: command not
# found" and the first-boot app was never driven (run 48678087627). setpriv
# comes from the same util-linux on those images.
AS_USER = (
    'as_user() { u_="$1"; shift; if command -v runuser >/dev/null 2>&1; '
    'then runuser -u "$u_" -- "$@"; else setpriv --reuid="$u_" --regid="$(id -g "$u_")" '
    '--init-groups --reset-env -- "$@"; fi; }; '
)

# Why the first login did not start a session (gurnard:pantheon run 46112524928:
# the greeter showed "Tester" and stayed after the password). Printed over SSH to
# the installed system: sessions, the account and the TYPE of its password hash
# (the first four characters, never the hash), the home directory, the display
# manager and PAM journal, the greeter logs, SELinux denials and the session
# error log of the user.
LOGIN_DIAGNOSTICS = (
    "echo '--- sessions'; loginctl list-sessions --no-legend 2>&1; "
    f"echo '--- account'; getent passwd {E2E_USER} 2>&1; "
    f"getent shadow {E2E_USER} 2>&1 | cut -d: -f2 | cut -c1-4; "
    f"ls -ld /var/home/{E2E_USER} /home/{E2E_USER} 2>&1; "
    "echo '--- display manager'; "
    "journalctl -b --no-pager -o short-monotonic -u lightdm -u gdm -u sddm 2>&1 | tail -n 60; "
    "echo '--- greeter logs'; ls /var/log/lightdm 2>&1; "
    "tail -n 40 /var/log/lightdm/lightdm.log /var/log/lightdm/seat0-greeter.log "
    "/var/log/lightdm/x-0-greeter.log /var/log/lightdm/seat0-greeter-session.log 2>&1; "
    # lightdm rotates its logs to *.old when it restarts. After a failed login
    # systemd restarts lightdm.service, so the log of the failed session is the
    # .old one (bonito:xfce run 47052226564 had only the new greeter's log).
    "tail -n 80 /var/log/lightdm/lightdm.log.old /var/log/lightdm/seat0-greeter.log.old "
    "/var/log/lightdm/x-0.log.old 2>&1; "
    # A hostname change after X started breaks the X authority of the session
    # (bonito:xfce run 47052226564: bonito became ip-10-0-2-15.ec2.internal).
    "echo '--- hostname'; hostnamectl 2>&1 | head -n 4; "
    "journalctl -b --no-pager -o short-monotonic 2>&1 | grep -iE 'hostname|hostnamed' | tail -n 20; "
    # accounts-daemon logs the adduser and useradd it runs (flounder-sid run
    # 47052226564: "Failed to run adduser: Child process exited with code 71").
    "echo '--- accounts-daemon'; "
    "journalctl -b --no-pager -o short-monotonic -u accounts-daemon 2>&1 | tail -n 40; "
    "echo '--- auth'; "
    "journalctl -b --no-pager -o short-monotonic 2>&1 | grep -iE 'pam_|unix_chkpwd|accounts-daemon|lightdm.*(auth|login|session)|authentication' | tail -n 40; "
    "echo '--- selinux'; getenforce 2>&1; ausearch -m avc,user_avc -ts boot 2>&1 | tail -n 20; "
    f"echo '--- session errors'; tail -n 40 /var/home/{E2E_USER}/.xsession-errors "
    f"/home/{E2E_USER}/.xsession-errors 2>&1; "
    "echo '--- keyboard'; localectl status 2>&1; "
    # Which session did lightdm start, and from which configuration (gurnard:pantheon
    # run 46118111450: the user session ended at once with no DISPLAY).
    "echo '--- lightdm session choice'; "
    "grep -nE 'Greeter requests|Starting session|Session pid=[0-9]+: (Started|Running)|Failed to find session|Wayland|wayland|Seat seat0: (Starting|Switching)' "
    "/var/log/lightdm/lightdm.log 2>&1 | tail -n 40; "
    "echo '--- lightdm config'; cat /etc/lightdm/lightdm.conf /etc/lightdm/lightdm.conf.d/*.conf "
    "/usr/share/lightdm/lightdm.conf.d/*.conf 2>&1 | grep -v '^#' | grep -v '^$' | head -n 60; "
    "lightdm --show-config 2>&1 | head -n 60; "
    "echo '--- session files'; ls -l /usr/share/xsessions /usr/share/wayland-sessions /etc/X11/Xsession /usr/etc/X11 2>&1; "
    "grep -H -E '^(Type|Exec|TryExec)=' /usr/share/xsessions/*.desktop /usr/share/wayland-sessions/*.desktop 2>&1; "
    "echo '--- user session defaults'; cat /var/lib/AccountsService/users/tester 2>&1; "
    f"cat /var/home/{E2E_USER}/.dmrc 2>&1; ls -ld /var/home /home 2>&1; "
    "echo '--- x server'; tail -n 25 /var/log/lightdm/x-0.log 2>&1; true"
)


# Does the account exist? getent exits 0 for yes and 2 for no.
ACCOUNT_PROBE = f"timeout 20 getent passwd {E2E_USER}"

# The short form of LOGIN_DIAGNOSTICS for an annotation: (label, command) in the
# order of use, because failed_lane_log.py shows only the start. The password
# line is the first four characters of the field, never the hash.
LOGIN_SUMMARY_FACTS = (
    ("seat0", "timeout 20 loginctl list-sessions --no-legend | grep -w seat0"),
    ("account", ACCOUNT_PROBE),
    ("password type", f"timeout 20 getent shadow {E2E_USER} | cut -d: -f2 | cut -c1-4"),
    ("home", f"timeout 20 ls -ld /home/{E2E_USER} /var/home/{E2E_USER} 2>&1"),
    ("nsswitch", "timeout 20 grep '^passwd' /etc/nsswitch.conf 2>&1"),
    ("account file", f"timeout 20 grep -ls '^{E2E_USER}:' /etc/passwd /var/lib/extrausers/passwd"),
    (
        "AccountsService",
        (
            "timeout 20 busctl call org.freedesktop.Accounts /org/freedesktop/Accounts "
            "org.freedesktop.Accounts ListCachedUsers 2>&1"
        ),
    ),
    ("gdm config", "timeout 20 grep -E '^[[:space:]]*(AutomaticLogin|InitialSetup)' /etc/gdm3/custom.conf 2>&1"),
)
# Printed last: the longest part. The root logins of this harness write pam_
# lines of sshd and systemd-user that would fill the tail, and so do the audit
# copies of each PAM step (run 51566245507).
LOGIN_SUMMARY_JOURNAL = (
    "journal, newest first",
    (
        "timeout 20 journalctl -b --no-pager -o short-monotonic 2>&1 | grep -E 'gdm|pam_' "
        "| grep -vE 'sshd|systemd-user.*user root| audit(\\[[0-9]+\\])?: ' | tail -n 8 | tac | cut -c1-200"
    ),
)
LOGIN_SUMMARY = "".join(
    f"out=$({command}); echo \"{label}: ${{out:-none}}\"; "
    for label, command in (*LOGIN_SUMMARY_FACTS, LOGIN_SUMMARY_JOURNAL)
)


# The facts of a btrfs seed medium (tunaOS#4908), one "@@ NAME" line before
# each. It only looks: seed_migrate_record migrates. medium-seed-zram runs
# in the initrd, so its unit can be gone after switch-root; the journal has it.
SEED_PROBE = (
    'r() { if [ "$(id -u)" = 0 ]; then "$@"; else sudo -n "$@"; fi; }; '
    "echo '@@ seed-dev'; cat /run/medium-seed-dev 2>/dev/null; "
    "echo '@@ seed-zram'; cat /run/medium-seed-zram 2>/dev/null; "
    "echo '@@ findmnt'; for m in /var /sysroot; do "
    'findmnt -n -o TARGET,SOURCE,FSTYPE,OPTIONS -T "$m" 2>&1; done; '
    "echo '@@ btrfs-show'; r btrfs filesystem show 2>&1; "
    "echo '@@ units'; systemctl show --no-pager -p Id,LoadState,ActiveState,SubState,Result,ConditionResult "
    "medium-seed-zram.service medium-live-root.service medium-migrate.socket 2>&1; "
    "echo '@@ journal'; r journalctl -b --no-pager -u medium-seed-zram -u medium-live-root 2>&1 | tail -30; "
    "echo '@@ check'; r /usr/libexec/medium-migrate-btrfs --check 2>&1; rc=$?; "
    "echo '@@ check-exit'; echo $rc"
)


def seed_facts(output):
    """{name: text} of the sections that SEED_PROBE printed."""
    facts, name = {}, None
    for line in output.splitlines():
        if line.startswith("@@ "):
            name = line[3:].strip()
            facts[name] = []
        elif name is not None:
            facts[name].append(line)
    return {name: "\n".join(lines).strip() for name, lines in facts.items()}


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


# The migration of --btrfs-migrate (tunaOS#4908). The guest script stops the
# call at MIGRATE_LIMIT; the SSH limit is for a guest that no longer answers.
MIGRATE_PROBE = Path(__file__).with_name("migrate_probe.sh").read_text()
MIGRATE_LIMIT = 1800
MIGRATE_SSH_LIMIT = MIGRATE_LIMIT + 300
MIGRATE_DIAGNOSTICS = (
    "echo '@@ journal'; sudo -n journalctl -b --no-pager -u medium-migrate.service 2>&1 | tail -n 50; "
    "echo '@@ kernel'; sudo -n journalctl -b -k --no-pager 2>&1 | grep -i btrfs | tail -n 50; true"
)


def migrate_replies(text):
    """(replies of Run, the other lines) of what the Varlink client printed."""
    replies, other = [], []
    for line in text.splitlines():
        # varlinkctl --more puts a record separator (0x1e) before each reply.
        line = line.strip("\x1e \t")
        try:
            reply = json.loads(line)
        except ValueError:
            reply = None
        if isinstance(reply, dict) and set(reply) == {"step", "progress"}:
            replies.append(reply)
        elif line:
            other.append(line)
    return replies, "\n".join(other)


def stats_devices(text):
    """The device names in the output of `btrfs device stats PATH`.

    That command opens only PATH. `btrfs filesystem show PATH` opens every btrfs
    mount and stops at one that another file system covers: "not a btrfs
    filesystem: /usr" hid a good root in run 51502784899. A missing device has
    no path, and its name is devid:N."""
    return re.findall(r"^\[(.*)\]\.write_io_errs\s", text, re.MULTILINE)


def migrate_problems(facts, replies, output, sprout):
    """The checks of the migration that failed, in words; [] when it worked."""
    if "problem" in facts:
        return [f"no migration started: {facts['problem']}"]
    problems = []
    status = facts.get("run-exit")
    if status in ("124", "137"):
        problems.append(f"Run did not end in {MIGRATE_LIMIT} s")
    elif status != "0":
        problems.append(f"Run exited {status or 'with no status'}: {output[-500:] or 'no message'}")
    last = replies[-1] if replies else None
    if last != {"step": "done", "progress": 100}:
        problems.append(f"the last reply is not step done at 100: {last}")
    devices = stats_devices(facts.get("devices-after", ""))
    if len(devices) != 1 or devices[0] not in facts.get("mapper", "").split():
        problems.append(
            f"the live root must have exactly one device, the target mapper; it has: {', '.join(devices) or 'none'}"
        )
    if f"/dev/zram{sprout.get('seed-zram')}" in devices:
        problems.append("the zram device is still in the live root")
    if sprout.get("seed-dev") in devices:
        problems.append("the seed is still in the live root")
    for name, what in (("sha", "the marker file has another sha256"), ("boot-id", "the boot_id changed")):
        before, after = facts.get(f"{name}-before"), facts.get(f"{name}-after")
        if not before or before != after:
            problems.append(f"{what}: {before or 'none'} before, {after or 'none'} after")
    if facts.get("write-exit") != "0":
        problems.append("a new file below /var cannot be written and synced")
    # The guest runs the finish step only after a Run that worked.
    if status == "0" and facts.get("finish-exit") != "0":
        problems.append(
            f"medium-migrate-finish exited {facts.get('finish-exit') or 'with no status'}: "
            f"{facts.get('finish', '')[-500:] or 'no message'}"
        )
    return problems


def seed_migrate_record(args, sprout):
    """The `seed-migrate` record: move the live root to the target disk.

    SPROUT is the seed-sprout record. sudo, because the service asks polkit
    about any other user, and an SSH session is no active local session.
    A timeout or an SSH failure is a failed record, never an exception."""
    start, stopped = time.monotonic(), None
    lane = "tpm" if getattr(args, "tpm", False) else "no-tpm"
    command = f"sudo -n bash -c {shlex.quote(MIGRATE_PROBE)} migrate-probe {MIGRATE_LIMIT} {lane} 2>&1"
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
    problems = [stopped] if stopped else migrate_problems(facts, replies, output, sprout)
    record = {
        "id": "seed-migrate",
        "status": "fail" if problems else "pass",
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


# The last word of the reboot probe: an answer without it was cut short.
REBOOT_PROBE_END = "complete"
REBOOT_PROBE_ATTEMPTS = 5
REBOOT_PROBE_PAUSE = 10
# Seconds. One attempt is longer than the sum of the limits inside the probe.
REBOOT_PROBE_ATTEMPT_LIMIT = 200
REBOOT_PROBE_LIMIT = 480


def reboot_probe(marker):
    """The command that reads the migrated system after its restart, as "@@ NAME" sections.

    It only looks. "btrfs-show", "btrfs-exit" and the sections after "sha" are
    not judged: they say why a judged one is wrong. No section may be named id, status or error, which
    are keys of the record."""
    return (
        f"m={shlex.quote(marker)}; "
        't() { timeout -k 2 "$@" 2>&1; }; '
        # An ls without -Z, or a path that is absent, takes the second form.
        'l() { timeout -k 2 5 ls -ldZ -- "$1" 2>/dev/null || t 5 ls -ld -- "$1"; }; '
        "echo '@@ cmdline'; cat /proc/cmdline; "
        "echo '@@ boot-id'; cat /proc/sys/kernel/random/boot_id; "
        "echo '@@ root-fstype'; t 5 findmnt -n -o FSTYPE /sysroot; "
        "stats=$(t 20 btrfs device stats /sysroot); rc=$?; "
        "echo '@@ devices'; echo \"$stats\"; "
        "echo '@@ devices-exit'; echo $rc; "
        "show=$(t 20 btrfs filesystem show --raw /sysroot); rc=$?; "
        "echo '@@ btrfs-show'; echo \"$show\"; "
        "echo '@@ btrfs-exit'; echo $rc; "
        "echo '@@ chain'; for d in $(echo \"$stats\" | sed -n 's/^\\[\\(.*\\)\\]\\.write_io_errs .*/\\1/p'); do "
        't 10 lsblk -nrspo NAME,TYPE,FSTYPE,UUID "$d"; done; '
        'out=$(t 20 sha256sum -- "$m"); rc=$?; sum=; [ $rc != 0 ] || { sum=${out%% *}; out=; }; '
        "echo '@@ sha'; echo \"$sum\"; "
        "echo '@@ marker-exit'; echo $rc; "
        "echo '@@ marker-error'; echo \"$out\"; "
        # A copy in another directory: the live /var was not the installed one.
        "echo '@@ marker-found'; t 20 find /sysroot/ostree/deploy -maxdepth 6 -name \"${m##*/}\" -print | head -n 5; "
        "echo '@@ user'; t 5 id; "
        "echo '@@ path'; echo \"$PATH\"; "
        "echo '@@ selinux'; if command -v getenforce >/dev/null; then t 5 getenforce; else echo 'no getenforce'; fi; "
        "echo '@@ mounts'; for p in /sysroot /var /var/tmp; do "
        't 5 findmnt -n -o TARGET,SOURCE,FSTYPE,OPTIONS -T "$p"; done; '
        "echo '@@ files'; l \"$m\"; l /var/tmp; for f in /var/tmp/medium-migrate-marker.*; do "
        '[ ! -e "$f" ] || [ "$f" = "$m" ] || l "$f"; done; '
        "echo '@@ system-state'; t 5 systemctl is-system-running; "
        # Journal lines start with "[" in this format; the errors of
        # journalctl itself do not, and stay in.
        "echo '@@ journal'; t 10 journalctl -b --no-pager -o short-monotonic "
        "| grep -iE 'btrfs|avc:|^[^[ ]' | tail -n 20 | cut -c1-300; "
        f"echo '@@ end'; echo {REBOOT_PROBE_END}"
    )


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


def last_section(facts):
    return next(reversed(facts), "none")


def short_hash(value):
    return (value or "none")[:12]


def reboot_summary(facts, probe, migrated):
    """The short facts of a failed restart, most useful first: failed_lane_log.py shows only the start."""
    if not probe:
        return "probe: not run"

    def said(name, limit=200):
        return "; ".join(facts.get(name, "").split("\n"))[:limit] or "none"

    devices = stats_devices(facts.get("devices", ""))
    devices_exit = facts.get("devices-exit") or "not read"
    return "\n".join((
        f"probe: {probe['attempts']} attempts, SSH status {probe['ssh-status']}, last section {last_section(facts)}",
        f"devices: {', '.join(devices)[:200] or 'none'}; exit {devices_exit}"
        + ("" if devices_exit == "0" else f": {said('devices')}"),
        f"chain: {said('chain', 300)}",
        (
            f"marker: exit {facts.get('marker-exit') or 'not read'}: {said('marker-error')}; "
            f"sha256 {short_hash(migrated.get('sha-before'))} live, {short_hash(facts.get('sha'))} now"
        ),
        f"marker found at: {said('marker-found', 300)}",
        f"live mounts: {'; '.join(migrated.get('live-mounts', '').split(chr(10)))[:300] or 'none'}",
        f"SELinux: {said('selinux')}",
        f"mounts now: {said('mounts', 400)}",
        f"btrfs filesystem show: exit {facts.get('btrfs-exit') or 'not read'}",
    ))


def seed_reboot_problems(facts, migrated):
    """The checks of the restart that failed, in words; [] when it worked."""
    problems = []
    cmdline = facts.get("cmdline", "").split()
    if not cmdline:
        problems.append("the kernel command line was not read")
    elif "tunaos.live" in cmdline:
        problems.append("this is still the live system: tunaos.live is on the kernel command line")
    if facts.get("root-fstype") != "btrfs":
        problems.append(f"/sysroot is {facts.get('root-fstype') or 'not read'}, not btrfs")
    stats = facts.get("devices", "")
    devices = stats_devices(stats)
    if len(devices) != 1 or facts.get("devices-exit") != "0":
        problem = f"the root must have exactly one device; it has: {', '.join(devices) or 'none'}"
        if facts.get("devices-exit") != "0":
            errors = "; ".join(line for line in stats.splitlines() if not line.startswith("["))
            problem += f" (btrfs exit {facts.get('devices-exit') or 'not read'}: {errors[:200] or 'no message'})"
        problems.append(problem)
    # The seed left with the medium: were it still a device, it would have no path.
    if any(device.startswith("devid:") for device in devices) or "missing" in stats:
        problems.append("btrfs says that a device of the root is missing")
    if any(device.startswith("/dev/zram") for device in devices):
        problems.append("a zram device is still in the root")
    chain = [line.split() for line in facts.get("chain", "").splitlines() if line.strip()]
    luks = migrated.get("luks-uuid")
    if not (luks and chain and "crypt" in chain[0] and any(c[-2:] == ["crypto_LUKS", luks] for c in chain)):
        problems.append(f"the root is not on the LUKS volume {luks or '(no UUID read)'} of the migration")
    if not facts.get("boot-id") or facts["boot-id"] == migrated.get("boot-id-before"):
        problems.append(f"the boot_id does not show a restart: {facts.get('boot-id') or 'none'}")
    if not facts.get("sha") or facts["sha"] != migrated.get("sha-before"):
        problems.append(
            f"the file written live has another sha256: {short_hash(migrated.get('sha-before'))} live, "
            f"{short_hash(facts.get('sha'))} now"
        )
    return problems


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


TPM_ASKED = "the system asked for the disk passphrase: the TPM did not unlock the disk"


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
    try:
        try:
            ssh_run(args.ssh_port, args.ssh_key, "sudo systemctl poweroff", timeout=30)
        except (subprocess.TimeoutExpired, OSError):
            pass  # The guest goes away under the command.
        restart_from_disk()
        installed, proof = wait_installed_system(args, shot, unlock=unlock)
        if installed:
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


def seed_switch_rollback_record(args, migrated, shot, unlock):
    """The `seed-switch-rollback` record: `bootc switch` and `bootc rollback` on the migrated disk.

    It runs after a passed seed-reboot. Each restart must start the right
    digest, keep the file that was written live and, on a TPM lane, show no
    passphrase prompt. A failure is a failed record, never an exception. It
    proves `bootc switch`, not `bootc upgrade`."""
    record = {"id": "seed-switch-rollback", "status": "fail"}
    if not getattr(args, "candidate", None):
        return {**record, "status": "todo", "note": "no --candidate digest given"}
    start, asked, root = time.monotonic(), False, root_shell(args)

    def after_boot(name, system):
        nonlocal asked
        shot(f"seed-{name}")
        asked = unlock.boot_asked()
        if asked:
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

    try:
        rc, status = root("bootc status --format=json")
        if rc != 0:
            raise DriverError(f"bootc status failed: {status[-500:]}")
        record["baseline"] = bootc_digest(status)
        switch_and_roll_back(args, root, status, record["baseline"], record, unlock, after_boot)
        record["status"] = "pass"
    # LookupError, TypeError and AttributeError: a `bootc status` of another shape.
    except (
        DriverError, LookupError, TypeError, AttributeError, ValueError, subprocess.SubprocessError, OSError,
    ) as exc:
        record["error"] = str(exc)
        if not asked and unlock.boot_asked():
            asked = True
            record["error"] += f"; {TPM_ASKED}"
        shot("seed-switch-failed")
    if unlock.tpm:
        record.update(tpm_facts(args, asked, len(record.get("booted", [])) == 2))
    record["elapsed-seconds"] = round(time.monotonic() - start, 1)
    return record


def login_diagnostics(args):
    """The installed system's login state as text; never raises."""
    try:
        _, out = ssh_run(args.ssh_port, args.ssh_key, LOGIN_DIAGNOSTICS, user="root", timeout=90)
    except (subprocess.TimeoutExpired, OSError) as exc:
        return f"no answer: {exc}"
    return out


def picture_words(png):
    """The OCR words of a picture, at most 200 characters; never raises."""
    if png is None:
        return "no picture"
    try:
        return ocr_fallback.page_text(ocr_fallback.words(png))[:200] or "none"
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        return f"not read: {exc}"[:200]


def login_summary(args, pictures):
    """The short facts of a login without a session, most useful first; never raises.

    `pictures` maps a name to a picture path. Their words stand before the
    journal, which the cut in failed_lane_log.py may shorten.
    """
    try:
        _, out = ssh_run(
            args.ssh_port, args.ssh_key, LOGIN_SUMMARY, user="root", timeout=20 * LOGIN_SUMMARY.count("timeout 20 ") + 30
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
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
    except (subprocess.TimeoutExpired, OSError):
        rc = None
    verdict = {0: "exists", 2: "does not exist"}.get(rc, "could not be checked")
    return f"the account {E2E_USER} {verdict}"


# The processes that make a desktop of its environment, by flavor. A session of
# the user with only the compositor is wallpaper (gurnard:pantheon run
# 46122173243: gala and a lone '+', no wingpanel, no dock). Matched against the
# full command lines of the user's processes.
# brussels:xfce run 46211400923 passed stage 6 with GNOME Shell on the screen
# (tester's installed session was GNOME's, the tour dialog showing): an XFCE
# cell needs the XFCE panel.
# sailfin:cosmic run 47052226564 passed stage 6 with only the wallpaper on the
# screen (usb-6-desktop-status.png): no top panel, no dock. cosmic-panel draws
# both (yellowfin:cosmic of the same run: "Workspaces", "Applications", the
# clock and the dock).
SHELL_PROCESSES = {
    "pantheon": ("io.elementary.wingpanel", "io.elementary.dock"),
    "xfce": ("xfce4-panel",),
    "xfce-nvidia": ("xfce4-panel",),
    "cosmic": ("cosmic-panel",),
    "cosmic-hwe": ("cosmic-panel",),
    "cosmic-nvidia": ("cosmic-panel",),
}

# A login over SSH may get no logind session, and then no XDG_RUNTIME_DIR:
# tromso:kde's sshd registers none (run 48680910185: `loginctl` listed only
# the autologin session, "$XDG_RUNTIME_DIR not defined"), so the stamp lookup
# read /tuna-installer-ready and stage 1 failed with the installer running.
# Every command that reads the user's runtime dir starts with this.
RUNTIME_DIR = 'export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"; '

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


# What the user's session says when its shell did not start.
SHELL_DIAGNOSTICS = (
    AS_USER +
    f"echo '--- processes'; ps -u {E2E_USER} -o pid=,args= 2>&1 | cut -c1-140; "
    f"echo '--- user journal'; journalctl _UID=$(id -u {E2E_USER}) -b --no-pager -o short-monotonic 2>&1 | tail -n 80; "
    f"echo '--- failed user units'; as_user {E2E_USER} env XDG_RUNTIME_DIR=/run/user/$(id -u {E2E_USER}) "
    "systemctl --user --no-pager --failed 2>&1; "
    f"echo '--- session errors'; tail -n 40 /var/home/{E2E_USER}/.xsession-errors 2>&1; "
    # A Rust shell component that panics exits 101 and its session restarts it,
    # so the tail above holds only the restarts: wolffish:cosmic's cosmic-panel
    # (run 47905867282) left no panic text in it. Search the whole boot's user
    # journal for the panic, and list core dumps for the components that abort.
    f"echo '--- rust panics'; journalctl _UID=$(id -u {E2E_USER}) -b --no-pager -o short-monotonic 2>&1 "
    "| grep -B2 -A20 -E 'panicked|RUST_BACKTRACE' | head -n 150; "
    "echo '--- core dumps'; if command -v coredumpctl >/dev/null 2>&1; then "
    "coredumpctl list --no-pager --no-legend 2>&1 | tail -n 10; "
    "coredumpctl info --no-pager 2>&1 | head -n 60; "
    "else echo 'no coredumpctl'; fi; true"
)


# What the PICTURE of a Pantheon desktop holds (gurnard:pantheon run 46122173243:
# wallpaper and a lone '+', every shell process running). The top bar shows the
# clock of wingpanel-indicator-datetime; the dock shows its launchers as coloured
# icons on a translucent grey panel. The dock is the GTK4 io.elementary.dock: its
# AT-SPI tree names no launcher (run 46167189245: one node, "!", beside five icons
# on the screen), so the launchers are counted in the pixels.
MIN_DOCK_LAUNCHERS = 3
DOCK_BAND_TOP = 0.89  # the dock sits in the bottom 11% of the screen


def _panel(r, g, b):
    return max(r, g, b) >= 110 and max(r, g, b) - min(r, g, b) <= 30


def _icon(r, g, b):
    return max(r, g, b) >= 120 and max(r, g, b) - min(r, g, b) >= 70


def _runs(flags, gap, width):
    """(start, end) of runs of True in flags, bridging gaps shorter than `gap`
    and keeping runs at least `width` wide."""
    runs, start, last, idle = [], None, 0, 0
    for i, flag in enumerate([*flags, *([False] * (gap + 1))]):
        if flag:
            start = i if start is None else start
            last, idle = i, 0
        elif start is not None:
            idle += 1
            if idle >= gap:
                if last - start + 1 >= width:
                    runs.append((start, last))
                start = None
    return runs


def dock_icon_count(png):
    """Launcher icons on the dock panel of the screenshot: coloured blobs inside
    the widest grey band of the bottom strip. 0 when there is no dock, None when
    there is no ffmpeg to read the pixels."""
    if not shutil.which("ffmpeg"):
        return None
    try:
        header = Path(png).read_bytes()[16:24]
        width, height = int.from_bytes(header[:4], "big"), int.from_bytes(header[4:], "big")
        top = int(height * DOCK_BAND_TOP)
        band = height - top
        raw = subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-i", str(png), "-vf", f"crop={width}:{band}:0:{top},format=rgb24",
             "-f", "rawvideo", "-"],
            check=True, capture_output=True, timeout=60,
        ).stdout
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
        return None
    if len(raw) != width * band * 3:
        return None
    pixels = [raw[i:i + 3] for i in range(0, len(raw), 3)]
    columns = [pixels[x::width] for x in range(width)]
    grey = [sum(_panel(*c) for c in col) >= 4 for col in columns]
    panels = _runs(grey, 20, 1)
    if not panels:
        return 0
    left, right = max(panels, key=lambda r: r[1] - r[0])
    coloured = [sum(_icon(*c) for c in columns[x]) >= 6 for x in range(left, right + 1)]
    return len(_runs(coloured, 6, 10))


def top_bar_clock(png):
    """True when the top strip of the screenshot reads a clock, False when it
    does not, None when there is no OCR or no ffmpeg to say."""
    import ocr_fallback

    if not ocr_fallback.ocr_available() or not shutil.which("ffmpeg"):
        return None
    # The whole strip first. marlin:pantheon (installer run 47546954639, both
    # boots): over that wallpaper's stars the whole strip read as noise, though
    # the picture shows "Sat, Dec 5 17:59". Then the centred clock alone,
    # inverted to dark on light: it reads the time there, and still nothing on
    # the wallpaper-and-'+' picture of run 46122173243.
    reads = (("topbar", "crop=iw:40:0:0,scale=iw*3:-1,format=gray"),
             ("topbar-centre", "crop=iw*0.4:30:iw*0.3:0,scale=iw*3:-1,format=gray,negate"))
    for suffix, crop in reads:
        strip = Path(png).with_name(Path(png).stem + f"-{suffix}.png")
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", str(png), "-vf", crop, str(strip)],
                check=True, timeout=60,
            )
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
            return None
        if re.search(r"\b\d{1,2}[:.]\d{2}\b", ocr_fallback.ocr_text(strip, psm="7")):
            return True
    return False


# Rows inside cosmic-panel's bar, above and below its text. In run 50838111534
# at least 98% of each was the bar's colour on yellowfin:cosmic, and at most 5%
# of each was one colour on sailfin:cosmic, which showed only its wallpaper.
PANEL_ROWS = (1, 3, 5, 29)
PANEL_SHARE = 0.75


def cosmic_panel(png):
    """True when a bar of one colour spans the top of the screenshot, False when
    it does not, None when the picture cannot be read."""
    try:
        raw = ocr_fallback.raw_rgb(png) if png else b""
    except (subprocess.SubprocessError, OSError):
        return None
    if len(raw) != SCREEN_W * SCREEN_H * 3:
        return None
    rows = [raw[y * SCREEN_W * 3:(y + 1) * SCREEN_W * 3] for y in PANEL_ROWS]
    # The median of the first row: the bar's colour, whatever the theme.
    bar = [sorted(rows[0][channel::3])[SCREEN_W // 2] for channel in range(3)]
    return all(
        sum(all(abs(row[i + c] - bar[c]) <= 6 for c in range(3)) for i in range(0, len(row), 3))
        >= SCREEN_W * PANEL_SHARE
        for row in rows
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


def missing_shell(flavor, processes):
    """The shell processes of the flavor that are not in the process list."""
    return [name for name in SHELL_PROCESSES.get(flavor, ()) if name not in processes]


# The "Select a language" page of cosmic-initial-setup on the installed system
# (tunaOS#4517: skipjack:cosmic, iso-builder run 43167831576, had an empty list
# and a disabled Next). The app starts for a normal user too, unless one of the
# done markers exists. The build gate (verify-locales.sh) counts locales in the
# image; only this reads the page.
COSMIC_FLAVORS = ("cosmic", "cosmic-hwe", "cosmic-nvidia")
# The app always adds the current LANG as a row, so one row proves no list.
MIN_LANGUAGE_ROWS = 3
# The pages before it are accessibility and, with a Wi-Fi device, Wi-Fi.
LANGUAGE_PAGE_PRESSES = 4
LANGUAGE_PAGE_LOOKS = 12
# The left edge at mid height: no panel, no dock and no setup window is there.
POINTER_REST = (0, SCREEN_H // 2)
# `locale -a` prints alias names in Latin-1, which ssh_run cannot decode: only
# ASCII goes through.
LANGUAGE_PROBE = (
    f"home=$(getent passwd {E2E_USER} | cut -d: -f6); "
    "names=$(timeout 20 locale -a 2>/dev/null); rc=$?; "
    "echo '@@ locale-a'; printf '%s\\n' \"$names\" | LC_ALL=C tr -cd '\\n\\040-\\176'; "
    "echo '@@ locale-a-exit'; echo \"$rc\"; "
    "echo '@@ localectl-locales'; timeout 20 localectl list-locales --no-pager 2>/dev/null | grep -c .; "
    "echo '@@ localectl-status'; timeout 20 localectl status 2>&1; "
    "echo '@@ done-markers'; for name in cosmic gnome; do "
    '[ -e "$home/.config/$name-initial-setup-done" ] && echo "$name-initial-setup-done"; done; '
    f"echo '@@ process'; pgrep -u {E2E_USER} -af cosmic-initial-setup; "
    "echo '@@ journal'; timeout 20 journalctl -b --no-pager -o short-monotonic 2>&1 "
    "| grep -F cosmic-initial-setup | tail -n 40; true"
)


def language_verdict(guest, page):
    """The `language-page` record from the LANGUAGE_PROBE text and the OCR facts.

    `page` is an ocr_fallback.language_page result, with `error` when the walk
    did not reach the page. A base without locales fails first: rows that OCR
    saw there are no list of languages."""
    facts = seed_facts(guest)
    names = [n.lower().replace(".utf-8", ".utf8") for n in facts.get("locale-a", "").split()]
    utf8 = [n for n in names if ".utf8" in n]
    answered = bool(names) and facts.get("locale-a-exit") == "0"
    count = facts.get("localectl-locales", "")
    record = {
        "utf8-locales": len(utf8) if answered else None,
        "localectl-locales": int(count) if count.isdigit() else None,
        "lang": evidence_checks.system_locale(facts.get("localectl-status")),
        "done-markers": facts.get("done-markers", "").split(),
        "process": facts.get("process", ""),
        "journal": facts.get("journal", ""),
        **page,
    }
    rows = page.get("rows")
    if answered and not any(n != "c.utf8" for n in utf8):
        status, reason = "fail", "locale -a lists no UTF-8 locale other than C.utf8"
    elif page.get("title") and rows is not None:
        status = "pass" if rows >= MIN_LANGUAGE_ROWS else "fail"
        reason = f"the page lists {rows} rows, {MIN_LANGUAGE_ROWS} or more prove a list"
    elif page.get("title"):
        status, reason = "unverified", "the page shows, but OCR found no button row below the list"
    elif "process" not in facts:
        status, reason = "unverified", page.get("error") or "the guest gave no answer to the probe"
    elif record["process"]:
        status, reason = "unverified", page.get("error") or "the walk did not reach the page"
    elif record["done-markers"]:
        status, reason = "unverified", f"the app does not run: {', '.join(record['done-markers'])} exists"
    else:
        status, reason = "unverified", "cosmic-initial-setup does not run"
    return {"status": status, "reason": reason, **record}


def same_page(text, other):
    """True when two OCR reads are of one page; the clock and noise may differ."""
    return difflib.SequenceMatcher(None, text, other, autojunk=False).ratio() >= 0.8


def walk_to_language_page(shot, qmp):
    """Press forward until the language page shows, and read it; never past it.

    Run 51401423203 lost the button after one press, on the Wi-Fi page: accent_button
    may not know the shade of a button below the pointer. So the pointer leaves the
    button after a press. A button that stays lost is pressed where it was last, on a
    readable page that showed twice in a row without one."""
    if not ocr_fallback.ocr_available():
        return {"title": False, "error": "no OCR on this host"}

    def look(name):
        png = shot(name)
        if png is None:
            return "", None, {"title": False}
        found = ocr_fallback.words(png)
        button = ocr_fallback.accent_button(ocr_fallback.raw_rgb(png), SCREEN_W, SCREEN_H)
        return ocr_fallback.page_text(found), button, ocr_fallback.language_page(found, button)

    presses = remembered = 0
    last_button = lost_text = None
    for step in range(LANGUAGE_PAGE_LOOKS):
        text, button, page = look(f"6-setup-{step:02d}")
        # A page that names a language may be the one whose title OCR missed:
        # a press there would leave it.
        may_press = not page["title"] and "language" not in text
        target = button if may_press else None
        if button is not None:
            last_button, lost_text = button, None
        elif not may_press or not ocr_fallback.readable(text):
            lost_text = None
        elif lost_text is not None and same_page(text, lost_text):
            target = last_button
        else:
            lost_text = text
        if presses == LANGUAGE_PAGE_PRESSES:
            target = None
        from_memory = target is not None and button is None
        print(
            f"language walk: look {step} button {button} remembered-press {from_memory} page {text[:80]!r}",
            file=sys.stderr,
        )
        if page["title"] or (button is not None and may_press and target is None):
            break
        if target is not None:
            presses += 1
            remembered += from_memory
            lost_text = None
            qmp.run(*click_at(*target, SCREEN_W, SCREEN_H))
            # A toolkit may handle the click and a move in one batch, with the
            # last pointer position: the button must see the release first.
            time.sleep(1)
            qmp.run(abs_move(*POINTER_REST, SCREEN_W, SCREEN_H))
        time.sleep(5)
    counts = {"presses": presses, "remembered-presses": remembered}
    if not page["title"]:
        error = f"the language page did not show after {presses} presses; last page: {text[:200] or 'no text'}"
        return {"title": False, **counts, "error": error}
    # The list may still load, so a short one is read again.
    for _ in range(3):
        _, _, again = look("6-language-page")
        if again["title"] and (again["rows"] or 0) >= (page["rows"] or 0):
            page = again
        if (page["rows"] or 0) >= MIN_LANGUAGE_ROWS:
            break
        time.sleep(5)
    return {**page, **counts}


def cosmic_language_page(shot, qmp, root):
    """The `language-page` record of a COSMIC session; never raises."""
    guest, page = "", {"title": False}
    try:
        _, guest = root(LANGUAGE_PROBE)
        if seed_facts(guest).get("process"):
            page = walk_to_language_page(shot, qmp)
    except (DriverError, OSError, subprocess.SubprocessError, ValueError, IndexError) as exc:
        page = {"title": False, "error": f"{type(exc).__name__}: {exc}"[:300]}
    return language_verdict(guest, page)


def add_language_page(result, language):
    """Put the record in the stage 6 result. Only a `fail` changes the stage."""
    result["language-page"] = language
    if language["status"] == "fail":
        result["status"] = "fail"
        error = f"the COSMIC language page: {language['reason']}"
        result["error"] = f"{result['error']}; {error}" if result.get("error") else error


# The first-run programs that covered 18 desktops of run 50838111534 (#6047).
# Matched against full command lines: pkill's process name stops at 15 letters.
FIRST_RUN_PROCESSES = r"(^|/)(gnome-tour|gnome-initial-setup|plasma-welcome|cosmic-initial-setup)( |$)"
# GNOME Shell's welcome dialog and DankMaterialShell's "What's new" are windows
# of the shell itself; Escape dismisses both.
ESCAPE_DESKTOPS = ("gnome", "tuna", "niri")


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


MAC_PROBE = (
    "echo SELINUX=$(getenforce 2>/dev/null || echo absent); "
    "echo APPARMOR=$(cat /sys/module/apparmor/parameters/enabled 2>/dev/null || echo absent); "
    "echo APPARMOR_PROFILES=$(cat /sys/kernel/security/apparmor/profiles 2>/dev/null | wc -l); "
    "echo APPARMOR_ENFORCING=$(grep ' (enforce)$' /sys/kernel/security/apparmor/profiles 2>/dev/null | wc -l); "
    "echo LSM=$(cat /sys/kernel/security/lsm 2>/dev/null || echo unknown)"
)


def mac_state(probe):
    """The mandatory access control of the installed system, from MAC_PROBE.

    Returns `{"module": "selinux"|"apparmor"|"none", "mode": ...}` plus the
    kernel's LSM list. SELinux counts by its mode (`Enforcing`, `Permissive`,
    `Disabled`). AppArmor requires an enforcing profile to count as enforcing;
    complain-only policies do not supply mandatory access control."""
    fields = {}
    for line in probe.splitlines():
        key, sep, value = line.strip().partition("=")
        if sep:
            fields[key] = value.strip()
    state = {"module": "none", "mode": "none", "lsm": fields.get("LSM", "unknown")}
    selinux = fields.get("SELINUX", "absent")
    if selinux in ("Enforcing", "Permissive", "Disabled"):
        state.update(module="selinux", mode=selinux)
    elif fields.get("APPARMOR", "absent").startswith("Y"):
        profiles = fields.get("APPARMOR_PROFILES", "0")
        enforcing_profiles = fields.get("APPARMOR_ENFORCING", "0")
        loaded = profiles.isdigit() and int(profiles) > 0
        enforcing = enforcing_profiles.isdigit() and int(enforcing_profiles) > 0
        if enforcing:
            state.update(module="apparmor", mode="Enforcing")
        elif not loaded:
            state.update(module="apparmor", mode="Permissive")
        # Loaded complain-only profiles leave the default none/none unchanged.
    return state


def user_session(sessions):
    """True when loginctl lists a session of the test user on a seat.

    `loginctl list-sessions --no-legend` rows read `SESSION UID USER SEAT ...`.
    A greeter session belongs to the display manager's own user (lightdm,
    gdm, sddm) and never counts: a login screen is no desktop."""
    for line in sessions.splitlines():
        fields = line.split()
        if len(fields) >= 4 and fields[2] == E2E_USER and fields[3].startswith("seat"):
            return True
    return False


def login_screen(sessions):
    """True when a greeter took the seat after the user's session started.

    Reads `loginctl list-sessions` rows: SESSION UID USER SEAT LEADER CLASS ...
    The first-boot setup is a greeter-class session as well. It starts before
    the user logs in and can stay listed behind the desktop (albacore:tuna,
    run 50838111534), so the order of the leader PIDs decides (#6047)."""
    user, greeter = 0, 0
    for line in sessions.splitlines():
        fields = line.split()
        if len(fields) < 6 or not fields[3].startswith("seat") or not fields[4].isdigit():
            continue
        if fields[2] == E2E_USER:
            user = max(user, int(fields[4]))
        elif fields[5].startswith("greeter"):
            greeter = max(greeter, int(fields[4]))
    return user > 0 and greeter > user


# Language and keyboard as the guest holds them: the files the install copies
# (systemd-firstboot --copy-locale/--copy-keymap), what localed reports, and the
# environment of the app that shows the pages (gnome-setup on the live medium,
# the first-boot app on the installed system). tunaOS#5064.
LOCALE_STATE = (
    "echo '--- cmdline'; tr ' ' '\\n' </proc/cmdline | grep -E '^locale\\.|^vconsole\\.|^rd\\.vconsole\\.'; "
    "for f in /etc/locale.conf /etc/vconsole.conf "
    "/etc/gnome-initial-setup/vendor.conf /usr/share/gnome-initial-setup/vendor.conf; do "
    'echo "--- $f"; cat "$f" 2>&1; done; '
    "echo '--- initramfs keymap (tunaOS#5090: the disk unlock prompt reads it there)'; "
    "for i in /usr/lib/modules/*/initramfs.img /boot/initramfs-* /boot/initrd.img-*; do "
    "[ -f \"$i\" ] || continue; echo \"$i\"; "
    "(lsinitrd \"$i\" 2>/dev/null || lsinitramfs \"$i\" 2>/dev/null) | grep -i -E 'vconsole|keymaps|/kbd' | head -20; done; "
    "echo '--- localectl'; localectl status 2>&1; "
    "echo '--- app environment'; "
    "for p in $(pgrep -f '^(/[^ ]*/)?(gnome-setup|gnome-initial-setup|io\\.elementary\\.initial-setup)( |$)'); do "
    "ps -o pid=,user=,args= -p $p | cut -c1-120; "
    "tr '\\0' '\\n' </proc/$p/environ 2>/dev/null | grep -E '^(LANG|LANGUAGE|LC_[A-Z]+)='; done; "
    "echo '--- session manager'; systemctl --user show-environment 2>&1 | grep -E '^(LANG|LC_[A-Z]+)='; true"
)


def locale_state(args, user):
    """The guest's language and keyboard state as text; never raises."""
    try:
        _, out = ssh_run(args.ssh_port, args.ssh_key, LOCALE_STATE, user=user, timeout=60)
    except (subprocess.TimeoutExpired, OSError) as exc:
        return f"no answer: {exc}"
    return out


# What the live medium ships for Flatpak (tunaOS#4115). Read-only commands:
# the record is evidence, never a verdict.
FLATPAK_STATE = (
    "echo '--- command -v rpak'; command -v rpak 2>&1 || echo 'rpak: not found'; "
    "echo '--- rpak contract'; cat /usr/share/tunaos/experience-contracts/rpak 2>&1; "
    "echo '--- flatpak version'; /usr/bin/flatpak --version 2>&1; "
    "echo '--- system remotes'; "
    "/usr/bin/flatpak remotes --system --columns=name,url,priority,options 2>&1; true"
)


def flatpak_state(args):
    """The live session's rpak and Flatpak facts as text; never raises."""
    try:
        rc, out = ssh_run(args.ssh_port, args.ssh_key, FLATPAK_STATE, timeout=60)
    except (subprocess.TimeoutExpired, OSError) as exc:
        return f"no answer: {exc}"
    # The script ends with `true`: another status is from ssh itself.
    return out if rc == 0 else f"no answer: ssh exit {rc}\n{out}"


# The stamp of a sandboxed frontend is not in $XDG_RUNTIME_DIR of the host:
# flatpak binds $XDG_RUNTIME_DIR of the sandbox to .flatpak/APP/xdg-run, and an
# older one to app/APP (installer-smoke.yml and e2e-installer-gui-checks.sh
# read the same three places). bonito:kde run 45601458778 failed stage 1 for it.
STAMP_LOOKUP = (
    RUNTIME_DIR +
    "sh -c 'cat $XDG_RUNTIME_DIR/tuna-installer-ready "
    "$XDG_RUNTIME_DIR/.flatpak/*/xdg-run/tuna-installer-ready "
    "$XDG_RUNTIME_DIR/app/*/tuna-installer-ready 2>/dev/null | grep .'"
)
# Qt and libcosmic build the accessibility tree only when the session says an
# assistive client runs.
ENABLE_A11Y = (
    RUNTIME_DIR +
    "DBUS_SESSION_BUS_ADDRESS=unix:path=$XDG_RUNTIME_DIR/bus busctl --user set-property "
    "org.a11y.Bus /org/a11y/bus org.a11y.Status IsEnabled b true"
)

INSTALLED_PROBE = "cat /proc/cmdline; findmnt -no SOURCE /sysroot || findmnt -no SOURCE /"

# Stage 6 tries the recovery key on the installed LUKS volume. cryptsetup
# open tries LUKS2 tokens before the key file, and the systemd-tpm2 token
# opens the volume on the booted PCRs, so a token check would read "the key
# opens the disk" whatever the key is. --disable-external-tokens stops the
# plugin tokens (systemd-tpm2) but not cryptsetup's built-in token types
# (luks2-keyring), so --token-type names a type no volume has: only the
# keyslots are tried, as in fishermand's finalize check (fisherman#544).
RECOVERY_KEY_CHECK = (
    "cryptsetup open --test-passphrase --disable-external-tokens "
    "--token-type=fisherman-keyslots-only --key-file=- "
    "$(lsblk -nrpo NAME,FSTYPE | awk '$2==\"crypto_LUKS\"{print $1; exit}')"
)


def recovery_key_opens_the_disk(args):
    """True, False, or None when no key was read: does a key read from the screen open the disk?

    OCR can leave a few letters in doubt (t, f and l at 11 pixels), so it
    hands over every reading and the disk says which one is the key. Never
    logged: a key goes over stdin, and only the exit status comes back."""
    candidates = getattr(args, "recovery_key_candidates", None) or (
        [args.recovery_key] if getattr(args, "recovery_key", None) else []
    )
    if not candidates:
        return None
    for candidate in candidates:
        proc = subprocess.run(
            [*ssh_base(args.ssh_port, args.ssh_key, "root"), RECOVERY_KEY_CHECK],
            input=candidate, capture_output=True, text=True, timeout=120, check=False,
        )
        if proc.returncode == 0:
            return True
    return False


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


def live_kernel_args(cmdline):
    """The live-only arguments in a /proc/cmdline line.

    A soft reboot keeps the whole kernel command line (tunaOS#4909). The
    installed system must boot without the live entry's `tunaos.live`, or its
    live-only units run again. Prefix matches cover the installer variants'
    `utah.live=`/`rd.live.*` arguments and the live root= of a CD boot.

    `rd.luks.uuid=` is not in this list: the installed entry needs it to
    open the encrypted root (hooks/post_finish.py).
    """
    live = []
    for arg in cmdline.split():
        if arg.startswith(("tunaos.live", "utah.live", "rd.live.", "root=live:")):
            live.append(arg)
    return live


def is_installed_system(probe_output):
    """True when the probe output is from the installed disk, not the live medium.

    The live boot has `tunaos.live` on the kernel command line. The target is
    the only virtio disk (/dev/vd*) or its LUKS mapping; the medium is a
    CD-ROM or a USB disk.
    """
    lines = probe_output.strip().splitlines()
    if len(lines) < 2 or "tunaos.live" in lines[0].split():
        return False
    return lines[-1].startswith(("/dev/vd", "/dev/mapper/", "/dev/dm-"))


# A disk that the TPM does not unlock asks for its passphrase on every boot
# (bonito:xfce run 45836677572 stopped at "Please enter passphrase for disk
# root"). The harness reads the boot screen and types the passphrase that the
# install page took.
DISK_PROMPT_WORDS = ("passphrase", "unlock disk")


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


# A TPM cell whose installed boot asks for the passphrase: the TPM did not
# unlock the disk. marlin:kde run 46703632252 waited 15 minutes at that prompt
# with the recovery key read on stage 4, and stage 5 recorded only "did not
# boot". The harness now types the recovery key there, as a user does, so the
# run goes on and the installed system says why the TPM failed. The TPM
# verdict is a fail all the same.
TPM_GRACE = 120
# What the installed system says about the TPM unlock (systemd-cryptsetup in
# the initrd, the kernel command line, the enrolled tokens).
TPM_DIAGNOSTICS = (
    "cat /proc/cmdline; ls -l /dev/tpm0 /dev/tpmrm0; "
    "journalctl -b -o short-monotonic --no-pager | "
    "grep -iE 'cryptsetup|tpm|tss|luks|token' | tail -n 80; "
    "systemd-cryptenroll $(lsblk -nrpo NAME,FSTYPE | awk '$2==\"crypto_LUKS\"{print $1; exit}')"
)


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


# What an installed boot that stops in the dracut emergency shell must say. The
# installed kernel command line has no console, so the shell's output goes to
# the serial port (serial-<boot>-installed.log) by redirecting the shell itself.
EMERGENCY_COMMANDS = (
    "exec >/dev/ttyS0 2>&1",
    "echo emergency-capture-begin",
    "cat /proc/cmdline",
    "tail -n 120 /run/initramfs/rdsosreport.txt",
    "ls -l /dev/disk/by-uuid /dev/mapper",
    "blkid",
    "ls /usr/lib/x86_64-linux-gnu/cryptsetup /usr/lib/cryptsetup",
    "ls /dev/tpm0 /dev/tpmrm0",
    "journalctl -b --no-pager -p warning | tail -n 80",
    "echo emergency-capture-end",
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


APP_FALLBACKS = ("setup", "installer")
# "Install Now" is the choice on the try-or-install page of gnome-setup: the
# walk of run 45599811536 passed the language and keyboard pages and then
# found no button it knew there ("Try Albacore", "Install Now", "Back").
WALK_NAMES = (
    "Next",
    "Continue",
    "Install Now",
    "Install",
    "Install to Disk",
    "Accept",
    "Agree",
    "Start",
)


def resolve_app(dump, app, attempts=30, pause=5.0):
    """The app substring that has an AT-SPI tree: the stamp's id, then fallbacks."""
    candidates = [app, app.rsplit(".", 1)[-1], *APP_FALLBACKS]
    for _ in range(attempts):
        for candidate in candidates:
            if dump(candidate):
                return candidate
        time.sleep(pause)
    raise_from = ", ".join(repr(c) for c in candidates)
    print(f"atspi: no application tree for any of {raise_from}", file=sys.stderr)
    return app


def installer_windows(dump, app, tries=5, pause=2.0):
    """The windows of the installer with their states, before any page; never raises.

    A window that maps late has no "active" state yet, so the read repeats
    until one window has it. The children of the application are its windows
    in each toolkit; their role names differ.
    """
    windows = []
    for attempt in range(tries):
        if attempt:
            time.sleep(pause)
        try:
            nodes = dump(app)
        except DriverError as exc:
            # The walk that follows meets the same silent guest and reports it.
            print(f"installer windows: {exc}", file=sys.stderr)
            break
        found = [
            {"name": n.get("name", ""), "role": n["role"], "states": n["states"]}
            for n in nodes if n["path"].count(".") == 1
        ]
        windows = found or windows
        if any("active" in w["states"] for w in found):
            break
    return windows


def walk_to_disk(driver, app, shot, max_pages=12, timeout=PAGE_TIMEOUT, act=None, need_account=False):
    """Click the primary action of each page until the disk page shows.

    With act given, empty sensitive entries get the e2e account first:
    Snapper GNOME shows the user page here (tunaOS#5661) and its Next stays
    off until the entries hold values. Pages without entries walk as before.

    need_account: the disk page is an error until a username and a password
    were typed. gnome-setup skips a page name that it does not know, and the
    walk then passed with no account made (run 51308820651).
    """
    from atspi_match import Page, is_sensitive, is_showing

    deadline = time.monotonic() + timeout
    clicks = 0
    filled = {}
    typed = set()
    while time.monotonic() < deadline:
        page = driver.poll(app)
        if page is Page.FAILURE:
            raise DriverError(f"installer failed before the disk page: {driver.last_nodes!r}")
        if page is Page.DISK:
            missing = [
                what for what, value in (("username", E2E_USER), ("password", E2E_PASSWORD)) if value not in typed
            ]
            if need_account and missing:
                raise DriverError(
                    f"the installer reached the disk page and the walk typed no {' and no '.join(missing)}: "
                    "no usable user page was shown, so the install makes no account (tunaOS#5661)"
                )
            return clicks
        if page is Page.WAIT and not driver.last_nodes:
            time.sleep(driver.poll_interval)
            continue
        if act is not None:
            wrote = False
            for entry in [n for n in driver.last_nodes if is_showing(n)]:
                if entry.get("role") not in ENTRY_ROLES or not is_sensitive(entry) or entry.get("text"):
                    continue
                value = setup_entry_value(entry, "")
                if value is None:
                    continue
                key = (entry.get("path"), entry.get("name"))
                if filled.get(key, 0) >= 1:
                    continue
                filled[key] = 1
                if act(app, "settext", entry, value):
                    typed.add(value)
                wrote = True
            if wrote:
                time.sleep(2)
                continue
        if clicks >= max_pages:
            break
        try:
            node = driver.click_primary(app, names=WALK_NAMES)
        except DriverError:
            time.sleep(driver.poll_interval)
            continue
        clicks += 1
        # The click lands where AT-SPI says the node is; the log line and the
        # screenshot show whether that is where the button is on the screen.
        print(
            f"walk: click {clicks} on {node.get('role')} {node.get('name')!r} at {node.get('ext')}",
            file=sys.stderr,
        )
        shot(f"2-page-{clicks:02d}")
        time.sleep(3)
    raise DriverError(
        f"no disk page after {clicks} clicks; last page: "
        f"{[n.get('name') for n in driver.last_nodes if n.get('name')][:40]!r}"
    )


def photograph_progress(page, shot):
    """One picture of the install page when a walk ends on it.

    The page shows only while the copy runs and the stage 3 wait after the
    walk looks for the next page, so no other picture of a run has it
    (bonito:kde run 45836370728). A walk that ends on the key page or the
    done page (a fast copy) has no progress page to take."""
    from atspi_match import Page

    if page is Page.PROGRESS:
        shot("3-progress")


# The buttons of the disk pages of gnome-setup at the pinned commit
# (src/page/installer/disk/*.rs, *.blp), the most final one first. A
# mnemonic underscore is not in the accessible name.
INSTALL_NAMES = (
    "Erase and Install",
    "Install",
    "Start Installation",
    "Use Entire Disk",
    "Next",
    "Continue",
)
ROW_ROLES = ("list item", "table row", "row")


def walk_install(driver, app, shot, act, keys, max_steps=20, timeout=PAGE_TIMEOUT):
    """From the disk page to the running install: choose the disk, confirm.

    Each step presses the first known button; with none, it presses the
    first disk row. The VM has one disk the installer accepts, the target.
    """
    from atspi_match import TARGET_RE, Page, text_of

    deadline = time.monotonic() + timeout
    steps = 0
    while time.monotonic() < deadline:
        page = driver.poll(app)
        if page is Page.FAILURE:
            raise DriverError(f"installer failed before the install: {driver.last_nodes!r}")
        if page in (Page.PROGRESS, Page.RECOVERY_KEY, Page.COMPLETE):
            photograph_progress(page, shot)
            return steps
        if steps >= max_steps:
            break
        node = None
        try:
            node = driver.click_primary(app, names=INSTALL_NAMES)
        except DriverError:
            rows = [
                n
                for n in driver.last_nodes
                if n.get("role") in ROW_ROLES
                and TARGET_RE.search(text_of(n))
                and {"showing", "sensitive"} <= set(n.get("states", []))
            ]
            if rows:
                # A GTK list row has no accessible action (run 45611066032):
                # it takes the keyboard focus and Return.
                node = rows[0]
                focused = "focused" in node.get("states", []) or act(app, "focus", node)
                keys("ret" if focused else "tab")
        if node is None:
            time.sleep(driver.poll_interval)
            continue
        steps += 1
        print(f"install: step {steps} on {node.get('role')} {node.get('name')!r}", file=sys.stderr)
        shot(f"3-step-{steps:02d}")
        time.sleep(3)
    raise DriverError(
        f"the install did not start after {steps} steps; last page: "
        f"{[n.get('name') for n in driver.last_nodes if n.get('name')][:40]!r}"
    )


# A desktop has gradients and anti-aliased text: hundreds of colors. A kernel
# console is text in one or two colors on black. Fewer colors than this is no desktop.
DESKTOP_MIN_COLORS = 16
# A screen where this share of the pixels is one color has nothing on it but a line or two.
BLANK_SHARE = 0.995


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


# What a Snapper system says about its first boot: is snapd still seeding, did
# the units of the desktop start, does the account have its home, what did GDM,
# the greeter and the confined session log. Short facts come first:
# failed_lane_log.py shows only the start of this section in an annotation, so
# seat0 and GDM stand ahead of snapd's lists. In run 51566245507 each greeter
# session ended within a second and `-u gdm` did not hold why: the greeter
# section is the whole journal of the first one. Each command has its own
# limit, because snapd answers slowly while it seeds. Other images print
# nothing.
SNAPPER_UNITS = "gdm display-manager snapd snapd.seeded snapper-connect snapper-defaults"
SNAPPER_DIAG = (
    "if [ -d /usr/share/snapper ]; then echo '--- snapper'; "
    f"echo '== active: {SNAPPER_UNITS}'; timeout 20 systemctl is-active {SNAPPER_UNITS} 2>&1 | paste -sd' '; "
    "echo '== failed'; timeout 20 systemctl --failed --no-legend --no-pager 2>&1; "
    f"echo '== account'; timeout 20 getent passwd {E2E_USER} 2>&1; "
    f"timeout 20 ls -ld /home /home/{E2E_USER} /var/home/{E2E_USER} 2>&1; "
    "echo '== seat0'; timeout 20 loginctl list-sessions --no-legend 2>&1 | grep -w seat0; "
    "echo '== gdm'; timeout 20 journalctl -b --no-pager -o short-monotonic -u gdm -u gdm3 2>&1 | "
    "grep -v 'Child process' | tail -n 6 | cut -c1-160; "
    "echo '== greeter'; timeout 20 journalctl -b --no-pager -o short-monotonic 2>&1 | "
    "grep -vE 'apparmor=\"(STATUS|ALLOWED)\"|snap\\.pipewire| (SYSCALL|PROCTITLE|AUDIT1[01][0-9]{2}) |type=1[13][0-9]{2} ' | "
    "awk '/session opened for user gdm-greeter/{f=1} f{print} f && /session closed for user gdm-greeter/{c=1} "
    "c && ++n>5{exit}' | tail -n 40 | cut -c1-220; "
    "echo '== jobs'; timeout 20 systemctl list-jobs --no-pager 2>&1 | head -n 40; "
    # Does the profile series overlap the greeter, and does a later boot repeat it?
    "echo '== profile series'; timeout 20 systemctl show -p Id -p ActiveEnterTimestamp snapper-connect gdm 2>&1; "
    "p=$(timeout 20 snap changes 2>&1 | grep 'Regenerate security profiles'); "
    "echo \"count: $(printf '%s' \"$p\" | grep -c .)\"; printf '%s\\n' \"$p\" | sed -n '1p;$p'; "
    "echo '== snap changes'; timeout 20 snap changes 2>&1 | tail -n 15; "
    "echo '== snap list'; timeout 20 snap list 2>&1; "
    "echo '== session'; timeout 20 journalctl -b --no-pager -o short-monotonic 2>&1 | "
    "grep -E 'ubuntu-desktop-session|gnome-content-launch|snap-confine|apparmor=\"DENIED\"|"
    "Session never registered' | grep -v 'apparmor=\"STATUS\"' | tail -n 60 | cut -c1-240; fi; "
)
# The Snapper commands may take 20 s each, on top of the 120 s for the rest.
DESKTOP_DIAG_TIMEOUT = 120 + 20 * SNAPPER_DIAG.count("timeout 20 ")


# What the guest says about its display when the picture is blank: the
# DRM devices, the seat of each session, the kernel DRM lines, then what the
# compositor and the shell of the user session logged. Unit start and stop
# lines are left out: in albacore:kde run 46087879404 they filled the record
# and pushed the kwin_wayland lines out of it.
DESKTOP_DIAG = (
    # First: desktop_diagnosis keeps only the start of the text.
    SNAPPER_DIAG +
    AS_USER +
    "echo '--- cmdline'; cat /proc/cmdline; echo '--- dri'; ls -l /dev/dri; "
    "echo '--- sessions'; loginctl list-sessions --no-legend | while read -r s _; do "
    "loginctl show-session \"$s\" -p Name -p Type -p Class -p State -p VTNr -p Seat; done; "
    "echo '--- kernel'; journalctl -b -k --no-pager -o short-monotonic | "
    "grep -iE 'drm|virtio.?gpu|bochs|segfault' | head -30; "
    "echo '--- desktop'; journalctl -b --no-pager -o short-monotonic | "
    "grep -E 'kwin_wayland|plasmashell|kwin_|ksplash|startplasma|gnome-shell|cosmic-comp|niri' | "
    "grep -vE 'systemd\\[[0-9]+\\]: (Start|Stopp|Finish|Reach)' | head -150; "
    # What the compositor of the seat's user session says about its outputs:
    # in albacore:kde run 46100963160 the session started after the login
    # screen's kwin had gone and the screen stayed black all the same.
    "u=$(loginctl list-sessions --no-legend | awk '$4==\"seat0\" && $3!=\"plasmalogin\" {print $3; exit}'); "
    "if [ -n \"$u\" ]; then id=$(id -u \"$u\"); "
    "run() { as_user \"$u\" env XDG_RUNTIME_DIR=/run/user/$id "
    "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$id/bus WAYLAND_DISPLAY=wayland-0 \"$@\" 2>&1; }; "
    "echo '--- kscreen'; command -v kscreen-doctor >/dev/null && run kscreen-doctor -o | head -40; "
    "echo '--- kwin'; run busctl --user call org.kde.KWin /KWin org.kde.KWin supportInformation | "
    "sed 's/\\\\n/\\n/g' | grep -iE -A2 'output|compositing|openglis|renderer|backend|screen' | head -80; "
    "echo '--- user config'; ls -la \"$(getent passwd \"$u\" | cut -d: -f6)/.config\" 2>/dev/null | "
    "grep -iE 'kwin|kscreen|powerdevil|DankMaterialShell|dms'; "
    # niri's shell is DMS, a user unit: a grey screen with a pointer and no
    # bar is niri without DMS (bonito:niri run 46312029758).
    "echo '--- user shell'; run systemctl --user --no-pager status dms.service | head -15; "
    "journalctl -b --no-pager -o short-monotonic _UID=$id | "
    "grep -iE 'dms|quickshell|DankMaterialShell|qml' | tail -40; fi"
)


def desktop_diagnosis(args):
    try:
        _, out = ssh_run(args.ssh_port, args.ssh_key, DESKTOP_DIAG, user="root", timeout=DESKTOP_DIAG_TIMEOUT)
    except subprocess.TimeoutExpired:
        return "no answer"
    return out[:20000]


def blank(png):
    """True when the screenshot shows no desktop: one color, or only console text.

    Run 46008379629 (bonito:niri, hosted) passed stage 1 on a picture of one
    kernel console line on black ("tun: Universal TUN/TAP device driver"):
    the old check wanted every pixel the same. Now the picture is blank when
    one color covers 99.5% of it (a line or two of text), or when it has fewer
    than 16 distinct colors (a whole screen of console text)."""
    try:
        rgb = ocr_fallback.raw_rgb(png)
    except (OSError, subprocess.SubprocessError):
        return False
    pixels = len(rgb) // 3
    if pixels == 0:
        return False
    colors = collections.Counter(zip(rgb[0::3], rgb[1::3], rgb[2::3]))
    return len(colors) < DESKTOP_MIN_COLORS or colors.most_common(1)[0][1] >= BLANK_SHARE * pixels


# The sections of daemon_state, each with its own cap, in the order they are
# kept. The fishermand journal comes LAST and has the largest cap: it names
# the reason of a failed install. As the first part of one capture cut to its
# last 9000 characters, it was lost to Qt's AT-SPI warnings
# ("AtSpiAdaptor::applicationInterface does not implement
# GetApplicationBusAddress", one line every few seconds) and the KDE cells
# recorded internal_error with no reason (run 46703632252).
QT_ATSPI_NOISE = "GetApplicationBusAddress"
# Journal lines that only record the harness itself. PID1 at debug level
# (live_kargs=systemd.log_level=debug) logs every varlink message it serves,
# and each sudo of this capture logs a PAM session and its audit records: a
# 40-line journal tail held nothing else (runs 48206376855, 48214067693,
# #5593). The journal section drops them before the tail.
JOURNAL_NOISE = r"systemd\[1\]: varlink|audit\[[0-9]+\]: AUDIT11[0-9][0-9]|sudo\[[0-9]+\]: "
# The kernel's word on the disks: I/O errors, partition rescans, device-mapper
# and LUKS, loop devices, file systems. A repart that wrote a table the kernel
# never saw left nothing else behind (#5593).
DISK_KMSG = "I/O error|blk_update|Buffer I/O|vda|device-mapper|dm-[0-9]|crypt|loop|BLKPG|EXT4|FAT-fs|xfs|btrfs"
DAEMON_SECTIONS = (
    (
        # Whether the guest was starved while it did not answer: pressure
        # stall information, memory, hung tasks.
        "load",
        (
            "uptime; cat /proc/pressure/cpu /proc/pressure/io /proc/pressure/memory 2>&1; free -m; "
            "sudo dmesg | grep -iE 'blocked for more than|hung_task|out of memory|oom-kill' | tail -10"
        ),
        1500,
    ),
    (
        "security",
        (
            "getenforce; ls -dZ / /usr /etc /var /usr/lib64 /usr/lib64/libaudit.so.1; "
            "sudo dmesg | grep -E 'avc: +denied' | tail -25"
        ),
        2500,
    ),
    (
        # The finish step of gnome-setup is a unit; it waits for its job.
        "jobs",
        (
            "sudo systemctl --no-pager list-jobs; "
            "sudo systemctl --no-pager status 'medium-install-post@*' 2>&1 | head -30"
        ),
        2000,
    ),
    (
        "journal",
        (
            "sudo journalctl -b --no-pager -n 3000 -o short-monotonic "
            f"| grep -v {QT_ATSPI_NOISE} | grep -vE '{JOURNAL_NOISE}' | tail -40"
        ),
        4000,
    ),
    ("disks", "lsblk -o NAME,SIZE,TYPE,FSTYPE,PARTLABEL,MOUNTPOINTS", 1500),
    ("kernel", f"sudo dmesg | grep -iE '{DISK_KMSG}' | tail -40", 4000),
    (
        # The frontend: does it run, did it crash, what did it say.
        "frontend",
        (
            "pgrep -af 'tuna-installer|gnome-setup' | cut -c1-200; "
            "coredumpctl --no-pager list 2>&1 | tail -5; "
            "journalctl --user -b --no-pager 2>&1 | "
            "grep -iE 'niri|medium-live|tuna-installer|org.tunaos|gnome-setup|panic|wgpu|vulkan|EGL' "
            f"| grep -v '#[0-9]' | grep -v {QT_ATSPI_NOISE} | tail -40"
        ),
        4000,
    ),
    (
        # The frontend's own install log ("writing the install log to ..."):
        # the steps and the error it got from fishermand.
        "install-log",
        (
            "f=$(ls -t $HOME/.var/app/org.tunaos.Installer*/data/tuna-os/*/install-*.log "
            "2>/dev/null | head -1); "
            '[ -n "$f" ] && { echo "$f"; tail -c 3000 "$f"; }'
        ),
        3200,
    ),
    (
        "fishermand",
        (
            "sudo journalctl -b --no-pager -u fishermand -u polkit -t medium-fishermand 2>&1 "
            f"| grep -v {QT_ATSPI_NOISE} | tail -100; systemctl is-active fishermand.service"
        ),
        # fishermand logs a failed systemd-repart's last 60 stderr lines, one
        # record each (tuna-os/installer#547), before its "install failed".
        14000,
    ),
)
SECTION_MARK = "@@installer-e2e-section "


def daemon_state_command():
    """One shell command for all DAEMON_SECTIONS, each after its marker line."""
    return " ".join(f"echo '{SECTION_MARK}{name}'; {{ {cmd}; }} 2>&1;" for name, cmd, _ in DAEMON_SECTIONS)


def cap_sections(out):
    """Cut each section of a daemon_state capture to its own cap, in order."""
    caps = {name: cap for name, _, cap in DAEMON_SECTIONS}
    parts, name, lines = [], None, []

    def flush():
        if name is None and not "".join(lines).strip():
            return
        text = "".join(lines)
        cap = caps.get(name, 1000)
        if len(text) > cap:
            text = "[...]\n" + text[-cap:]
        parts.append(f"--- {name or 'output'}\n{text}")

    for line in out.splitlines(keepends=True):
        if line.startswith(SECTION_MARK):
            flush()
            name, lines = line[len(SECTION_MARK):].strip(), []
        else:
            lines.append(line)
    flush()
    return "".join(p if p.endswith("\n") else p + "\n" for p in parts)


def daemon_state(args):
    """The installer daemon and the disks, for the record of a stage."""
    try:
        _, out = ssh_run(args.ssh_port, args.ssh_key, daemon_state_command(), timeout=90)
    except (subprocess.TimeoutExpired, OSError) as exc:
        return f"no answer: {exc}"
    return cap_sections(out)


LIVE_MARKER = "/var/tmp/installer-e2e-live-marker"


def marker_first(args):
    """Write the file that a btrfs install must keep, before the install starts."""
    if args.filesystem == "btrfs":
        ssh_run(args.ssh_port, args.ssh_key, f"test -f {LIVE_MARKER} || echo live > {LIVE_MARKER}")


NATIVE_APP_PREFIX = "org.tunaos.Installer"
NATIVE_NAMES = ("Install now", "Erase and Install", "Install", "Get started", "Next", "Continue")
ENTRY_ROLES = ("text", "entry", "password text")


def installer_made_account(app, cell):
    """True when the install made the account, so stage 5 logs in as it.

    Native frontends (org.tunaos.Installer*) always do. Snapper GNOME does
    too (pages-snapper.conf with the user page, tunaOS#5661), even though its
    app id is org.gnome.Setup: without this the harness would drive a
    first-boot wizard that never runs (the account exists) and record
    unverified.
    """
    return app.startswith(NATIVE_APP_PREFIX) or cell.startswith("snapper:")


# Values for the account page and the passphrase page. The VM is thrown away;
# the same password lets stage 5 and stage 6 log in.


def entry_value(node):
    """What the walk types into an entry, by its accessible name; None to leave it."""
    name = (node.get("name") or "").lower()
    if "password" in name or "passphrase" in name or node.get("role") == "password text":
        return E2E_PASSWORD
    if "user" in name and "name" in name:
        return E2E_USER
    return None


def key_press(driver, app, keys, name, role, tries=10):
    """Tab to the node and press Space. False when it never has the focus."""
    for _ in range(tries):
        node = qualify(driver.dump(app), name, role=role)
        if node is None:
            return False
        if "focused" in node.get("states", []):
            keys("spc")
            return True
        keys("tab")
        time.sleep(0.5)
    return False


# The check box of the recovery key page: gnome-setup, then the native frontends.
RECOVERY_ACK_NAMES = ("I backed up my recovery key", "I have saved my recovery key")
RECOVERY_DONE_NAMES = ("Done", "Next", "Continue")


def acknowledge_recovery_key(driver, app, keys, timeout=20, settle=5):
    """Tick the recovery key box and wait until Done is ready (tunaOS#5998).

    Returns the last states of the box and of the button (None when the tree
    has no such node) and the number of ticks. "ready" is True when the box is
    checked and the button is sensitive. A second tick is sent only when the
    tree still says "unchecked" `settle` seconds after the last one: a tick
    that is only slow to show must not be undone.
    """
    seen = {"ready": False, "ticks": 0, "box": None, "done": None}
    deadline = time.monotonic() + timeout
    ticked_at = None
    while True:
        nodes = driver.dump(app)
        driver.last_nodes = nodes
        box = next(
            (n for name in RECOVERY_ACK_NAMES
             if (n := qualify(nodes, name, role="check box", sensitive=False))), None)
        done = next(
            (n for name in RECOVERY_DONE_NAMES for role in PRESS_ROLES for sensitive in (True, False)
             if (n := qualify(nodes, name, role=role, sensitive=sensitive))), None)
        seen["box"] = sorted(box.get("states", [])) if box else None
        seen["done"] = sorted(done.get("states", [])) if done else None
        checked = "checked" in (seen["box"] or [])
        if checked and "sensitive" in (seen["done"] or []):
            seen["ready"] = True
            return seen
        now = time.monotonic()
        if now >= deadline:
            return seen
        if box and not checked and (ticked_at is None or now - ticked_at >= settle):
            # A GTK check box has no accessible action on EL10 (run
            # 45651057509): it takes Space.
            try:
                driver.click_named(app, box["name"], role="check box")
                sent = True
            except DriverError:
                sent = key_press(driver, app, keys, box["name"], "check box")
            if sent:
                seen["ticks"] += 1
                ticked_at = time.monotonic()
        time.sleep(1)


# The first-boot account app: gnome-initial-setup (GNOME), or
# io.elementary.initial-setup, which io.elementary.greeter runs as the
# greeter user on its X11 display when the system has no user (Pantheon).
# "initial-setup" names both on the AT-SPI desktop.
GIS = "initial-setup"
GIS_PROCESS = r"(^|/)(gnome-initial-setup|io\.elementary\.initial-setup)( |$)"
# "Start Setup" is the Welcome page of gnome-initial-setup 49 (Fedora 43, Tuna
# Desktop): bonito:tuna run 45996411588 stopped there, six "no button" steps.
GIS_NAMES = ("Start Setup", "Next", "Continue", "Accept", "Skip", "Set Up Later", "Done", "Select")
# The button that ends the setup: GNOME starts the session itself; elementary
# goes back to the greeter, where the new account logs in.
GIS_LAST = {"Start Using": False, "Finish Setup": True}


def session_app_command(args, process, verb, *words):
    """SSH command that runs the guest script in the session of the process.

    The bus and display come from the environment of the process: the greeter
    session of LightDM has no fixed bus path."""
    tail = " ".join(shlex.quote(w) for w in (verb, *words))
    return [
        *ssh_base(args.ssh_port, args.ssh_key, "root"),
        f"{AS_USER}p=$(pgrep -o -f {shlex.quote(process)}); [ -n \"$p\" ] || exit 9; "
        'u=$(ps -o user:64= -p "$p" | tr -d " "); d=/run/user/$(id -u "$u"); '
        "e=$(tr '\\0' '\\n' < /proc/$p/environ | "
        "grep -E '^(DBUS_SESSION_BUS_ADDRESS|AT_SPI_BUS_ADDRESS|DISPLAY|XAUTHORITY|WAYLAND_DISPLAY|XDG_RUNTIME_DIR)='); "
        'as_user "$u" env XDG_RUNTIME_DIR=$d DBUS_SESSION_BUS_ADDRESS=unix:path=$d/bus $e '
        f"$(cat {GUEST_PYTHON_ENV} 2>/dev/null) python3 - {tail}",
    ]


def initial_setup_command(args, verb, *words):
    """SSH command that runs the guest script in the session of the first-boot app."""
    return session_app_command(args, GIS_PROCESS, verb, GIS, *words)


# Ubuntu's gnome-initial-setup (grouper) keeps Next off on its Time Zone page
# until a city is chosen: no geolocation without Location Services, no network
# location (grouper:tuna run 46226872513: "Please search for a nearby city",
# 25 "no button" steps). A person types a city and takes the first match.
E2E_CITY = "Berlin"
CITY_RE = re.compile(r"\bcit(y|ies)\b")
# What takes the first match of the city entry's list, in turn: the list
# opens under the entry on typing, so Down+Return; Return alone when the
# first match is already highlighted; Tab+Return for a popover that took the
# focus.
CITY_KEYS = (("down", "ret"), ("ret",), ("tab", "ret"))


def setup_entry_value(node, label):
    """What stage 5 types into an entry: by its name, else by the label before it."""
    name = (node.get("name") or label or "").lower()
    if "full name" in name:
        return "Tester"
    # elementary's initial setup keeps "Finish Setup" off until the device
    # name is set (gurnard:pantheon run 46109887836).
    if "device name" in name:
        return "e2e-host"
    if CITY_RE.search(name):
        return E2E_CITY
    return entry_value({**node, "name": name})


def setup_row(nodes):
    """The list row to select when "Select" is off: English first, else the first row."""
    rows = [n for n in nodes if n.get("role") == "list item"]
    return next((n for n in rows if (n.get("name") or "").startswith("English")), rows[0] if rows else None)


# Dumps in a row that fail before the first page was read: the first-boot app
# is not on the AT-SPI desktop (no python gi, no process, no bus), and ten more
# minutes will not change that.
DUMP_ERROR_LIMIT = 24


def dump_failure(proc, exc):
    """Why a dump of the first-boot app gave no tree: exit code, stderr tail."""
    if proc is None or isinstance(exc, subprocess.TimeoutExpired):
        return f"{type(exc).__name__}: no answer in 60 s"
    err = (proc.stderr or "").strip().splitlines()
    tail = err[-1][:200] if err else ""
    return f"rc={proc.returncode} {tail or type(exc).__name__}".strip()


# What names the first-boot app on a system whose dump failed: the processes
# of the app and the AT-SPI bus, the python the guest script uses, and the
# environment file the image names for it.
FIRST_BOOT_DIAGNOSTICS = (
    "echo '--- processes'; ps -eo pid,user:20,args | grep -i -E 'initial-setup|at-spi|a11y|gdm' | grep -v grep | cut -c1-220; "
    "echo '--- guest python env'; cat /usr/share/medium-live/guest-python.env 2>&1; "
    "echo '--- Atspi typelib'; env $(cat /usr/share/medium-live/guest-python.env 2>/dev/null) python3 -c "
    "'import gi; gi.require_version(\"Atspi\", \"2.0\"); from gi.repository import Atspi; print(\"loads\")' 2>&1 | tail -3; "
    "echo '--- sessions'; loginctl list-sessions --no-legend"
)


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


def walk_native(driver, app, shot, act, keys, record, max_steps=60, timeout=PAGE_TIMEOUT, a11y=None):
    """From the first page of a native frontend to the running install.

    Each step fills the entries of the page, presses the forward button, or
    chooses the first disk. `record(nodes)` gets the tree of the disk page:
    stage 2 is that page with the target disk on it. On the first page it
    ticks the "Screen reader" check box when there is one (XFCE,
    installer#491) and records it in `a11y`.
    """
    from atspi_match import PRESS_ROLES, TARGET_RE, Page, is_sensitive, is_showing, text_of

    deadline = time.monotonic() + timeout
    steps, filled, tried = 0, {}, {}
    while time.monotonic() < deadline and steps < max_steps:
        page = driver.poll(app)
        nodes = [n for n in driver.last_nodes if is_showing(n)]
        if page is Page.FAILURE:
            raise DriverError(f"installer failed: {[n.get('name') for n in nodes if n.get('name')][:40]!r}")
        if page in (Page.PROGRESS, Page.RECOVERY_KEY, Page.COMPLETE):
            photograph_progress(page, shot)
            return steps
        if page is Page.DISK:
            record(nodes)
        if a11y is not None and steps == 0 and "pressed" not in a11y:
            box = screen_reader_box(nodes)
            if box is not None:
                # Already ticked (the live session had it on): leave it.
                if "checked" not in box.get("states", []):
                    act(app, "focus", box)
                    keys("spc")
                time.sleep(1)
                driver.poll(app)
                after = screen_reader_box([n for n in driver.last_nodes if is_showing(n)])
                ticked = after is not None and "checked" in after.get("states", [])
                a11y.update({"pressed": True, "status": "pressed", "live-checked": ticked})
                shot("2-native-a11y")
                continue
        wrote = False
        forward = {name.lower() for name in NATIVE_NAMES}
        ready = any(
            n.get("role") in PRESS_ROLES
            and (n.get("name") or "").strip().lower() in forward
            and is_sensitive(n)
            for n in nodes
        )
        for node in nodes:
            value = entry_value(node) if node.get("role") in ENTRY_ROLES else None
            # Qt puts the text of a password entry in its name (run 45647965089).
            if value in (None, node.get("name")) or not is_sensitive(node) or node.get("text"):
                continue
            # The text is read again on the next turn: an entry that stays
            # empty gets the keyboard.
            key = (node.get("path"), node.get("name"))
            filled[key] = filled.get(key, 0) + 1
            if filled[key] == 1:
                act(app, "settext", node, value)
                wrote = True
            elif filled[key] <= 3 and not ready:
                # A password entry can read as empty when it is not: the
                # keyboard is for a page that does not let the user go on.
                act(app, "focus", node)
                keys(*value)
        if wrote:
            # Read the page again: the forward button follows the entries.
            continue
        radios = [
            n
            for n in nodes
            if n.get("role") in ("radio button", "list item") and TARGET_RE.search(text_of(n))
        ]
        if page is Page.DISK and not radios:
            radios = disk_radio_by_label(nodes)
        chosen = any("checked" in n.get("states", []) for n in radios)
        if page is Page.DISK and radios and not chosen:
            # The press action first, then the keyboard: Qt sends no toggled()
            # signal for an accessible action, and the model reads that signal.
            turn = tried[page] = tried.get(page, 0) + 1
            if turn % 2:
                driver.press(app, radios[0])
            else:
                act(app, "focus", radios[0])
                keys("spc")
            node = radios[0]
        else:
            node = next(
                (
                    n
                    for name in NATIVE_NAMES
                    for n in nodes
                    if n.get("role") in PRESS_ROLES
                    and (n.get("name") or "").strip().lower() == name.lower()
                    and is_sensitive(n)
                ),
                None,
            )
            if node is not None:
                driver.press(app, node)
        if node is None:
            time.sleep(driver.poll_interval)
            continue
        steps += 1
        if a11y is not None and "pressed" not in a11y:
            # The first page had no screen reader control: "not run".
            a11y["pressed"] = False
        print(f"native: step {steps} on {node.get('role')} {node.get('name')!r}", file=sys.stderr)
        shot(f"2-native-{steps:02d}")
        time.sleep(3)
    raise DriverError(
        f"the install did not start after {steps} steps; last page: "
        f"{[n.get('name') for n in driver.last_nodes if n.get('name')][:60]!r}"
    )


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
        classify=report_hostname(classify_native if native else classify_page, args.cell),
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
    ack = None
    try:
        if driver.poll(app) is Page.RECOVERY_KEY:
            ack = acknowledge_recovery_key(driver, app, qmp.send_keys)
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


# The first page has a screen reader control: COSMIC a "Turn on" button
# (tuna-os/installer#481, OCR walk), XFCE a "Screen reader" check box
# (installer#491, AT-SPI walk). The choice reaches the installed system through
# ConfigureTarget (tuna-os/fisherman#539): /etc/tunaos/accessibility.conf, and
# an autostart script that sets the GSettings key at the first login. The
# script runs after the login, so the read waits up to about 60 s.
#
# The read takes DCONF_PROFILE from the user manager: COSMIC's start-cosmic
# exports DCONF_PROFILE=cosmic (user-db:cosmic first) and imports it there, so
# the script's write lands in ~/.config/dconf/cosmic. A gsettings without it
# reads ~/.config/dconf/user and gets the default false (run 45826150571).
# cosmic-initial-setup turns the at-spi status on by itself, so the key alone
# does not prove the carry: the script's done marker must be there too
# (${XDG_STATE_HOME:-$HOME/.local/state}/tunaos/first-login-accessibility.done,
# fisherman#539 accessibilityScript; the session sets no XDG_STATE_HOME).
A11Y_READ = (
    AS_USER +
    # $env splits into the two assignments on purpose.
    f"uid=$(id -u {E2E_USER}); home=$(getent passwd {E2E_USER} | cut -d: -f6); "
    'env="env DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$uid/bus XDG_RUNTIME_DIR=/run/user/$uid"; '
    "v=; p=; for _ in $(seq 1 12); do "
    f"p=$(as_user {E2E_USER} $env systemctl --user show-environment 2>/dev/null "
    "| sed -n 's/^DCONF_PROFILE=//p'); "
    f"v=$(as_user {E2E_USER} $env ${{p:+DCONF_PROFILE=$p}} gsettings get "
    "org.gnome.desktop.a11y.applications screen-reader-enabled 2>&1); "
    '[ "$v" = true ] && break; sleep 5; done; echo "gsettings=$v"; echo "dconf-profile=$p"; '
    'if [ -e "$home/.local/state/tunaos/first-login-accessibility.done" ]; '
    'then echo "first-login-done=yes"; else echo "first-login-done=no"; fi; '
    f'echo "atspi=$(as_user {E2E_USER} $env busctl --user get-property '
    'org.a11y.Bus /org/a11y/bus org.a11y.Status ScreenReaderEnabled 2>&1)"; '
    # The image ships the reader (#5127), and the session started it.
    'if command -v orca >/dev/null 2>&1; then echo "orca-installed=yes"; '
    'else echo "orca-installed=no"; fi; '
    'if pgrep -u "$uid" -x orca >/dev/null 2>&1; then echo "orca-running=yes"; '
    'else echo "orca-running=no"; fi; '
    "cat /etc/tunaos/accessibility.conf 2>&1"
)


def a11y_result(output):
    """Read A11Y_READ's output: pass only when the key, the script's done
    marker and the record are all on."""
    lines = [ln.strip() for ln in output.splitlines()]

    def field(name):
        return next((ln.split("=", 1)[1] for ln in lines if ln.startswith(name + "=")), "")

    key = field("gsettings")
    done = field("first-login-done") == "yes"
    conf = "ScreenReader=yes" in lines
    installed = field("orca-installed") == "yes"
    return {
        "status": "pass" if key == "true" and done and conf and installed else "fail",
        "orca-installed": installed,
        "orca-running": field("orca-running") == "yes",
        "gsettings": key,
        "dconf-profile": field("dconf-profile"),
        "first-login-done": done,
        "accessibility-conf": conf,
        "guest": output[-800:],
    }


def screen_reader_box(nodes):
    """The unticked or ticked "Screen reader" check box of a page, or None."""
    return next(
        (
            n
            for n in nodes
            if n.get("role") == "check box"
            and (n.get("name") or "").strip().lower() == "screen reader"
        ),
        None,
    )


def press_screen_reader(found, qmp, a11y, shot):
    """Press "Turn on" of the screen reader row when the page shows it.

    COSMIC keeps the row in a panel behind one "Accessibility" button
    (owner review of the first page): a page that shows that button and no
    "Turn on" gets the button pressed first. Records a11y["pressed"]; a page
    without either leaves the result "not run". Returns the picture taken
    after the press, or None.
    """
    at = ocr_fallback.label_at(found, "Turn", "on")
    if at is None:
        opener = ocr_fallback.label_at(found, "Accessibility")
        if opener is not None:
            qmp.run(*click_at(opener[1] + 20, opener[0], SCREEN_W, SCREEN_H))
            time.sleep(2)
            png = shot()
            at = ocr_fallback.label_at(ocr_fallback.words(png), "Turn", "on") if png is not None else None
    if at is None:
        a11y["pressed"] = False
        return None
    qmp.run(*click_at(at[1] + 20, at[0], SCREEN_W, SCREEN_H))
    time.sleep(3)
    png = shot()
    after = ocr_fallback.page_text(ocr_fallback.words(png)) if png is not None else ""
    a11y.update({"pressed": True, "status": "pressed", "live-button-off": "turn off" in after})
    return png


def disk_radio_by_label(nodes):
    """The radio of the target disk when its name is the model, not the path.

    fisherman#537 names a virtio disk "Virtual disk"; the KDE radio takes that
    name and "/dev/vda • 64 GiB • VirtIO" is a label of its own, so no radio
    matched TARGET_RE (bonito:kde run 45742289429). Take the radio whose tree
    path shares the longest prefix with the label that names the target, and
    only when exactly one radio is that close. A Kirigami FormRadioDelegate
    holds an unnamed RadioButton indicator under the delegate radio, so both
    tie (bonito:kde run 45756690146): a radio inside another tied radio is
    part of the same row and drops out."""
    from atspi_match import TARGET_RE, text_of

    labels = [n for n in nodes if n.get("role") not in ("radio button", "list item") and TARGET_RE.search(text_of(n))]
    radios = [n for n in nodes if n.get("role") == "radio button"]
    if not labels or not radios:
        return []
    if len(radios) == 1:
        return radios

    def common(a, b):
        a, b = str(a or ""), str(b or "")
        n = 0
        for x, y in zip(a.split("."), b.split(".")):
            if x != y:
                break
            n += 1
        return n

    best = [(max(common(r.get("path"), l.get("path")) for l in labels), i) for i, r in enumerate(radios)]
    top = max(b for b, _ in best)
    near = [radios[i] for b, i in best if b == top]

    def inside(r, o):
        rp, op = str(r.get("path") or ""), str(o.get("path") or "")
        return r is not o and op != "" and rp.startswith(op + ".")

    near = [r for r in near if not any(inside(r, o) for o in near)]
    return near if len(near) == 1 else []


# The guest probe of stage 5: is GDM up, the accounts it lists, the names of
# the running processes (to find the greeter), and the LightDM configuration in
# the order LightDM reads it (the last value of a key wins).
GREETER_PROBE = (
    "systemctl is-active gdm.service; getent passwd; echo '--- processes'; ps -eo comm=; "
    "echo '--- lightdm.conf'; cat /usr/share/lightdm/lightdm.conf.d/*.conf "
    "/etc/xdg/lightdm/lightdm.conf.d/*.conf /etc/lightdm/lightdm.conf.d/*.conf "
    "/etc/lightdm/lightdm.conf 2>/dev/null; true"
)

# LightDM's sections that set the greeter of seat0.
LIGHTDM_SEAT_SECTIONS = ("Seat:*", "Seat:seat0", "SeatDefaults")


def lightdm_hides_users(conf):
    """True when LightDM's configuration (GREETER_PROBE text) sets greeter-hide-users=true.

    Debian ships /usr/share/lightdm/lightdm.conf.d/01_debian.conf with
    greeter-hide-users=true. lightdm-gtk-greeter then opens on an empty user
    name entry above the password entry: on flounder:xfce and
    flounder-sid:xfce (run 47052226564, usb-5-login.png) the password went into
    it and lightdm.log read "Greeter start authentication for
    tunae2epassword25". Fedora's configuration does not set the key and the
    greeter opens on a user list with the password entry focused (bonito:xfce,
    same run, usb-5-greeter.png).
    """
    section, hide = "", False
    for line in conf.splitlines():
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            continue
        key, sep, value = line.partition("=")
        if sep and section in LIGHTDM_SEAT_SECTIONS and key.strip() == "greeter-hide-users":
            hide = value.strip().lower() in ("true", "1", "yes")
    return hide


def greeter_asks_user_name(probe):
    """True when the running greeter opens on a user name entry: GREETER_PROBE text.

    The evidence is the guest's own state, not a list of greeter names:
    - gtkgreet has no user list at all. On yellowfin:xfce (run 46775854481,
      usb-5-greeter.png) it showed "Username:" and took the password as the
      user name (tunaOS#5280).
    - Any LightDM greeter hides the user list when LightDM's configuration
      sets greeter-hide-users=true (lightdm_hides_users).
    `ps -eo comm=` cuts names to 15 characters (lightdm-gtk-greeter reads
    lightdm-gtk-gre), so only the LightDM daemon is matched, not its greeter.
    """
    _, _, rest = probe.partition("--- processes")
    processes, _, conf = rest.partition("--- lightdm.conf")
    names = {line.strip() for line in processes.splitlines()}
    if "gtkgreet" in names:
        return True
    return "lightdm" in names and lightdm_hides_users(conf)


def process_names(probe):
    """The names of the running processes in GREETER_PROBE text."""
    _, _, rest = probe.partition("--- processes")
    return {line.strip() for line in rest.partition("--- lightdm.conf")[0].splitlines()}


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
        elif regreet_is_up(args, shot, png, probe):
            # regreet opens with its Login button focused and one account
            # chosen. It asks for the password only after Login.
            qmp.send_keys("ret")
            time.sleep(5)
            shot("5-greeter-user")
        else:
            pick_greeter_user(shot, qmp, png)
        qmp.send_keys(*E2E_PASSWORD, "ret")
    except DriverError as exc:
        print(f"login: {exc}", file=sys.stderr)


# The middle of the screen, where the DMS greeter draws its card and its user
# list: (left, top, width, height). On a busy wallpaper a read of the whole
# screen is noise: albacore:niri and bonito-rawhide:niri (run 47052226564,
# usb-5-greeter.png) read "4 © Cy Ls ..." and no "Select user...", and the
# contrast read (FORM_FILTER) read no more. A read of this part finds it on
# all four greeter pictures of both cells (tunaOS#5380).
GREETER_CARD = (SCREEN_W // 4, SCREEN_H * 3 // 8, SCREEN_W // 2, SCREEN_H // 2)


def greeter_word(png, match):
    """The first OCR word of the picture for which match(words, i) is true, or None.

    A read of the whole screen first, then of GREETER_CARD.
    """
    for region in (None, GREETER_CARD):
        found = ocr_fallback.words(png) if region is None else ocr_fallback.words(png, region=region)
        hit = match(found)
        if hit is not None:
            return hit
    return None


def pick_greeter_user(shot, qmp, png):
    """Choose the installed account on a greeter that opens on "Select user..." (DMS, niri).

    The DMS greeter of bonito:niri shows a user drop-down and no password
    entry until a user is chosen (karnataka pod, usb-5-greeter.png of medium
    run 45828155977). Other greeters take the password as they are.
    """
    if png is None or not ocr_fallback.ocr_available():
        return
    at = greeter_word(png, lambda found: ocr_fallback.label_at(found, "Select", "user..."))
    if at is None:
        return
    qmp.run(*click_at(at[1] + 40, at[0], SCREEN_W, SCREEN_H))
    time.sleep(3)
    menu = shot("5-greeter-users")
    if menu is None:
        return
    user = greeter_word(menu, lambda found: next((w for w in found if w[0] == E2E_USER), None))
    if user is None:
        return
    qmp.run(*click_at(user[1] + user[3] // 2, user[2] + user[4] // 2, SCREEN_W, SCREEN_H))
    time.sleep(3)
    shot("5-greeter-user")


# How long stage 5 waits for the greeter of a Snapper cell.
GREETER_TIMEOUT = 900
# How long stage 7 waits for the greeter of any cell, after each of its reboots.
SWITCH_GREETER_TIMEOUT = 300
# How often both stages ask.
GREETER_POLL = 10
# From the greeter's session record to a painted greeter.
GREETER_PAINT = 20
# How long a first-boot wizard may hold seat0 before a login greeter replaces it.
WIZARD_GRACE = 60
DISPLAY_MANAGER_USERS = ("gdm", "sddm", "lightdm")
# GDM runs the first-boot wizard as this user, in a session of class `greeter`.
WIZARD_USER = "gnome-initial-setup"


def seat0_users(listing):
    """The users of the sessions on seat0, from `loginctl list-sessions --no-legend`."""
    rows = [line.split() for line in listing.splitlines()]
    return [fields[2] for fields in rows if len(fields) >= 4 and fields[3] == "seat0"]


def wizard_on_seat(listing):
    """True when a first-boot wizard holds seat0 and no other session is there."""
    users = seat0_users(listing)
    return bool(users) and all(user.startswith(WIZARD_USER) for user in users)


def greeter_on_seat(listing):
    """True when a `loginctl list-sessions --no-legend` row is a greeter on seat0.

    Rows: SESSION UID USER SEAT LEADER CLASS TTY ... A greeter has the class
    `greeter` or belongs to the display manager (gdm, gdm-greeter, sddm,
    lightdm).
    """
    for line in listing.splitlines():
        fields = line.split()
        if len(fields) < 4 or fields[3] != "seat0":
            continue
        if "greeter" in fields[5:6] or fields[2].startswith(DISPLAY_MANAGER_USERS):
            return True
    return False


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


def installer_account_login(args, shot, qmp, proof):
    """Stage 5 with an account that the install made: log in, return the stage result."""
    result = {
        "id": "first-boot-setup",
        "note": "login with the account that the install made",
        "guest": proof,
    }
    # Run 50945174477 (snapper:gnome) had a blank screen after the login on
    # both lanes. The suspected cause is a password typed before the greeter
    # existed. That is unproven, and so is the login itself, until an
    # image-installer run passes this stage (tunaOS#5661).
    slow_first_boot = args.cell.startswith("snapper:")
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
    png = settled_shot(shot, "5-greeter")[0] if slow_first_boot else shot("5-greeter")
    pictures = {"5-greeter": png}
    log_in_at_greeter(args, shot, qmp, png, stale)
    time.sleep(60)
    png, dark = settled_shot(shot, "5-login")
    _, sessions = ssh_run(
        args.ssh_port, args.ssh_key, "loginctl list-sessions --no-legend; id tester", user="root"
    )
    seated = user_session(sessions)
    result["status"] = "pass" if seated and not dark else ("fail" if dark else "unverified")
    result["guest"] = f"{proof}\n{sessions}"
    if dark:
        result["error"] = f"{Path(png).name if png else '5-login'}: the screen is blank after the login"
        result["blank-diagnosis"] = desktop_diagnosis(args)
    if not seated:
        if slow_first_boot:
            holder = ", ".join(seat0_users(sessions)) or "nobody"
            unseated = f"no session of {E2E_USER} after the login: seat0 has {holder}; {account_state(args)}"
            result["error"] = f"{result['error']}; {unseated}" if dark else unseated
            result["login-summary"] = login_summary(args, {**pictures, "5-login": png})
        result["login-diagnostics"] = login_diagnostics(args)
    return result


def other_seat_sessions(listing):
    """Ids of the sessions on seat0 that belong to neither the installed user nor the display manager.

    `loginctl list-sessions --no-legend` rows: SESSION UID USER SEAT ... A
    Brussels install autologins the image's own "XFCE User" (run 46065150653,
    usb-5-login.png) next to the account the installer made.
    """
    out = []
    for line in listing.splitlines():
        fields = line.split()
        if len(fields) > 5 and fields[3] == "seat0" and fields[5] == "user" and fields[2] != E2E_USER:
            out.append(fields[0])
    return out


def gdm_user_rank(passwd):
    """Position of the test user among the accounts GDM lists, by uid.

    `getent passwd` text after the `systemctl is-active` line. GDM lists the
    people (uid 1000 and up, with a login shell) and puts the one that logged
    in last first, which on a first boot is nobody: the order is the uid's.
    """
    people = []
    for line in passwd.splitlines():
        fields = line.split(":")
        if len(fields) < 7 or not fields[2].isdigit():
            continue
        uid = int(fields[2])
        if 1000 <= uid < 60000 and not fields[6].endswith(("nologin", "false")):
            people.append((uid, fields[0]))
    names = [name for _, name in sorted(people)]
    return names.index(E2E_USER) if E2E_USER in names else 0


def pick_gdm_user(shot, qmp, rank):
    """Select the RANK-th row of GDM's user list with the keys, then show the password entry."""
    for _ in range(rank):
        qmp.send_keys("down")
    qmp.send_keys("ret")
    time.sleep(3)
    shot("5-greeter-user")


def greeter_lists_users(png):
    """True when the screen is a GDM user list ("Not listed?" under the rows).

    brussels:xfce no-TPM CD lane (run 46229607390, cdrom-5-login.png): nobody
    was logged in, the list held "XFCE User" and "tester", and the driver typed
    the password into the first row.
    """
    if png is None or not ocr_fallback.ocr_available():
        return False
    return ocr_fallback.label_at(ocr_fallback.words(png), "Not", "listed?") is not None


def pick_listed_user(shot, qmp, png):
    """Click the installed account in a greeter that lists several users (GDM), by its OCR word.

    Without OCR the second row is chosen with the keys (the image's account is first).
    """
    if png is not None and ocr_fallback.ocr_available():
        at = next((w for w in ocr_fallback.words(png) if w[0] == E2E_USER), None)
        if at is not None:
            qmp.run(*click_at(at[1] + at[3] // 2, at[2] + at[4] // 2, SCREEN_W, SCREEN_H))
            time.sleep(3)
            shot("5-greeter-user")
            return
    qmp.send_keys("down", "ret")
    time.sleep(3)
    shot("5-greeter-user")


def tpm_row(found):
    """The center of the "TPM" choice when the encryption page is in passphrase mode, or None.

    The niri frontend opens its encryption page on "Passphrase" with the
    entries showing ("Enter passphrase"), even with a TPM (karnataka pod,
    medium run 45828155977). The rows are "Passphrase", "TPM" and
    "TPM + passphrase": the TPM row is the "TPM" word with no "+" beside it.
    """
    if "enter passphrase" not in ocr_fallback.page_text(found):
        return None
    for word in found:
        if word[0] == "TPM" and not any(o[0] == "+" and abs(o[2] - word[2]) <= 8 for o in found):
            return word[1] + word[3] // 2, word[2] + word[4] // 2
    return None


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


# How long the recovery-key page may take to draw the accent button after the
# box is ticked. wolffish:cosmic (image-installer run 48612894514) still drew
# the box empty and no Done button 2 s after the click, so the harness never
# clicked Done; the next screenshot showed both.
ACCENT_BUTTON_WAIT = 20.0


def wait_for_accent_button(shot, wait=ACCENT_BUTTON_WAIT, step=2.0, sleep=time.sleep):
    """Screenshot the ticked page until its accent button shows, or `wait` runs out."""
    waited = 0.0
    while True:
        sleep(step)
        waited += step
        png = shot("4-ticked")
        button = png and ocr_fallback.accent_button(ocr_fallback.raw_rgb(png), SCREEN_W, SCREEN_H)
        if button or waited >= wait:
            return button


def guest_boot_id(args):
    """The live guest's boot id, or None when SSH does not answer."""
    try:
        rc, out = ssh_run(args.ssh_port, args.ssh_key, "cat /proc/sys/kernel/random/boot_id", timeout=20)
    except (subprocess.TimeoutExpired, OSError):
        return None
    return out.strip() if rc == 0 and out.strip() else None


# The live user's clipboard, read on the compositor's own socket (wl-paste
# uses the data-control protocol, so no window needs the focus).
def clipboard_read(wl_paste):
    """The guest command that prints the clipboard with `wl_paste`."""
    return (
        "export XDG_RUNTIME_DIR=/run/user/$(id -u); "
        "WAYLAND_DISPLAY=$(basename \"$(ls -d $XDG_RUNTIME_DIR/wayland-[0-9] 2>/dev/null | head -1)\"); "
        f"export WAYLAND_DISPLAY; timeout 10 {shlex.quote(wl_paste)} --no-newline 2>/dev/null"
    )


# A live image without wl-clipboard (bonito:cosmic, run 46200071843) gets the
# runner's wl-paste for the run. It needs only libc and libwayland-client; the
# copy is used only when ldd finds every library and it runs, else removed.
GUEST_WL_PASTE = "/tmp/e2e-wl-paste"
GUEST_WL_PASTE_FIND = f"command -v wl-paste || {{ [ -x {GUEST_WL_PASTE} ] && echo {GUEST_WL_PASTE}; }}"
GUEST_WL_PASTE_INSTALL = (
    f"cat > {GUEST_WL_PASTE} && chmod 755 {GUEST_WL_PASTE} "
    f"&& ! ldd {GUEST_WL_PASTE} 2>&1 | grep -q 'not found' "
    f"&& {GUEST_WL_PASTE} --version >/dev/null 2>&1 "
    f"|| {{ rm -f {GUEST_WL_PASTE}; exit 1; }}"
)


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


def ocr_install_ended(page, text):
    """True when the header step or the body text says the copy is over.

    The progress log itself says "add a recovery key" on a TPM install
    (wolffish:niri run 49798521546), so body text does not count while the
    header still names the progress page.
    """
    if page.startswith(("recovery", "handoff", "done", "finished")):
        return True
    if page.startswith("installing"):
        return False
    return any(end in text for end in ("recovery key", " is installed", "restart now"))


def unlock_verdict(stage_results, key_opens, source):
    """Stage 4 passes only when the recovery key also opens the disk without the TPM.

    DESKTOP-STANDARD C.4. Stage 6 runs `cryptsetup open --test-passphrase`
    with the key on the installed system and the result lands here. A key
    that OCR read and that does not open the disk is "unverified": OCR can
    read one letter wrong. A key from the AT-SPI tree that does not open the
    disk is a fail."""
    record = next((r for r in stage_results if r.get("id") == "unlock"), None)
    if record is None:
        return
    record["recovery-key-opens-the-disk"] = key_opens
    record["recovery-key-source"] = source
    if record.get("status") != "pass":
        return
    if key_opens is None:
        record["status"] = "unverified"
        # A key read on stage 4 is not tried when the run stops before stage 6
        # (marlin:kde run 46703632252 said "not read" for a key it had read).
        record["note"] = (
            "the run stopped before stage 6, so nobody tried the key without the TPM"
            if record.get("recovery-key-present")
            else "the key was not read, so nobody tried it without the TPM"
        )
    elif not key_opens:
        record["status"] = "unverified" if source == "ocr" else "fail"
        record["note"] = "the recovery key did not open the disk"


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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cell", default="tromso:kde")
    parser.add_argument("--medium", default="medium.iso")
    parser.add_argument("--work", default="e2e-out")
    parser.add_argument("--filesystem", choices=("xfs", "btrfs", "ext4"), default="btrfs")
    parser.add_argument("--boot", choices=("cdrom", "usb", "both"), default="both")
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
        "io.tunaos.Install.Migrate, start that disk without the medium, switch to --candidate, roll back and stop there: "
        "no installer stage runs (GRUB cells only, implies --btrfs-seed)",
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
    if args.btrfs_migrate:
        if args.filesystem != "btrfs":
            parser.error(f"--btrfs-migrate needs a btrfs cell, not --filesystem {args.filesystem}")
        args.btrfs_seed = True
    code, variables = OVMF_FILES[args.secure_boot]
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
