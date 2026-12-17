"""Screen-observed LUKS passphrase gate (tunaOS#4090).

The installed system's passphrase prompt is painted by Plymouth on the
framebuffer. With no `console=ttyS0` in the installed kargs it never reaches
the serial port, so the gate reads the screen the way a user does:

1. poll frames until the passphrase prompt is visible, and record whether it
   is the centred Plymouth prompt or the text-console fallback;
2. keep exactly one frame, captured before any key is pressed;
3. optionally type a wrong passphrase first and require the prompt to return
   without serial evidence of the root filesystem being mounted;
4. type the passphrase and require the prompt to clear.

No frame is captured while a secret is being typed. After a submit, frames are
analysed and deleted; only the pre-entry frame is retained. Secret keystrokes
are never logged and the passphrase is supplied on stdin, not in argv.
"""

import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import time
from pathlib import Path

PROMPT_OBSERVED_BRANDED = "prompt_observed_branded"
PROMPT_OBSERVED_UNBRANDED = "prompt_observed_unbranded"
PROMPT_NOT_OBSERVED = "prompt_not_observed"

# A password word inside the prompt band is enough: the band is the theme's
# prompt overlay, not the desktop. Anywhere else on screen a whole phrase is
# required, so a greeter's "Password" field is not mistaken for a disk prompt.
PROMPT_WORDS = ("password", "passphrase")
PROMPT_PHRASES = (
    "passphrase for disk",
    "password for disk",
    "enter passphrase",
    "disk password",
    "unlock disk",
)
REJECTION_WORDS = ("try again", "incorrect", "no key available")
SERIAL_PROMPT_RE = re.compile(
    rb"passphrase for disk|please enter passphrase|enter passphrase for", re.IGNORECASE
)
SERIAL_ROOT_RE = re.compile(
    rb"Reached target [^\n]*(?:Switch Root|Initrd Root File System|Multi-User System)"
    rb"|Mounted [^\n]*sysroot|login:|TUNAOS_DESKTOP_CONTRACT_|TUNAOS_IMAGE_IDENTITY",
    re.IGNORECASE,
)
SERIAL_EMERGENCY = b"Entering emergency mode"

# Theme geometry (system_files/usr/share/plymouth/themes): a 200x200 sprite
# centred on a black window, the prompt below it. Text-console fallback starts
# at column 0, so centred prompt text plus sprite ink means Plymouth.
LOGO_SIDE = 200
PROMPT_BAND = 160
INK_LEVEL = 48
LOGO_INK_FRACTION = 0.02
UNBRANDED_CONFIRMATIONS = 3

KEY_INTERVAL = 0.05
RETAINED_FRAME = "frame-000.ppm"
POLL_FRAME = "poll.ppm"
MAX_FRAME_RECORDS = 400
WRONG_PASSPHRASES = ("tunaos-wrong-passphrase", "tunaos-wrong-passphrase-2")
PROMPT_TIMEOUT = 600.0
POLL_INTERVAL = 5.0
SETTLE = 8.0
VERDICT_TIMEOUT = 180.0

_PPM_HEADER = re.compile(rb"P6\n([0-9]{1,4}) ([0-9]{1,4})\n255\n")
# Dark UI: invert, then stretch 10%..90% to the full range.
_DARK_UI = bytes(
    max(0, min(255, round(((255 - value) - 25.5) * 255 / 204))) for value in range(256)
)


class ScreenGateError(Exception):
    """Fixed, non-secret failure category."""


def read_ppm(path):
    data = Path(path).read_bytes()
    header = _PPM_HEADER.match(data)
    if not header:
        raise ScreenGateError("invalid_frame")
    width, height = int(header.group(1)), int(header.group(2))
    pixels = data[header.end() :]
    if not (width and height) or len(pixels) != width * height * 3:
        raise ScreenGateError("invalid_frame")
    return width, height, pixels


def write_ppm(path, width, height, pixels):
    with open(path, "xb") as stream:
        stream.write(b"P6\n%d %d\n255\n" % (width, height))
        stream.write(pixels)


def crop(width, height, pixels, x0, y0, x1, y1):
    x0, x1 = max(0, x0), min(width, x1)
    y0, y1 = max(0, y0), min(height, y1)
    if x1 <= x0 or y1 <= y0:
        return 0, 0, b""
    rows = [pixels[(y * width + x0) * 3 : (y * width + x1) * 3] for y in range(y0, y1)]
    return x1 - x0, y1 - y0, b"".join(rows)


def logo_box(width, height):
    side = min(LOGO_SIDE, width, height)
    left, top = width // 2 - side // 2, height // 2 - side // 2
    return left, top, left + side, top + side


def prompt_band(width, height):
    _, _, _, logo_bottom = logo_box(width, height)
    return width // 6, logo_bottom, width - width // 6, logo_bottom + PROMPT_BAND


def logo_present(width, height, pixels):
    box_w, box_h, box = crop(width, height, pixels, *logo_box(width, height))
    if not box:
        return False
    drawn = sum(
        1 for i in range(0, len(box), 3) if max(box[i], box[i + 1], box[i + 2]) >= INK_LEVEL
    )
    return drawn >= LOGO_INK_FRACTION * box_w * box_h


def _ocr_copy(path, width, height, pixels, scale):
    light = pixels.translate(_DARK_UI)
    if scale == 2:
        rows = []
        stride = width * 3
        for y in range(height):
            row = light[y * stride : (y + 1) * stride]
            doubled = b"".join(row[i : i + 3] * 2 for i in range(0, stride, 3))
            rows.extend((doubled, doubled))
        light, width, height = b"".join(rows), width * 2, height * 2
    write_ppm(path, width, height, light)


def _magick():
    if shutil.which("magick"):
        return ["magick"]
    if shutil.which("convert"):
        return ["convert"]
    return None


def _tesseract(path, psm):
    if not shutil.which("tesseract"):
        raise ScreenGateError("ocr_unavailable")
    try:
        result = subprocess.run(
            ["tesseract", str(path), "stdout", "--psm", str(psm)],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise ScreenGateError("ocr_unavailable") from None
    if result.returncode != 0:
        raise ScreenGateError("ocr_failed")
    return (result.stdout or "").lower()


def ocr_frame(path):
    """OCR a frame through the measured dark-UI transform and two layouts."""
    im = _magick()
    if im is None:
        raise ScreenGateError("ocr_unavailable")
    scratch = Path(str(path) + ".ocr")
    scratch.mkdir(mode=0o700, exist_ok=False)
    try:
        texts = []
        for psm in (11, 6):
            copy = scratch / f"full-psm{psm}.ppm"
            converted = scratch / f"full-psm{psm}.png"
            subprocess.run(
                im + [str(path), str(copy)],
                check=True,
                timeout=20,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            subprocess.run(
                im + [str(copy), "-negate", "-level", "10%,90%", "-resize", "200%", str(converted)],
                check=True,
                timeout=20,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            texts.append(_tesseract(converted, psm))
        return "\n".join(texts)
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        raise ScreenGateError("ocr_unavailable") from None
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def normalize(text):
    return re.sub(r"\s+", " ", (text or "").lower())


def _says(text, words):
    flat = normalize(text)
    tight = flat.replace(" ", "")
    return any(word in flat or word.replace(" ", "") in tight for word in words)


def classify_serial_only(text):
    if "emergency mode" in normalize(text) or "emergency shell" in normalize(text):
        return "emergency"
    return "unknown"


def analyse(frame, ocr=ocr_frame, scratch=None):
    """Label one frame. Returns booleans/labels only; OCR text is discarded."""
    width, height, pixels = read_ppm(frame)
    scratch = Path(scratch or Path(frame).parent)
    scratch.mkdir(mode=0o700, parents=True, exist_ok=True)
    center = scratch / "ocr-center.ppm"
    full = scratch / "ocr-full.ppm"
    try:
        band = crop(width, height, pixels, *prompt_band(width, height))
        center_text = ""
        if band[2]:
            _ocr_copy(center, *band, scale=2)
            center_text = ocr(center)
        _ocr_copy(full, width, height, pixels, scale=1)
        full_text = ocr(full)
    finally:
        for path in (center, full):
            try:
                path.unlink()
            except FileNotFoundError:
                pass
    centred = _says(center_text, PROMPT_WORDS)
    anywhere = centred or _says(full_text, PROMPT_PHRASES)
    logo = logo_present(width, height, pixels)
    branded = centred and logo
    if branded:
        label = "prompt_branded"
    elif anywhere:
        label = "prompt_unbranded"
    else:
        label = classify_serial_only(full_text)
    return {
        "label": label,
        "prompt": anywhere,
        "branded": branded,
        "prompt_centred": centred,
        "logo": logo,
        "rejection_text": _says(center_text + "\n" + full_text, REJECTION_WORDS),
    }


def key_for(char):
    if char.isascii() and char.isalpha():
        return char.lower() if char.islower() else "shift-" + char.lower()
    if char.isdigit():
        return char
    return {
        " ": "spc",
        "-": "minus",
        "_": "shift-minus",
        ".": "dot",
        ",": "comma",
        "/": "slash",
        ":": "shift-semicolon",
        ";": "semicolon",
        "'": "apostrophe",
        '"': "shift-apostrophe",
        "(": "shift-9",
        ")": "shift-0",
        "=": "equal",
        "+": "shift-equal",
        "[": "bracket_left",
        "]": "bracket_right",
        "$": "shift-4",
        "&": "shift-7",
        "!": "shift-1",
        "\\": "backslash",
        ">": "shift-dot",
    }.get(char)


def monitor_command(path, value, timeout=10):
    """One bounded HMP exchange; raises a fixed category on failure."""
    if "\n" in value or "\r" in value:
        raise ScreenGateError("monitor_command_invalid")
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(timeout)
            sock.connect(str(path))

            def read_prompt():
                data = b""
                while not data.rstrip().endswith(b"(qemu)"):
                    chunk = sock.recv(65536)
                    if not chunk:
                        raise ScreenGateError("monitor_disconnected")
                    data += chunk
                    if len(data) > 1024 * 1024:
                        raise ScreenGateError("monitor_response_too_large")
                return data

            read_prompt()
            sock.sendall(value.encode() + b"\n")
            result = read_prompt()
    except (socket.timeout, OSError):  # noqa: UP041
        raise ScreenGateError("monitor_io_error") from None
    if b"Error" in result or b"unknown command" in result.lower():
        raise ScreenGateError("monitor_command_failed")
    return result


class ScreenGate:
    def __init__(
        self,
        output,
        passphrase,
        *,
        capture,
        ocr=ocr_frame,
        sendkey,
        poll_serial,
        clock=time.time,
        sleep=time.sleep,
        log=lambda line: None,
        wrong_first=False,
        observe_only=False,
        prompt_timeout=PROMPT_TIMEOUT,
        interval=POLL_INTERVAL,
        settle=SETTLE,
        verdict_timeout=VERDICT_TIMEOUT,
    ):
        keys = [key_for(char) for char in passphrase]
        if not keys or None in keys:
            # Do not name the offending character: it is part of the secret.
            raise ScreenGateError("passphrase_not_typeable")
        wrong = next(w for w in WRONG_PASSPHRASES if w != passphrase)
        wrong_keys = [key_for(char) for char in wrong]
        output = Path(output)
        output.mkdir(mode=0o700, parents=False, exist_ok=False)
        self.output = output
        self._passphrase_keys = keys
        self._wrong_keys = wrong_keys
        self._capture_frame = capture
        self._ocr = ocr
        self._sendkey = sendkey
        self._poll_serial = poll_serial
        self.clock = clock
        self.sleep = sleep
        self.log = log
        self.wrong_first = wrong_first
        # Observe-only mode proves TPM auto-unlock: no key is typed, and root
        # on serial before any prompt is success. The normal gate must ignore
        # that shortcut, because an installed boot may reach login before the
        # prompt would have appeared.
        self.observe_only = observe_only
        self.prompt_timeout = prompt_timeout
        self.interval = interval
        self.settle = settle
        self.verdict_timeout = verdict_timeout
        self.started = clock()
        self.captures = 0
        self._entering = False
        self._serial_mark = 0
        self.report = {
            "kind": "installed_boot_screen_gate",
            "status": "observing",
            "observations": {
                "prompt": PROMPT_NOT_OBSERVED,
                "wrong_password": "not_attempted",
                "unlocked": False,
                "reached_session": False,
            },
            "serial": {"prompt_seen": False, "root_after_wrong_password": False},
            "frames": [],
            "secret_entries": [],
            "errors": [],
        }
        self._write()

    def _write(self):
        path = self.output / "observations.json"
        tmp = self.output / ".observations.json.tmp"
        with open(tmp, "w", encoding="utf-8") as stream:
            json.dump(self.report, stream, indent=2)
            stream.write("\n")
        os.replace(tmp, path)

    def _observe(self, key, value):
        self.report["observations"][key] = value
        shown = ("yes" if value else "no") if isinstance(value, bool) else value
        self.log(f"LUKS_SCREEN {key}={shown}")
        self._write()

    def _finish(self, status):
        self.report["status"] = status
        self.log(f"LUKS_SCREEN status={status}")
        self._write()
        return self.report["observations"]

    def _serial(self):
        data = self._poll_serial()
        if not self.report["serial"]["prompt_seen"] and SERIAL_PROMPT_RE.search(data):
            self.report["serial"]["prompt_seen"] = True
        return data

    def _frame(self, phase, retain):
        """Capture and label one frame. retain=False deletes it afterwards."""
        if self._entering:
            raise ScreenGateError("capture_during_secret_entry")
        poll = self.output / POLL_FRAME
        if poll.exists():
            poll.unlink()
        self.captures += 1
        try:
            self._capture_frame(poll)
            read_ppm(poll)  # validate before OCR
            digest = hashlib.sha256(poll.read_bytes()).hexdigest()
            verdict = analyse(poll, self._ocr, self.output)
        except Exception as error:  # noqa: BLE001 - fixed category only
            if poll.exists():
                poll.unlink()
            category = (
                str(error)
                if isinstance(error, ScreenGateError)
                else "local_io_error"
                if isinstance(error, OSError)
                else "internal_error"
            )
            if len(self.report["errors"]) < MAX_FRAME_RECORDS:
                self.report["errors"].append({"phase": phase, "category": category})
            if category == "ocr_unavailable":
                raise ScreenGateError("ocr_unavailable") from None
            return None
        record = {
            "phase": phase,
            "elapsed_seconds": round(self.clock() - self.started, 3),
            "sha256": digest,
            "classification": verdict["label"],
        }
        if retain:
            os.replace(poll, self.output / RETAINED_FRAME)
            self.report["retained_frame"] = dict(
                record, file=RETAINED_FRAME, captured_before_secret_entry=True
            )
        else:
            poll.unlink()
        if len(self.report["frames"]) < MAX_FRAME_RECORDS:
            self.report["frames"].append(record)
        return verdict

    def await_prompt(self):
        deadline = self.clock() + self.prompt_timeout
        unbranded = 0
        outcome = PROMPT_NOT_OBSERVED
        while True:
            serial = self._serial()
            if SERIAL_EMERGENCY in serial:
                self.report["serial"]["emergency_seen"] = True
                break
            # Observe-only (TPM auto-unlock) succeeds as soon as root is
            # mounted with no prompt. In the normal passphrase gate this is
            # NOT a prompt outcome: it keeps waiting for the real prompt.
            if self.observe_only and SERIAL_ROOT_RE.search(serial):
                self.report["serial"]["root_before_prompt"] = True
                self._observe("root_before_prompt", True)
                break
            verdict = self._frame("before_secret_entry", retain=True)
            if verdict is not None:
                if verdict["branded"]:
                    outcome = PROMPT_OBSERVED_BRANDED
                    break
                if verdict["prompt"]:
                    unbranded += 1
                    if unbranded >= UNBRANDED_CONFIRMATIONS:
                        outcome = PROMPT_OBSERVED_UNBRANDED
                        break
                else:
                    unbranded = 0
                if verdict["label"] == "emergency":
                    break
            if self.clock() >= deadline:
                break
            self.sleep(self.interval)
        self._observe("prompt", outcome)
        return outcome

    def _enter(self, keys, kind):
        captures = self.captures
        self._serial_mark = len(self._poll_serial())
        self._entering = True
        try:
            for key in [*keys, "ret"]:
                self._sendkey(key)
                self.sleep(KEY_INTERVAL)
        except ScreenGateError:
            raise
        except Exception:  # noqa: BLE001 - never echo a key or monitor reply
            raise ScreenGateError("sendkey_failed") from None
        finally:
            self._entering = False
        self.report["secret_entries"].append(
            {"kind": kind, "frames_captured_during_entry": self.captures - captures}
        )
        self._write()
        return self.clock()

    def _root_on_serial(self):
        return bool(SERIAL_ROOT_RE.search(self._serial()[self._serial_mark :]))

    def await_rejection(self, submitted):
        deadline = submitted + self.verdict_timeout
        self.sleep(self.settle)
        result = "not_rejected"
        prompts = 0
        rejection_text = False
        while True:
            if self._root_on_serial():
                self.report["serial"]["root_after_wrong_password"] = True
                result = "accepted"
                break
            verdict = self._frame("after_wrong_submit", retain=False)
            if verdict is not None:
                prompts = prompts + 1 if verdict["prompt"] else 0
                rejection_text = rejection_text or verdict["rejection_text"]
                if prompts >= 2:
                    result = "rejected"
                    break
            if self.clock() >= deadline:
                break
            self.sleep(self.interval)
        self.report["rejection_text_seen"] = rejection_text
        self._observe("wrong_password", result)
        return result

    def await_unlock(self, submitted):
        deadline = submitted + self.verdict_timeout
        self.sleep(self.settle)
        cleared = 0
        signal = None
        while True:
            if self._root_on_serial():
                signal = "serial"
                break
            verdict = self._frame("after_submit", retain=False)
            if verdict is not None:
                cleared = 0 if verdict["prompt"] else cleared + 1
                if cleared >= 2:
                    signal = "screen"
                    break
            if self.clock() >= deadline:
                break
            self.sleep(self.interval)
        self.report["unlock_signal"] = signal
        self._observe("unlocked", signal is not None)
        return signal is not None

    def run(self):
        try:
            if self.await_prompt() == PROMPT_NOT_OBSERVED:
                return self._finish("prompt_not_observed")
            if self.wrong_first:
                submitted = self._enter(self._wrong_keys, "wrong_passphrase")
                if self.await_rejection(submitted) != "rejected":
                    return self._finish("wrong_password_not_rejected")
            submitted = self._enter(self._passphrase_keys, "passphrase")
            if not self.await_unlock(submitted):
                return self._finish("not_unlocked")
            return self._finish("unlocked")
        except Exception as error:  # noqa: BLE001 - fixed category only
            self.report["error_category"] = (
                str(error) if isinstance(error, ScreenGateError) else "internal_error"
            )
            return self._finish("gate_error")

    def reached_session(self, reached):
        self._observe("reached_session", bool(reached))
