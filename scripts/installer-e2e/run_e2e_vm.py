"""QEMU command lines, QMP/VNC screens, recording, ssh access and boot teardown for run_e2e.py (tunaOS#5052)."""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

from driver import DriverError
from stages import stage_ids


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
):
    """QEMU command booting the medium bytes as CD-ROM or as a USB disk."""
    work = Path(work)
    cmd = [
        "qemu-system-x86_64",
        "-machine",
        "q35",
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
        "virtio-blk-pci,drive=target,serial=TARGET",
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


def ssh_run(ssh_port, key_path, *remote, user="liveuser", timeout=120):
    """Run one command in the guest; return (rc, stdout)."""
    proc = subprocess.run(
        [*ssh_base(ssh_port, key_path, user), "--", *remote],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    return proc.returncode, proc.stdout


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


def stalled_stage(stage_results):
    """The id of the first stage with no result yet: where a lane stopped."""
    done = {r.get("id") for r in stage_results}
    return next((i for i in stage_ids() if i not in done), "switch-rollback")


SCREEN_W, SCREEN_H = 1280, 800


# The account the first-boot setup makes (and the login the harness drives).
E2E_USER, E2E_PASSWORD = "tester", "tunae2epassword25"
