#!/usr/bin/env python3
"""Drive the FIRST boot of a LUKS-installed system over the QEMU serial.

With first-boot TPM2 enrollment (fisherman#48), the first installed boot
still needs a key at the cryptsetup prompt — the TPM token isn't enrolled
yet. This connects to the QEMU serial unix socket, unlocks the disk, waits
for the first-boot enrollment oneshot to run (login reached + a grace
period), then powers the guest off via the monitor socket. The SECOND boot
(driven by iso-e2e.sh) then proves TPM auto-unlock: no passphrase prompt.

Usage:
  luks-first-boot.py <serial.sock> <monitor.sock> <passphrase> [timeout] [contract_wait]
  luks-first-boot.py <serial.sock> <monitor.sock> --passphrase-stdin [timeout] [contract_wait]

The --passphrase-stdin form reads the secret from stdin so it never appears
in argv, and the serial transcript is redacted with the same value.

By default the passphrase is injected at the text cryptsetup prompt on
serial. The installed system's normal kargs (`rhgb quiet`, no serial
console) put the prompt on Plymouth instead, where serial never sees it
(tunaOS#4090). Set TUNAOS_LUKS_SCREEN_OUTPUT=<new dir> to drive the
graphical prompt instead:
  TUNAOS_LUKS_SCREEN_VNC       QEMU VNC unix socket (optional; HMP
                               screendump fallback)
  TUNAOS_LUKS_SCREEN_WRONG_FIRST=1
                               type a wrong passphrase first and require the
                               prompt to come back with no root on serial
  TUNAOS_LUKS_SCREEN_OBSERVE_ONLY=1
                               type nothing: used for the TPM auto-unlock
                               boot, where root on serial first is success

Exit 0 on success (passphrase accepted + userspace reached), non-zero else.
"""

import os
import re
import socket
import sys
import time
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from lib.luks_secret import RedactedSerial, read_passphrase

serial_path, monitor_path = sys.argv[1], sys.argv[2]
if len(sys.argv) > 3 and sys.argv[3] == "--passphrase-stdin":
    try:
        passphrase = read_passphrase()
    except (ValueError, OSError):
        raise SystemExit("protected passphrase input unavailable or invalid") from None
    args = sys.argv[4:]
else:
    # Legacy positional form for local tests/tools. The value is a test
    # fixture, never a user secret.
    if len(sys.argv) < 4:
        raise SystemExit("missing passphrase")
    passphrase = sys.argv[3]
    args = sys.argv[4:]
timeout = int(args[0]) if args else 900
contract_wait = int(args[1]) if len(args) > 1 else 0

serial_output = RedactedSerial(passphrase, sys.stdout.buffer)


def connect(path, tries=60):
    for _ in range(tries):
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.connect(path)
            s.settimeout(5)
            return s
        except OSError:
            time.sleep(1)
    raise SystemExit(f"could not connect to {path}")


ser = connect(serial_path)
buf = b""
deadline = time.time() + timeout
sent = False
reached_login = False
login_at = None

# How long past login to keep draining the serial waiting for the desktop
# contract marker. 0 disables the wait entirely (the historic behaviour).
#
# The LUKS passphrase gate used to power the guest off 60s after login, which
# proves the disk unlocked and userspace came up -- and nothing at all about
# whether a desktop session followed. tunaos-desktop-contract.service is
# WantedBy=graphical.target and Requires=display-manager.service, so its
# marker is the first evidence that the DM actually started on the INSTALLED
# system rather than the live ISO.
CONTRACT_RE = re.compile(r"TUNAOS_DESKTOP_CONTRACT_(OK|FAIL)")
contract_result = None
emergency_seen = False
screen_gate = None


def emit(data):
    if data:
        serial_output.write(data)
        sys.stdout.flush()


def harvest_emergency(ser):
    print("\n>>> emergency shell detected; harvesting rdsosreport", flush=True)
    ser.sendall(b"\n")
    time.sleep(3)
    ser.sendall(b"cat /run/initramfs/rdsosreport.txt 2>/dev/null || true\n")
    time.sleep(5)
    ser.sendall(b"journalctl -b --no-pager -n 120 2>/dev/null || true\n")
    # Drain whatever the guest prints for a bounded window.
    drain_until = time.time() + 30
    while time.time() < drain_until:
        try:
            d = ser.recv(4096)
            if d:
                emit(d)
        except socket.timeout:  # noqa: UP041 - the tests replace the socket module
            # Expected: the guest is simply quiet right now.
            pass


def pump_serial():
    """Read one serial chunk; echo it redacted into the evidence transcript."""
    global buf
    try:
        d = ser.recv(4096)
    except socket.timeout:  # noqa: UP041 - the tests replace the socket module
        return buf
    if d:
        buf += d
        emit(d)
    return buf


def finish(code):
    serial_output.finish()
    sys.exit(code)


# The unedited installed boot has `rhgb quiet` and no serial console, so its
# prompt exists only on screen (tunaOS#4090). Serial stays an independent
# signal on this path: read and recorded, never typed into.
screen_output = os.environ.get("TUNAOS_LUKS_SCREEN_OUTPUT", "").strip()
if screen_output:
    from lib import luks_screen

    def _recv_exact(sock, size):
        data = bytearray()
        while len(data) < size:
            chunk = sock.recv(size - len(data))
            if not chunk:
                raise OSError("VNC connection closed")
            data.extend(chunk)
        return bytes(data)

    def capture_vnc(vnc, path):
        """Bounded raw RFB capture; no input, one shared client."""
        import struct

        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(5)
            sock.connect(vnc)
            if _recv_exact(sock, 12) != b"RFB 003.008\n":
                raise OSError("not an RFB 3.8 server")
            sock.sendall(b"RFB 003.008\n")
            count = _recv_exact(sock, 1)[0]
            if count == 0 or 1 not in _recv_exact(sock, count):
                raise OSError("no unauthenticated VNC security type")
            sock.sendall(b"\x01")
            if _recv_exact(sock, 4) != b"\0\0\0\0":
                raise OSError("VNC authentication failed")
            sock.sendall(b"\x01")
            init = _recv_exact(sock, 24)
            width, height = struct.unpack("!HH", init[:4])
            name_len = struct.unpack("!I", init[20:24])[0]
            _recv_exact(sock, name_len)
            if not (1 <= width <= 4096 and 1 <= height <= 4096):
                raise OSError("VNC geometry out of range")
            # 32bpp little-endian true-colour: wire order B,G,R,pad.
            sock.sendall(
                b"\x00\0\0\0" + struct.pack("!BBBBHHHBBB3x", 32, 24, 0, 1, 255, 255, 255, 16, 8, 0)
            )
            sock.sendall(b"\x02\0\x00\x01\0\0\0\0")  # raw encoding
            sock.sendall(b"\x03\0\0\0\0\0" + struct.pack("!HH", width, height))
            _, _, rectangles = struct.unpack("!BBH", _recv_exact(sock, 4))
            if not 1 <= rectangles <= 4096:
                raise OSError("unsupported VNC rectangle count")
            rgb = bytearray(width * height * 3)
            for _ in range(rectangles):
                x, y, w, h, encoding = struct.unpack("!HHHHi", _recv_exact(sock, 12))
                if encoding != 0 or not (w > 0 and h > 0 and x + w <= width and y + h <= height):
                    raise OSError("unsupported VNC rectangle")
                raw = _recv_exact(sock, w * h * 4)
                for row in range(h):
                    src = row * w * 4
                    dst = ((y + row) * width + x) * 3
                    rgb[dst : dst + w * 3] = b"".join(
                        raw[src + i * 4 + 2 : src + i * 4 + 3]
                        + raw[src + i * 4 + 1 : src + i * 4 + 2]
                        + raw[src + i * 4 : src + i * 4 + 1]
                        for i in range(w)
                    )
        if Path(path).exists():
            raise OSError("frame already exists")
        luks_screen.write_ppm(path, width, height, bytes(rgb))

    def capture(path):
        vnc = os.environ.get("TUNAOS_LUKS_SCREEN_VNC", "").strip()
        if vnc and Path(vnc).is_socket():
            try:
                capture_vnc(vnc, path)
                return
            except Exception:  # noqa: BLE001 - fall back to the same frame via HMP
                if Path(path).exists():
                    Path(path).unlink()
        luks_screen.monitor_command(monitor_path, f"screendump {path}")

    try:
        screen_gate = luks_screen.ScreenGate(
            screen_output,
            passphrase,
            capture=capture,
            sendkey=lambda key: luks_screen.monitor_command(monitor_path, f"sendkey {key}"),
            poll_serial=lambda: pump_serial(),
            clock=time.time,
            sleep=time.sleep,
            log=lambda line: print("\n" + line, flush=True),
            wrong_first=os.environ.get("TUNAOS_LUKS_SCREEN_WRONG_FIRST") == "1",
            observe_only=os.environ.get("TUNAOS_LUKS_SCREEN_OBSERVE_ONLY") == "1",
            prompt_timeout=min(luks_screen.PROMPT_TIMEOUT, timeout),
        )
    except (luks_screen.ScreenGateError, OSError):
        print("\n!!! screen unlock gate could not start", flush=True)
        finish(1)
    if screen_gate.observe_only:
        # TPM auto-unlock verification: no key is typed. A prompt means the
        # disk is still locked; reaching the root filesystem first means it
        # unlocked unattended.
        observed = screen_gate.await_prompt()
        if observed != luks_screen.PROMPT_NOT_OBSERVED:
            print("\n!!! passphrase prompt appeared; TPM did not unlock", flush=True)
            finish(4)
        if screen_gate.report["serial"].get("root_before_prompt"):
            print("\n>>> no passphrase prompt; root filesystem reached", flush=True)
            finish(0)
        print("\n!!! no passphrase prompt, but the boot never reached root", flush=True)
        finish(3)
    observed = screen_gate.run()
    if observed["prompt"] == luks_screen.PROMPT_NOT_OBSERVED:
        print("\n!!! passphrase prompt never appeared on screen", flush=True)
        finish(2)
    if observed["wrong_password"] not in ("rejected", "not_attempted"):
        print("\n!!! wrong passphrase was not rejected", flush=True)
        finish(6)
    if not observed["unlocked"]:
        print("\n!!! first boot never reached userspace after unlock", flush=True)
        finish(3)
    print("\n>>> passphrase typed on screen; the prompt cleared", flush=True)
    sent = True
    # The screen gate used the original timeout as its prompt budget. Start
    # the post-unlock wait now: 60s first-boot enrollment + the contract
    # wait + a margin, instead of inheriting a deadline the gate may have
    # already consumed.
    deadline = time.time() + 60 + contract_wait + 60


while time.time() < deadline:
    pump_serial()

    text = buf[-4000:].decode("utf-8", "replace")

    # Serial-path injection. In screen mode the gate already typed the
    # passphrase and `sent` is True; this stays off the secret.
    if not sent and "passphrase for disk root" in text.lower():
        print("\n>>> injecting LUKS passphrase", flush=True)
        ser.sendall(passphrase.encode() + b"\n")
        sent = True
        time.sleep(2)

    # No serial console means no serial getty; the runtime checks write the
    # desktop contract and identity markers to /dev/ttyS0 directly.
    if not reached_login and (
        "login:" in text
        or "Reached target" in text
        and "Multi-User" in text
        or contract_result is not None
        or "TUNAOS_IMAGE_IDENTITY" in text
    ):
        reached_login = True
        login_at = time.time()
        print("\n>>> userspace reached; letting first-boot enrollment run", flush=True)

    # Initramfs gave up: userspace will never come. Capture the diagnosis the
    # emergency shell offers, then stop burning the timeout.
    if not emergency_seen and not reached_login and "Entering emergency mode" in text:
        emergency_seen = True
        harvest_emergency(ser)
        break

    # Scan the WHOLE buffer, not the 4000-byte window above: the contract
    # marker is a single line emitted once, and at 10s-ish poll granularity a
    # burst of systemd output can push it out of the window between reads.
    if contract_result is None:
        m = CONTRACT_RE.search(buf.decode("utf-8", "replace"))
        if m:
            contract_result = m.group(1).lower()
            print(f"\n>>> desktop contract marker seen: {contract_result}", flush=True)

    # Give the multi-user first-boot oneshot time to enroll, then power off.
    if reached_login and login_at and time.time() - login_at > 60:
        # Enrollment window is done. Keep draining only if we were asked to
        # wait for the contract and it has not arrived yet.
        if contract_wait <= 0 or contract_result is not None:
            break
        if time.time() - login_at > 60 + contract_wait:
            print(
                f"\n!!! no desktop contract marker within {contract_wait}s of login",
                flush=True,
            )
            break

if screen_gate is not None:
    screen_gate.reached_session(contract_result == "ok")

if not sent:
    print("\n!!! passphrase prompt never appeared", flush=True)
    finish(2)
if not reached_login:
    print("\n!!! first boot never reached userspace after unlock", flush=True)
    finish(3)

# Graceful power off so swtpm state + LUKS metadata flush cleanly.
#
# Unless the caller still has work to do inside this guest. iso-e2e.sh
# photographs the installed desktop on THIS boot (a powerdown sent here raced
# that capture and left a black frame, tunaOS#979), and its greeter-login
# phase logs in over SSH and sendkey. So iso-e2e.sh always sets
# TUNAOS_LUKS_NO_POWEROFF=1 and powers the guest down itself afterwards.
if os.environ.get("TUNAOS_LUKS_NO_POWEROFF") == "1":
    print("\n>>> leaving the guest running for the caller's session phase", flush=True)
    print(
        f"LUKS_FIRST_BOOT_DESKTOP_CONTRACT={contract_result or 'absent'}",
        flush=True,
    )
    finish(0)

try:
    mon = connect(monitor_path, tries=5)
    mon.sendall(b"system_powerdown\n")
    time.sleep(8)
except (OSError, socket.timeout) as e:  # noqa: UP041
    print(f"powerdown note: {e}", flush=True)
print("\n>>> first boot complete (passphrase accepted, enrollment window elapsed)", flush=True)
# A single machine-readable line for iso-e2e.sh to harvest. "absent" is
# deliberately distinct from "fail": fail means the contract ran and the
# desktop was wrong; absent means nothing ever emitted a marker, which is
# usually the DM not starting -- a different fault at a different layer.
print(
    f"LUKS_FIRST_BOOT_DESKTOP_CONTRACT={contract_result or 'absent'}",
    flush=True,
)
finish(0)
