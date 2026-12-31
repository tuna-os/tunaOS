#!/usr/bin/env python3
"""Capture AND VERIFY an installer click-through walkthrough via the QEMU monitor.

Drives the running installer with hardware-level key events (HMP `sendkey`)
and captures each screen with `screendump` — compositor-agnostic (KDE/COSMIC/
Niri/XFCE all work), no ydotool/Wayland tooling needed in the guest.

Capturing frames is not evidence on its own, so this also asserts (TAP output):

  1. RENDERS   — each frame has real content (grayscale stddev above a floor),
                 catching a blank/crashed window that a screenshot alone hides.
  2. ADVANCES  — consecutive frames differ, proving the installer actually
                 steps forward instead of sitting on one screen (or a modal
                 error dialog) while we happily collect identical PNGs.
  3. SCREENS   — OCR each frame and match it against tests/installer-screens.yaml
                 so we know WHICH screens this frontend reached. Because the
                 five frontends are independent forks, this is the only check
                 that catches feature drift between them.

Writes <outdir>/walkthrough-<flavor>.json summarising the screens reached, which
feeds the per-frontend parity matrix in docs/INSTALLER-FRONTENDS.md.

Rendering caveat: Smithay compositors (niri, xfwl4) need virgl to render at all,
so on a GPU-less runner their frames are legitimately blank. Pass --strict only
where rendering is expected (kde/cosmic/gnome in CI, everything on an iGPU host).

Usage:
  installer-walkthrough.py <monitor.sock> <outdir> [steps] [flavor] [--strict] [--spec FILE]
Exit: 0 if all enforced checks pass (non-strict never fails on render/advance).

Environment:
  TBOX_WALKTHROUGH_VNC_PORT    TCP port for the VNC bridge (default 5998).
  TBOX_WALKTHROUGH_WAIT_SCALE  multiplier on every settle wait (default 1).
                               The waits give a real guest time to redraw;
                               the test suite drives a fake monitor that
                               answers instantly and sets 0.
  TBOX_WALKTHROUGH_STOP_AT_HOSTNAME
                               "true" stops the walk at a summary screen with a
                               readable hostname, before a key can start the
                               install (#5533). Default: take every step.
"""
import glob
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "installer-e2e"))
import proposed_hostname

args = [a for a in sys.argv[1:] if not a.startswith("--")]
flags = [a for a in sys.argv[1:] if a.startswith("--")]
mon_path = args[0]
outdir = args[1]
steps = int(args[2]) if len(args) > 2 else 8
flavor = args[3] if len(args) > 3 else "de"
strict = "--strict" in flags
spec_path = next((f.split("=", 1)[1] for f in flags if f.startswith("--spec=")),
                 os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "..", "tests", "installer-screens.yaml"))
# QEMU's screendump answers "Error: no surface" the moment a Wayland compositor
# scans out through virgl — which is every session this harness exists to
# photograph on a GPU host. So on the one path where cosmic, niri and xfwl4
# actually render, screendump captures nothing at all. The VNC *client* path
# still works; iso-e2e.sh has done it this way since #844.
vnc_sock = next((f.split("=", 1)[1] for f in flags if f.startswith("--vnc=")),
                os.path.join(outdir, "vnc.sock"))
vnc_port = int(os.environ.get("TBOX_WALKTHROUGH_VNC_PORT", "5998"))
wait_scale = float(os.environ.get("TBOX_WALKTHROUGH_WAIT_SCALE", "1"))
stop_at_hostname = os.environ.get("TBOX_WALKTHROUGH_STOP_AT_HOSTNAME") == "true"
os.makedirs(outdir, exist_ok=True)

BLANK_STDDEV = 0.02   # same floor iso-e2e.sh uses for "screen looks blank"
DIFF_PIXELS = 500     # pixels that must change for a frame to count as "advanced"


def settle(seconds):
    """Give the guest *seconds* (times TBOX_WALKTHROUGH_WAIT_SCALE) to redraw."""
    time.sleep(seconds * wait_scale)


_tap = []
_fails = 0


def tap(ok, desc, diagnostic="", enforced=True):
    """Record a TAP assertion. Non-enforced ones report but never fail."""
    global _fails
    print(f"{'ok' if ok else 'not ok'} - {desc}", flush=True)
    # Only explain failures. Printing the diagnostic unconditionally produced
    # self-contradicting output like "ok - reached 'welcome' screen" followed
    # by "# not found in any frame's text", which made a passing run read as a
    # failing one.
    if diagnostic and not ok:
        print(f"  # {diagnostic}", flush=True)
    _tap.append({"ok": bool(ok), "desc": desc, "enforced": enforced})
    if not ok and enforced:
        _fails += 1


def note(msg):
    """Print a neutral TAP comment that is true regardless of pass/fail."""
    print(f"  # {msg}", flush=True)


# Set to a description of the first HMP command that found the monitor gone.
# QEMU removes its monitor socket when the guest powers off or the process
# dies, so a missing/refusing socket mid-walk means the VM is gone — e.g.
# run 40309516730's gnome leg, whose focus sweep activated a power-off control
# at step 10 and then crashed the harness with FileNotFoundError before any
# verdict or JSON was written.
vm_gone = None


def monitor_lost(cmd, error):
    """Record the first HMP command that found the monitor gone."""
    global vm_gone
    if vm_gone is None:
        vm_gone = f"{cmd.split()[0]}: {error.strerror}"
        print(f"!!! QEMU monitor gone ({vm_gone}) — the VM powered off "
              f"or crashed", flush=True)


def hmp(cmd):
    """Send one HMP command over the monitor socket, return the reply.

    Returns "" and records vm_gone if the monitor is no longer there.
    """
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        s.connect(mon_path)
    except (FileNotFoundError, ConnectionRefusedError) as e:
        s.close()
        monitor_lost(cmd, e)
        return ""
    s.settimeout(5)
    settle(0.2)
    try:
        s.recv(65536)  # drain banner
    except socket.timeout:
        pass
    s.sendall(cmd.encode() + b"\n")
    settle(0.4)
    out = b""
    try:
        while True:
            d = s.recv(65536)
            if not d:
                break
            out += d
    except socket.timeout:
        pass
    s.close()
    return out.decode("utf-8", "replace")


def hmp_batch(cmds):
    """Send many HMP commands over one monitor connection.

    QEMU keeps the connection open after a reply, so each hmp() call waits for
    its 5 second timeout. A sweep of about 70 keys would need 7 minutes that
    way. Here the next command follows the prompt that ends a reply.
    """
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(1)

        def wait_for_prompt():
            reply = b""
            try:
                while b"(qemu) " not in reply:
                    data = s.recv(65536)
                    if not data:
                        # No more replies. If the VM is gone, the next send
                        # or the next connection fails.
                        break
                    reply += data
            except socket.timeout:
                pass

        cmd = cmds[0]
        try:
            s.connect(mon_path)
            wait_for_prompt()  # the banner
            for cmd in cmds:
                s.sendall(cmd.encode() + b"\n")
                wait_for_prompt()
                # sendkey holds a key for 100 ms.
                settle(0.15)
        except (FileNotFoundError, ConnectionError) as e:
            monitor_lost(cmd, e)
        except socket.timeout:
            print(f"!!! QEMU monitor did not accept '{cmd}' — the rest of the "
                  f"keys were not sent", flush=True)


def vnc_capture(png):
    """Capture via the VNC client. Returns True if a non-empty PNG landed.

    vncdo speaks TCP, so bridge the unix socket for the moment of capture —
    the same trick iso-e2e.sh's screenshot() uses. Silent-and-false when the
    socket or tooling is absent, so the screendump path can still run.
    """
    if not (os.path.exists(vnc_sock)
            and shutil.which("vncdo") and shutil.which("socat")):
        return False
    bridge = subprocess.Popen(
        ["socat", f"TCP-LISTEN:{vnc_port},reuseaddr,fork",
         f"UNIX-CONNECT:{vnc_sock}"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        settle(1)
        subprocess.run(["vncdo", "-s", f"127.0.0.1::{vnc_port}", "capture", png],
                       check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    finally:
        bridge.terminate()
        try:
            bridge.wait(timeout=5)
        except Exception:
            bridge.kill()
    return os.path.exists(png) and os.path.getsize(png) > 0


# ImageMagick command resolution, done once at import time.
#
# The screendump path, stddev() and changed_pixels() all used to hardcode
# `convert` / `compare` directly. On ImageMagick 7 those are subcommands of
# `magick`, not standalone binaries, so a bare `convert` raises
# FileNotFoundError out of subprocess.run and crashes the harness — exactly
# what happened in run 31168173594 for the PPM converter.  The same defect
# is still present in stddev() and changed_pixels(), which were never given
# the same resolution logic.
#
# Resolve once at module scope so every call site uses the same version.
def _resolve_im_convert():
    """Return the ImageMagick command prefix for convert-style operations.

    IM7: ["magick"]   — `magick input.png ...`
    IM6: ["convert"]  — `convert input.png ...`
    Returns None if neither is available."""
    if shutil.which("magick"):
        return ["magick"]
    if shutil.which("convert"):
        return ["convert"]
    return None


def _resolve_im_compare():
    """Return the ImageMagick command prefix for compare-style operations.

    IM7: ["magick", "compare"]  — `magick compare -metric AE ...`
    IM6: ["compare"]            — `compare -metric AE ...`
    Returns None if neither is available."""
    if shutil.which("magick"):
        return ["magick", "compare"]
    if shutil.which("compare"):
        return ["compare"]
    return None


def _resolve_ppm_converter():
    """Return a callable(ppm, png) that converts a PPM to PNG."""
    if _im_convert is not None:
        return lambda ppm, png, im=_im_convert: subprocess.run(
            im + [ppm, png], check=False)
    if shutil.which("pnmtopng"):
        def _pnmtopng(ppm, png):
            with open(png, "wb") as out:
                subprocess.run(["pnmtopng", ppm], stdout=out, check=False)
        return _pnmtopng
    return None


_im_convert = _resolve_im_convert()
_im_compare = _resolve_im_compare()
_ppm_to_png = _resolve_ppm_converter()
if _im_convert is None:
    note("no ImageMagick found (magick / convert) — screendump frames cannot "
         "be saved; install imagemagick")
elif _ppm_to_png is None:
    note("no PPM converter found (magick / convert / pnmtopng) — screendump "
         "frames cannot be saved; install imagemagick or netpbm")


def shot(idx, label, subdir=""):
    png = os.path.abspath(os.path.join(
        outdir, subdir, f"walkthrough-{flavor}-{idx:02d}.png"))
    os.makedirs(os.path.dirname(png), exist_ok=True)

    # VNC first: on the virgl path it is the only thing that works, and on the
    # non-GL path there is no vnc.sock so this costs one os.path.exists().
    if vnc_capture(png):
        print(f"captured step {idx}: {label} -> {png} (vnc)", flush=True)
        return png

    ppm = png[:-4] + ".ppm"
    hmp(f"screendump {ppm}")
    settle(1.5)
    if os.path.exists(ppm):
        if _ppm_to_png is not None:
            _ppm_to_png(ppm, png)
        os.remove(ppm)
        print(f"captured step {idx}: {label} -> {png} (screendump)", flush=True)
        return png

    # Say which path failed and why. A silently missing frame here used to be
    # indistinguishable from a blank one, and blank-vs-absent is the difference
    # between "the compositor did not start" and "we cannot photograph it".
    print(f"!!! no capture at step {idx} ({label}): screendump found no surface "
          f"and no usable VNC at {vnc_sock}. On the virgl path start QEMU with "
          f"-vnc unix:<sock> and install vncdotool.", flush=True)
    return None


def send_keys(*keys):
    for k in keys:
        hmp(f"sendkey {k}")
        settle(0.4)


def stddev(png):
    """Grayscale standard deviation — 0 means a flat (blank) image."""
    if _im_convert is None:
        return 0.0
    r = subprocess.run(
        _im_convert + [png, "-colorspace", "Gray", "-format",
                       "%[fx:standard_deviation]", "info:"],
        capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except (ValueError, FileNotFoundError):
        return 0.0


def changed_pixels(a, b):
    """Pixels differing between two frames (ImageMagick absolute-error metric)."""
    if _im_compare is None:
        return 0
    r = subprocess.run(_im_compare + ["-metric", "AE", "-fuzz", "5%", a, b, "null:"],
                       capture_output=True, text=True)
    m = re.search(r"(\d+)", (r.stderr or "").strip())
    return int(m.group(1)) if m else 0


# How the OCR pass is chosen, and why there is more than one.
#
# kde run 32735883406 read this off four distinct visual states:
#
#     state 0: 1 ft
#     state 1: hm
#     state 2: i]
#     state 3: lm
#
# Nine frames above the blank threshold, four distinct states, and a readiness
# stamp from the same guest saying `signal=frame-swapped page=welcome` -- the
# wizard was on screen and tesseract got two characters of noise off it. The
# spec keywords were never the problem; the pixels never became words.
#
# `--psm 6` is "assume a single uniform block of text". A desktop screenshot is
# not that: it is a window of sparse headings and buttons on a background, and
# psm 6 will happily return line noise rather than fail. Nothing downstream can
# tell that apart from a screen with no text on it, which is how "no installer
# screen was ever detected" survived as a diagnosis.
#
# So: score the result, and if it is not words, try the other readings before
# giving up --
#   * --psm 11 (sparse text), the segmentation a desktop actually needs;
#   * the same two against a negated copy, because tesseract wants dark ink on
#     light paper and a dark-themed frontend is the exact inverse. gnome's
#     Adwaita default is light and gnome is the flavor that has always scored;
#     that asymmetry is worth ruling in or out rather than assuming.
#
# The winning variant is recorded and reported. If plain psm 6 keeps winning,
# this costs one extra process on frames that were unreadable anyway; if a
# negated pass starts winning, that IS the finding.
MIN_WORD_CHARS = 8

def _text_score(text):
    """Alphabetic characters in words of 3+ letters.

    Deliberately not len(text): "1 ft\nhm\ni]" is 9 characters and zero
    words, and treating it as content is what made an unreadable screen look
    like a vocabulary mismatch."""
    return sum(len(w) for w in re.findall(r"[a-z]{3,}", text.lower()))


def readable(text):
    """Whether OCR output is words rather than noise."""
    return _text_score(text or "") >= MIN_WORD_CHARS


_ocr_variant = {}
# {frame: {pass_name: score}} -- every reading, not only the winner. The first
# version recorded the winner alone, and reported "best pass per frame: psm6"
# on kde run 32747410944 where in fact ALL FOUR passes scored zero. `>` is
# strictly greater, so a four-way tie leaves psm6 holding the title it started
# with, and the printed hint then read that as evidence FOR psm6 -- an
# argument from a tie. The scores say what the winner cannot.
_ocr_scores = {}


def _tesseract(png, psm):
    r = subprocess.run(["tesseract", png, "stdout", "--psm", psm],
                       capture_output=True, text=True)
    return (r.stdout or "").lower()


def ocr(png):
    if not shutil.which("tesseract"):
        return None

    best, best_name = _tesseract(png, "6"), "psm6"
    _ocr_scores[png] = {"psm6": _text_score(best)}
    if readable(best):
        _ocr_variant[png] = best_name
        return best

    candidates = [(_tesseract(png, "11"), "psm11")]

    # A negated copy, for a light-on-dark frontend. Skipped rather than
    # failed if ImageMagick is missing -- this is a fallback, not a
    # dependency.
    if _im_convert is not None:
        neg = png + ".neg.png"
        try:
            subprocess.run(_im_convert + [png, "-negate", neg],
                           check=False, capture_output=True)
            if os.path.exists(neg):
                candidates.append((_tesseract(neg, "6"), "psm6-negated"))
                candidates.append((_tesseract(neg, "11"), "psm11-negated"))
        finally:
            if os.path.exists(neg):
                os.unlink(neg)

    for text, name in candidates:
        _ocr_scores[png][name] = _text_score(text)
        if _text_score(text) > _text_score(best):
            best, best_name = text, name

    _ocr_variant[png] = best_name
    return best


def png_geometry(path):
    """(width, height) from the PNG IHDR, or None.

    Read here rather than shelled out to `identify`: a frame too small for its
    glyphs to survive is one of the readings of an unreadable screen, and it
    would be absurd to spawn a process to learn it."""
    try:
        with open(path, "rb") as f:
            head = f.read(24)
        if head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
            return None
        return (int.from_bytes(head[16:20], "big"),
                int.from_bytes(head[20:24], "big"))
    except OSError:
        return None


def load_spec(path):
    """Minimal parser for the screens spec (avoids a hard PyYAML dependency)."""
    try:
        import yaml  # noqa
        with open(path) as f:
            return yaml.safe_load(f).get("screens", [])
    except Exception:
        pass
    screens, cur = [], None
    try:
        with open(path) as f:
            for line in f:
                s = line.strip()
                if s.startswith("- id:"):
                    cur = {"id": s.split(":", 1)[1].strip(), "required": False,
                           "keywords": [], "title": ""}
                    screens.append(cur)
                elif cur and s.startswith("title:"):
                    cur["title"] = s.split(":", 1)[1].strip()
                elif cur and s.startswith("required:"):
                    cur["required"] = s.split(":", 1)[1].strip() == "true"
                elif cur and s.startswith("keywords:"):
                    cur["keywords"] = re.findall(r'"([^"]+)"', s)
    except FileNotFoundError:
        pass
    return screens


# ── Page detection ───────────────────────────────────────────────────────
# The walk reads each frame before it chooses the next keys (#5533). Without
# tesseract, or on a page that nothing here matches, `page` is None and the
# walk uses the blind escalation in the capture section.
spec = load_spec(spec_path)
have_ocr = shutil.which("tesseract") is not None
PAGE_RANK = {sc["id"]: i for i, sc in enumerate(spec)}
PAGE_KEYWORDS = {sc["id"]: [k.lower() for k in sc.get("keywords", [])]
                 for sc in spec}
PASSPHRASE_WORDS = ("passphrase", "password")
# Typing on a page with one of these would replace the value to measure.
HOSTNAME_WORDS = ("hostname", "computer name", "device name")

_frame_text = {}


def read_frame(png):
    """The OCR text of a frame, read once. "" without tesseract."""
    if png not in _frame_text:
        _frame_text[png] = (ocr(png) or "") if have_ocr else ""
    return _frame_text[png]


def matches(page_id, text):
    return sum(k in text for k in PAGE_KEYWORDS.get(page_id, []))


def may_type(text):
    """Whether this is a passphrase page that shows no hostname."""
    return ((matches("encryption", text) or
             any(w in text for w in PASSPHRASE_WORDS))
            and not any(w in text for w in HOSTNAME_WORDS)
            and not matches("summary", text))


def detect_page(text):
    """The spec id of the page that `text` shows, or None.

    Encryption goes first: "begin" and "welcome" also occur in the prose of
    other pages. Then the page with the most keywords wins, and the later page
    wins a tie, because the "Begin Installation" button of a summary matches
    the welcome keyword "begin"."""
    if matches("encryption", text) and may_type(text):
        return "encryption"
    hits = [(matches(pid, text), i, pid) for pid, i in PAGE_RANK.items()
            if pid != "encryption" and matches(pid, text)]
    if hits:
        return max(hits)[2]
    return "encryption" if may_type(text) else None


def is_earlier(page_id, other):
    """Whether page_id comes before other. False if the spec lacks one."""
    return (page_id in PAGE_RANK and other in PAGE_RANK
            and PAGE_RANK[page_id] < PAGE_RANK[other])


def shows_hostname(text):
    return (matches("summary", text) > 0
            and proposed_hostname.proposed_hostname(text) is not None)


# ── Passphrase entry ─────────────────────────────────────────────────────
# The passphrase and its confirmation must be equal, and the tab order is not
# known, so every focus position gets the same value. Letters and digits do
# not activate a button or a switch; Space and Return do.
SWEEP_POSITIONS = 8
SWEEP_TEXT = "tuna2026"


def fill_passphrase(idx):
    """Type the throwaway value at each focus position. Returns the new frame."""
    print(f"  # passphrase page — typing a test value at {SWEEP_POSITIONS} "
          f"focus positions", flush=True)
    hmp_batch([f"sendkey {k}" for _ in range(SWEEP_POSITIONS)
               for k in ("tab", *SWEEP_TEXT)])
    settle(1)
    if vm_gone:
        return None
    # A subdirectory: the gallery jobs publish every PNG beside the numbered
    # frames.
    return shot(idx, "passphrase entries filled", subdir="filled")


# ── Capture ──────────────────────────────────────────────────────────────
settle(5)  # let the installer settle on its first screen
frames = []

# Leave the shell overview before driving a single key.
#
# Run 32450214451's gnome leg reached this point with a mapped, correctly
# stamped installer window and still produced 9 frames, 2 visual states and
# zero page advances. The frames say why: the session was sitting in GNOME's
# ACTIVITIES OVERVIEW, with the installer rendered as a window thumbnail
# behind the "Type to search" entry. Every key went to the shell, not the
# app — the widen-the-focus-sweep loop then walked focus onto the
# thumbnail's CLOSE button and the dash icon, which is worse than useless:
# one more Return would have closed the installer.
#
# Escape is the right key and the only safe one here. In GNOME it closes the
# overview and does nothing when the overview is already down, so it costs a
# single keystroke on the four flavors that never had this problem. Super
# would TOGGLE — opening the overview on any session that was fine.
#
# Whether it was needed is itself a finding, so it is measured rather than
# assumed: capture before, press, capture after, and compare. A frontend
# that boots behind its own compositor's shell is a real defect in the live
# session, and quietly dismissing it would hide exactly the inconsistency
# this workflow exists to catch.
overlay_dismissed = False
_pre = shot(0, "initial screen")
if _pre:
    _probe = _pre[:-4] + "-preesc.png"
    shutil.copyfile(_pre, _probe)
    send_keys("esc")
    settle(2)
    _post = shot(0, "initial screen (after leaving any shell overview)")
    if _post and changed_pixels(_probe, _post) > DIFF_PIXELS:
        overlay_dismissed = True
        note("a shell overlay was covering the installer at session start; "
             "'esc' dismissed it")
    try:
        os.remove(_probe)
    except OSError:
        pass
    p = _post or _pre
else:
    p = _pre
if p:
    frames.append(p)

# Walk forward: nudge focus to the primary action and advance, capturing the
# resulting screen. Tab reaches Next/Continue in GTK/Qt layouts.
#
# Activation is escalated rather than assumed. Run 29675493401 sent
# "tab tab ret" eight times against the KDE frontend and never left the
# welcome screen: the captured frames show a focus ring appearing on "Get
# Started", so Tab was landing but Return was not firing the button. Space
# activates a focused button in both GTK and Qt, so fall back to it when a
# step produces no visual change — and report which key worked, because
# "Return does not activate the primary action" is itself a UX finding worth
# seeing rather than silently working around.
# The tab count is escalated too. A fixed two tabs cannot work across pages
# with different widget counts: run 29681255102 advanced welcome -> disk with
# 'spc', then stalled for seven steps on Select Target Disk, where focus starts
# in the disk list and Continue is several widgets away — space just re-toggled
# the list selection. Each step with no visual change adds a tab, so focus
# sweeps outward until it lands on the primary action, and resets once a page
# advances.
activation = "ret"
switched = False
# Start at 0: try the DEFAULT ACTION before tabbing anywhere.
#
# This used to start at 2, so the harness never once pressed Enter on the
# focused widget — it always tabbed twice first. On a wizard whose primary
# action has focus that skips straight past it, and on GNOME's welcome screen
# tab order is install -> bluetooth -> recovery -> poweroff -> credits, so
# sweeping outward walks toward Credits and away from Install. Run
# 31183217981 opened the Credits modal and never left the welcome screen.
#
# Costs one step when the app sets no default focus — the existing widen loop
# picks up from 1 exactly as before — and saves the run when it does.
tabs = 0
MAX_TABS = 8
# Set once the escape hatch below has been spent; cleared by any real
# advance so a long run can escape more than one modal.
escaped = False
# Step at which the monitor vanished (0 = before the walk started).
vm_gone_step = 0


def escape_modal():
    """Close whatever is on top of the wizard."""
    send_keys("esc")
    settle(2)


def click_primary_action():
    """Click the primary button over VNC, if VNC is available."""
    if not (os.path.exists(vnc_sock) and shutil.which("vncdo")
            and shutil.which("socat")):
        return
    # Primary action buttons ("Get Started", "Next", "Continue") sit near bottom right / center bottom
    print("  # keyboard navigation exhausted — attempting VNC mouse click on primary action button", flush=True)
    bridge = subprocess.Popen(
        ["socat", f"TCP-LISTEN:{vnc_port},reuseaddr,fork", f"UNIX-CONNECT:{vnc_sock}"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        settle(1)
        # Click center-right / bottom-right region (x=700, y=550 for 1024x768 framebuffer)
        subprocess.run(["vncdo", "-s", f"127.0.0.1::{vnc_port}", "move", "700", "550", "click", "1"],
                       check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    finally:
        bridge.terminate()
        try:
            bridge.wait(timeout=5)
        except Exception:
            bridge.kill()


# Memory for a detected page (#5533). Run 51070237717 left the encryption page
# through Back, opened Credits from Welcome, and would have done so again.
#
# A choice is (tabs from the first focus, activation key). `tried` holds the
# choices that did not lead to a later page; `went_back` is the part of them
# that left the page in the wrong direction, which no new sweep repeats.
# Focus stays where it is while the page stays, so a step sends only the tabs
# that are missing.
tried, went_back = {}, {}
focus = 0


def next_choice(page_id, typed):
    """The first choice for this page that is not used up, or None."""
    sweep = range(MAX_TABS + 1)
    order = [(0, "ret")] + [(t, "spc") for t in sweep]
    if typed:
        # Space in an entry changes the passphrase, so Return goes first.
        order = [(t, "ret") for t in sweep] + [(t, "spc") for t in sweep]
    return next((c for c in order if c not in tried.get(page_id, ())), None)


# The page that the next keys act on: its frame, its text and its spec id.
before = frames[-1] if frames else None
text = read_frame(before) if before else ""
page = detect_page(text)
filled = False       # the passphrase sweep ran since this page came up
credits_open = page is None and "credits" in text
activation_used = activation
for i in range(1, steps + 1):
    if stop_at_hostname and shows_hostname(text):
        note("the summary shows a hostname — stopping before the install")
        break
    if credits_open:
        print("  # Credits is on top — sending 'esc'", flush=True)
        escape_modal()
        credits_open = False
    if not filled and may_type(text):
        before = fill_passphrase(i) or before
        filled = True
        focus = 0
    choice = None
    if page is None:
        keys = ["tab"] * tabs + [activation]
    else:
        choice = next_choice(page, filled)
        if choice is None:
            # Every choice is used up: the same two hatches as below, then a
            # new sweep without the choices that went back.
            if not escaped:
                escaped = True
                escape_modal()
            else:
                click_primary_action()
            tried[page] = set(went_back.get(page, ()))
            choice = next_choice(page, filled)
            if choice is None:
                tried[page], went_back[page] = set(), set()
                choice = next_choice(page, filled)
            focus = 0
        target, key = choice
        # A target behind the focus starts a new sweep from where focus is.
        keys = ["tab"] * (target - focus if target >= focus else target) + [key]
        focus = target
    send_keys(*keys)
    settle(3)
    p = shot(i, f"after advance {i}")
    if vm_gone:
        vm_gone_step = i
        break
    if p:
        prev = before
        frames.append(p)
        moved = bool(prev) and changed_pixels(prev, p) > DIFF_PIXELS
        if choice and not moved:
            tried.setdefault(page, set()).add(choice)
            print(f"  # no change on '{page}' from {choice[0]} tab(s) + "
                  f"'{choice[1]}'", flush=True)
        if moved or not prev:
            new_text = read_frame(p)
            new_page = detect_page(new_text)
            # A dialog has no page of its own, or shows the page behind it.
            # A different page that has a Credits button is not the dialog.
            credits_open = "credits" in new_text and new_page in (None, page)
            back = credits_open or is_earlier(new_page, page)
            if choice and (back or new_page == page):
                tried.setdefault(page, set()).add(choice)
            if choice and back:
                went_back.setdefault(page, set()).add(choice)
                print(f"  # {choice[0]} tab(s) + '{choice[1]}' left '{page}' "
                      f"in the wrong direction — not using it again", flush=True)
            if not (credits_open and prev):
                # 'esc' returns from Credits to the page that opened it, so
                # that page stays the current one in the other case.
                before, text = p, new_text
                if new_page != page or page is None:
                    filled = False
                    focus = 0
                page = new_page
        else:
            before = p
        if moved:
            tabs = 0          # new page: try its default action first, again
            escaped = False   # re-arm the modal escape for the next stall
        elif choice:
            pass              # a detected page has its own escalation above
        elif prev:
            if not switched and activation == "ret":
                activation = "spc"
                switched = True
                print("  # 'ret' did not advance the installer — "
                      "escalating to 'spc' (space) for the remaining steps",
                      flush=True)
            elif tabs < MAX_TABS:
                tabs += 1
                print(f"  # no change — widening focus search to {tabs} tabs",
                      flush=True)
            elif not escaped:
                # A modal swallows the whole sweep. Starting the tab count at
                # 0 (above) stops the harness WALKING into GNOME's Credits
                # dialog, but nothing stops a dialog that opens for any other
                # reason — and once inside, every escalation is spent on the
                # modal's own widgets while the wizard behind it never moves.
                #
                # Run 31216208138's gnome leg is the shape: frame 02 is the
                # Credits modal, frame 03 is byte-identical to it, and the
                # remaining five steps produced no new screen. The harness
                # reported "6/8 transitions changed >500px" — opening and
                # scrolling a dialog counts as movement — so the stall was
                # invisible in every metric except the pictures.
                #
                # Escape is the one key that means "close this" in both GTK
                # and Qt, and it does nothing to a wizard page that has no
                # dialog open, so it is safe to spend a step on. Once only
                # per stall: re-armed by the next real advance, so a run
                # cannot sit in an Escape loop.
                escaped = True
                tabs = 0
                print("  # focus sweep exhausted — sending 'esc' in case a "
                      "modal (Credits, About, a file chooser) is on top",
                      flush=True)
                escape_modal()
            else:
                # Fallback to mouse click on primary button location via VNC if keyboard navigation stalls
                click_primary_action()

    activation_used = choice[1] if choice else activation

print(f"\n# walkthrough verification ({flavor}) — {len(frames)} frames, "
      f"strict={strict}\n", flush=True)

# Enforced: a VM that powers off or dies mid-walk is never a passing run, and
# every check below only sees the frames captured before it went.
tap(vm_gone is None, f"{flavor}: VM stayed up for the whole walkthrough",
    f"monitor gone at step {vm_gone_step} ({vm_gone}); the last keys sent "
    f"most likely activated a power-off/restart control or the guest crashed "
    f"-- check the serial log and the final frames")

# Reported, not enforced -- for now. The wizard behind it has never been
# exercised on gnome, so failing here would replace one unknown with
# another. It is a genuine live-session defect and belongs in the record
# while that sequencing plays out; see tuna-os/tunaOS#1941.
tap(not overlay_dismissed,
    f"{flavor}: installer is frontmost at session start",
    "a shell overlay (GNOME Activities overview or equivalent) was covering "
    "the installer and had to be dismissed with 'esc' before the walkthrough "
    "could drive it -- a user booting this ISO sees the same thing",
    enforced=False)

tap(len(frames) >= 2, f"{flavor}: captured at least 2 frames",
    f"got {len(frames)}")

# ── 1. RENDERS ───────────────────────────────────────────────────────────
# Non-strict for Smithay-on-GPU-less: blank there is expected, not a defect.
rendered = 0
for f in frames:
    sd = stddev(f)
    if sd > BLANK_STDDEV:
        rendered += 1
# NOT "the installer renders": this measures the whole framebuffer, so a
# booted desktop with no installer window at all passes it. cosmic did exactly
# that (run 29684495194) — 9/9 frames "rendered" while every frame was the bare
# COSMIC desktop, clock ticking, no window. Named for what it actually checks.
tap(rendered > 0, f"{flavor}: screen is not blank",
    f"{rendered}/{len(frames)} frames above stddev {BLANK_STDDEV} "
    f"(blank everywhere: check the serial log for an OOM kill FIRST — "
    f"a compositor the kernel keeps killing looks exactly like a GL failure)",
    enforced=strict)
note(f"{rendered}/{len(frames)} frames above stddev {BLANK_STDDEV} "
     f"(whole screen, not the installer window)")

# ── 2. ADVANCES ──────────────────────────────────────────────────────────
advanced = sum(1 for a, b in zip(frames, frames[1:])
               if changed_pixels(a, b) > DIFF_PIXELS)
# NOT "the installer advances": like the render check above, this measures the
# whole framebuffer, so anything that animates satisfies it. kde did exactly
# that (run 29914643652) — 8/8 transitions and 9 "distinct visual states" while
# every frame was the SDDM greeter's password prompt and the only thing moving
# was its clock. Named for what it actually checks; the screens section below
# is what decides whether the installer was ever on screen.
tap(advanced > 0, f"{flavor}: screen changes between steps",
    f"{advanced}/{max(len(frames) - 1, 0)} transitions changed >{DIFF_PIXELS}px "
    f"(0 means nothing on screen responded at all — stuck, modal, or crashed; "
    f">0 is not by itself evidence the installer moved — a clock will do it)",
    enforced=strict)
note(f"{advanced}/{max(len(frames) - 1, 0)} transitions changed >{DIFF_PIXELS}px"
     + (f"; primary action activated with '{activation_used}'" if advanced else ""))

# ── 3. SCREENS (feature parity) ──────────────────────────────────────────
# OCR is matched PER FRAME, and a frame only counts for a screen if the
# installer actually moved there.
#
# The previous version concatenated every frame's text and asked whether a
# keyword appeared anywhere. That reports screens the installer never showed:
# TunaOS's welcome page reads "You'll select a target disk, configure
# filesystem and encryption options, and the installer will do the rest",
# which alone matched the 'disk', 'encryption' AND 'install' keyword lists. Run
# 29675493401 duly recorded three screens as reached while every frame was the
# welcome screen — a parity matrix full of screens nobody has seen.
#
# Prose describing a screen is indistinguishable from that screen's heading in
# raw OCR, so the fix is positional rather than lexical: group the frames into
# distinct visual states, and refuse to credit any screen beyond the first to
# state 0. If the installer never advanced there is exactly one state, and the
# only screen that can honestly be claimed is the one it opened on.

# Group frames into distinct visual states (consecutive near-identical frames
# are the same screen). state_of[i] is the state index of frame i.
state_of, state = [], 0
for i, f in enumerate(frames):
    if i > 0 and changed_pixels(frames[i - 1], f) > DIFF_PIXELS:
        state += 1
    state_of.append(state)
n_states = (state_of[-1] + 1) if state_of else 0

frame_text = []
if have_ocr:
    frame_text = [read_frame(f) for f in frames]
else:
    note("tesseract not installed — screen detection skipped")

hostname_report = None
if have_ocr:
    summary_screen = next((sc for sc in spec if sc["id"] == "summary"), {})
    summary_keywords = [kw.lower() for kw in summary_screen.get("keywords", [])]
    for text in frame_text:
        if not any(keyword in text for keyword in summary_keywords):
            continue
        hostname = proposed_hostname.proposed_hostname(text)
        variant = proposed_hostname.variant_from_summary(
            text, os.environ.get("VARIANT"))
        if hostname is None or not variant:
            continue
        hostname_report = {
            "value": hostname,
            "classification": proposed_hostname.classify(hostname, variant),
            "variant": variant,
        }
        line = proposed_hostname.report_line(text, variant)
        print(line, flush=True)
        summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary_path:
            try:
                with open(summary_path, "a") as summary_file:
                    summary_file.write(line + "\n")
            except OSError as exc:
                note(f"could not append hostname report to job summary: {exc}")
        break

# The text behind each verdict, so a reader of the JSON can tell a page that was
# never reached from a page that OCR misread (#5533). A frame that shows a
# hostname wins inside its state; otherwise the most readable one does.
ocr_states = []
for s in range(n_states if have_ocr else 0):
    best = max((i for i, st in enumerate(state_of) if st == s),
               key=lambda i: ("hostname" in frame_text[i], _text_score(frame_text[i])))
    ocr_states.append({
        "state": s,
        "frame": os.path.basename(frames[best]),
        "text": proposed_hostname.clip(frame_text[best], 600),
    })

note(f"{n_states} distinct visual state(s) across {len(frames)} frames")
if n_states <= 1 and have_ocr:
    note("installer never advanced, so only its opening screen can be "
         "credited — later screens are reported unverified, not absent")

reached = {}
for idx, sc in enumerate(spec):
    if not have_ocr:
        reached[sc["id"]] = None
        continue
    kws = [k.lower() for k in sc.get("keywords", [])]
    hit_states = {state_of[i] for i, t in enumerate(frame_text)
                  if any(k in t for k in kws)}
    # Screens after the first must be seen on a state the installer actually
    # advanced to; a match confined to state 0 is prose on the opening screen.
    if idx > 0:
        hit_states.discard(0)
    hit = bool(hit_states)
    reached[sc["id"]] = hit
    where = (f"seen on visual state(s) {sorted(hit_states)}" if hit
             else "not found on any state the installer advanced to")
    tap(hit,
        f"{flavor}: reached '{sc['id']}' screen ({sc.get('title', '')})",
        where,
        enforced=strict and sc.get("required", False))
    if hit:
        note(where)

# ── No-window diagnosis ──────────────────────────────────────────────────
# If the screen is not blank yet no screen ever matched, the installer was
# never photographed, whatever the pixels did. Say so, rather than leaving six
# identical "screen not reached" lines for someone to interpret.
#
# This used to also require n_states <= 1, which silently disabled it in the
# case that needed it most: kde's greeter clock produced 9 states, so the
# diagnosis never printed and the run read as "advanced 8 times, found
# nothing". Movement is not evidence of an installer, so it is not a reason to
# withhold the diagnosis.
if have_ocr and not any(reached.values()) and rendered > 0:
    _moved = "nothing responded to input" if n_states <= 1 else (
        f"the screen changed {n_states - 1}x, but no change was an installer "
        f"screen (a greeter clock or desktop animation looks identical here)")
    # Deliberately lists the causes instead of naming a favourite.
    #
    # It used to end "most likely a login greeter or the bare desktop, with no
    # installer window mapped". On run 31171184497 that was wrong on every
    # count: the session was a fully drawn GNOME desktop, and the reason no
    # installer screen appeared is that the gnome live adapter never launched
    # one — it had no autostart entry at all, while kde, cosmic and xfce did.
    # A confident wrong guess is worse than no guess: it sent the investigation
    # looking for a greeter, then for a GTK renderer bug, before anyone read
    # the five desktop adapters and saw the asymmetry.
    #
    # "process is running" is also weaker evidence than it sounds. That gate
    # lives in installer-smoke.yml and does not run here, so on this harness it
    # is an assumption, not a check.
    print(f"  # DIAGNOSIS: {flavor} — no installer screen was ever detected "
          f"and {_moved}. Causes, in the order they are worth checking:\n"
          f"  #   1. the installer was never LAUNCHED — check that "
          f"live-iso/common/src/desktop-{flavor}.sh arranges an autostart "
          f"entry, a systemd user unit or a spawn-at-startup line\n"
          f"  #   2. it launched and exited — check the user journal\n"
          f"  #   3. the COMPOSITOR is being OOM-killed — grep the serial log "
          f"for 'Out of memory: Killed process'. This is what a 4G guest does "
          f"to cosmic-comp, and every frame is black, which reads as a GL "
          f"failure and is not one\n"
          f"  #   4. its window is mapped but not drawing (no GL path)\n"
          f"  #   5. the frames are a greeter, so the session never started\n"
          f"  # These look identical in the numbers and completely different in "
          f"the PNGs. Look at the captured frames first — an empty desktop with "
          f"the app merely pinned to a dock or launcher is case 1, not a UI bug.",
          flush=True)

# ── What the OCR actually read ───────────────────────────────────────────
# The five causes above share an assumption that is false often enough to cost
# whole rounds: that a screen which matched nothing was not the installer.
# There is a sixth cause, and on kde it is the true one --
#
#     the installer WAS on screen, and no keyword in the spec describes what
#     it says.
#
# kde run 32718219267 reported "no installer screen was ever detected" while
# the readiness stamp written by that same process, in that same guest, read
#
#     window=ApplicationWindow signal=frame-swapped page=welcome
#
# A frame had been swapped and the app was on its welcome page. Six red lines
# and a diagnosis pointing at autostart, OOM-kills and missing GL paths, for a
# frontend that was working.
#
# I then "corrected" that to say the wizard draws the step name "Welcome"
# above the page (Wizard.qml:46,185) and so the word WAS on screen. The
# published capture shows it is not: the welcome step reads "Install
# Yellowfin", then the wizard prose, then "Next". Reading the QML told me what
# should render; the picture told me what did.
#
# Which is the argument for this block. Two rounds went into explaining a
# screen nobody had looked at, and both explanations came from source code.
# Printing what the OCR read is cheaper than either.
#
# Printing the text settles it without downloading an artifact: text present
# and unmatched is a spec gap, text absent everywhere is a rendering or OCR
# failure, and those want opposite fixes.
#
# Gated on a MISSING REQUIRED SCREEN rather than on "nothing matched at all",
# because the partial case is the one this run will produce next: with the
# welcome keyword fixed, kde is expected to credit welcome and still miss the
# later screens, and that is exactly when someone needs to see the words on
# the page. Silent on a fully green leg; printed on every leg that fails.
_missing_required = [sc["id"] for sc in spec
                     if sc.get("required", False) and not reached.get(sc["id"])]
if have_ocr and _missing_required:
    _seen = {}
    for _i, _t in enumerate(frame_text):
        _seen.setdefault(state_of[_i], "")
        if not _seen[state_of[_i]]:
            _seen[state_of[_i]] = " ".join(_t.split())
    print("  # what the OCR actually read, per visual state "
          f"(missing required: {', '.join(_missing_required)}):", flush=True)
    for _s in sorted(_seen):
        print(f"  #   state {_s}: {_seen[_s] or '(no text)'}"[:220], flush=True)

    # The first version of this block asked `if any(_seen.values())` and, on
    # kde run 32735883406, printed "1 ft / hm / i] / lm" under a heading
    # inviting the reader to fix the keyword list. Nine non-blank frames of
    # line noise are not a vocabulary problem, and a truthiness test cannot
    # say so. Score it instead.
    if any(readable(t) for t in _seen.values()):
        print("  # Those are words, so this is cause 6: the spec's keywords do "
              "not describe this frontend's screens. Fix "
              "tests/installer-screens.yaml against the frontend's source "
              "strings -- not the frontend against the spec.", flush=True)
    else:
        _geo = png_geometry(frames[0]) if frames else None
        _w, _h = _geo or ("?", "?")
        # Best score each pass reached on ANY frame. Reporting the winner
        # alone cannot distinguish "psm6 read the most" from "nothing read
        # anything and psm6 kept the tie", and those are different findings.
        _totals = {}
        for _scores in _ocr_scores.values():
            for _name, _score in _scores.items():
                _totals[_name] = max(_totals.get(_name, 0), _score)
        _table = ", ".join(f"{_n}={_v}" for _n, _v in sorted(_totals.items()))
        print("  # Those are NOT words. Every OCR reading came back as noise, "
              "so this is not a keyword gap -- the pixels never became text.\n"
              f"  # Frame geometry {_w}x{_h}. Best word-score any frame reached, "
              f"per pass: {_table or 'none'} (readable needs "
              f"{MIN_WORD_CHARS}).\n"
              "  # A *-negated pass scoring HIGHER means the frontend draws "
              "light text on a dark ground and tesseract wants the inverse. "
              "All passes at or near zero means no segmentation helped, and "
              "the next question is the frame itself, not the spec -- pull the "
              "published capture and look at it before changing anything.",
              flush=True)

# ── Result for the parity matrix ─────────────────────────────────────────
summary = {
    "flavor": flavor,
    "frames": len(frames),
    # Null when the VM survived; else the step the monitor vanished at.
    "vm_gone_step": vm_gone_step if vm_gone else None,
    "rendered_frames": rendered,
    "advanced_transitions": advanced,
    # How many genuinely different screens were seen. 1 means the installer
    # never advanced, which caps how much the "screens" map below can claim.
    "visual_states": n_states,
    "activation_key": activation_used,
    "ocr": have_ocr,
    "screens": reached,
    "proposed_hostname": hostname_report,
    "ocr_states": ocr_states,
    "strict": strict,
    "failures": _fails,
    # The assertions themselves, not just how many failed. A bare count says
    # "5 failed" and leaves every consumer -- the scoreboard, a reviewer, a
    # test -- to re-parse stdout to learn WHICH, and whether each was
    # enforced or advisory.
    "tap": _tap,
}
with open(os.path.join(outdir, f"walkthrough-{flavor}.json"), "w") as f:
    json.dump(summary, f, indent=2)

print(f"\n# Results: {sum(1 for t in _tap if t['ok'])} passed, "
      f"{sum(1 for t in _tap if not t['ok'])} failed, {len(_tap)} total", flush=True)
print(f"# screens reached: "
      f"{', '.join(k for k, v in reached.items() if v) or '(none detected)'}", flush=True)
sys.exit(1 if _fails else 0)
