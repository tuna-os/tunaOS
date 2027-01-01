"""QMP client and VNC screendump of the installer e2e harness.

Split out of run_e2e.py (tunaOS#5052); run_e2e re-exports every name.
"""

from __future__ import annotations

import json
import socket
import sys
import time
from pathlib import Path

from driver import DriverError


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
        """Press QMP keys one at a time (OCR fallback path, no AT-SPI).

        A tuple is one chord: its keys are held together."""
        for key in keys:
            chord = key if isinstance(key, tuple) else (key,)
            self.run(
                {
                    "execute": "send-key",
                    "arguments": {
                        "keys": [{"type": "qcode", "data": q} for q in chord],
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


class QmpEvents:
    """A monitor of its own that stays connected, to see the events of the VM."""

    def __init__(self, sock):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.buffer = b""
        self.events = []
        try:
            self.sock.settimeout(15)
            self.sock.connect(str(sock))
            self._line()  # the greeting
            self.sock.sendall(b'{"execute": "qmp_capabilities"}\n')
            while "return" not in self._line():
                pass
            self.sock.setblocking(False)
        except (OSError, ValueError, DriverError) as exc:
            self.sock.close()
            raise DriverError(f"QMP events: {exc}") from exc

    def _line(self):
        while b"\n" not in self.buffer:
            data = self.sock.recv(4096)
            if not data:
                raise DriverError("QMP connection closed")
            self.buffer += data
        line, self.buffer = self.buffer.split(b"\n", 1)
        return json.loads(line)

    def count(self, name):
        """How often the event `name` has arrived since the connection."""
        while True:
            try:
                msg = self._line()
            except BlockingIOError:
                return self.events.count(name)
            self.events.append(msg.get("event"))

    def seen(self, name):
        """True when the event `name` has arrived since the connection."""
        return self.count(name) > 0

    def close(self):
        self.sock.close()


def _recv_exact(sock, size):
    data = bytearray()
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise DriverError("VNC: the server closed the connection")
        data += chunk
    return bytes(data)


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
