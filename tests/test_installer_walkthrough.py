#!/usr/bin/env python3
"""
Unit/integration tests for scripts/installer-walkthrough.py

The walkthrough harness drives the five installer frontends over the QEMU
monitor and decides, from pixel diffs + OCR, whether the installer rendered,
advanced, and reached each expected screen. Its decision logic (activation
escalation ret→spc, tab-widening, modal escape, per-visual-state positional
screen matching) has been tuned against many real failing runs and had 0%
coverage.

These tests run the script as a subprocess against a fake QEMU monitor
(unix socket that answers sendkey/screendump) and stub `magick` / `tesseract`
executables on PATH, so every frame's stddev, pixel-diff and OCR text are
deterministic. No QEMU, no ImageMagick, no real frontends needed.

Run with:

    python3 -m pytest tests/test_installer_walkthrough.py -v
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "installer-walkthrough.py"
PPM = "P3\n1 1\n255\n255 255 255\n"

MAGICK_STUB = r"""#!/bin/bash
# Fake ImageMagick. Serves the three call shapes installer-walkthrough.py uses:
#   magick compare -metric AE -fuzz 5% a b null:   -> MAGICK_AE to stderr
#                                    (MAGICK_AE_NN wins for frame b = NN)
#   magick in.png ... %[fx:standard_deviation] ... -> MAGICK_STDDEV to stdout
#   magick in out                                 -> copy/convert (any bytes ok)
if [ "$1" = "compare" ]; then
  b="${@: -2:1}"
  nn=$(printf '%s' "$b" | sed -n 's/.*-\([0-9][0-9]\)\.png$/\1/p')
  var="MAGICK_AE_${nn:-none}"
  echo "${!var:-${MAGICK_AE:-0}}" >&2
  exit 0
fi
for a in "$@"; do
  if [ "$a" = "%[fx:standard_deviation]" ]; then
    echo "${MAGICK_STDDEV:-0.5}"
    exit 0
  fi
done
# The output is the LAST argument, not $2: installer-walkthrough.py's OCR
# fallback calls `magick in.png -negate out.png`, and treating $2 as the
# destination wrote a file literally named "-negate" into the repo root while
# leaving the negated pass untested. Whatever operators sit in between, the
# stub copies the input to the final path.
out=""
for a in "$@"; do out="$a"; done
if [ -n "$out" ] && [ "$out" != "$1" ]; then
  cp "$1" "$out" 2>/dev/null || printf 'P3\n1 1\n255\n0 0 0\n' > "$out"
fi
exit 0
"""

TESSERACT_STUB = r"""#!/bin/bash
# Fake tesseract. The image filename encodes the frame number
# (walkthrough-<flavor>-NN.png); the OCR text for that frame comes from the
# TESS_NN environment variable.
# A negated copy is <frame>.neg.png. It answers from TESSNEG_NN instead, so
# a test can make the negated pass the only readable one -- which is the
# whole point of that fallback existing.
name=$(basename "$1")
pfx="TESS"
case "$name" in
  *.neg.png) name=${name%.neg.png}; pfx="TESSNEG";;
esac
nn=$(printf '%s' "$name" | sed -n 's/.*-\([0-9][0-9]\)\.png$/\1/p')
var="${pfx}_${nn}"
printf '%s' "${!var}"
"""


class FakeQEMUMonitor:
    """Answers sendkey/screendump over a unix socket like QEMU's HMP."""

    def __init__(self, sock_path, outdir, power_off_after_sendkeys=None):
        # Emulates a guest that powers off once that many sendkey commands
        # have been served: QEMU exits and its monitor socket disappears.
        self.power_off_after_sendkeys = power_off_after_sendkeys
        self.sock_path = sock_path
        self.outdir = outdir
        # Recorded so tests can assert the ORDER keys are sent, not just that
        # the run finished. The overview-dismissal fix is entirely about
        # sending 'esc' BEFORE anything else.
        self.commands = []
        # The same commands, one list per connection.
        self.connections = []
        self._srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._srv.bind(sock_path)
        self._srv.listen(8)
        self.thread = threading.Thread(target=self._serve, daemon=True)

    def start(self):
        self.thread.start()

    def _serve(self):
        while True:
            try:
                conn, _ = self._srv.accept()
            except OSError:
                return
            try:
                conn.settimeout(10)
                conn.sendall(b"(qemu) ")
                served = []
                self.connections.append(served)
                # The client may send more commands until it closes.
                with conn.makefile("rb") as lines:
                    for line in lines:
                        cmd = line.decode("utf-8", "replace").strip()
                        self.commands.append(cmd)
                        served.append(cmd)
                        if cmd.startswith("screendump "):
                            ppm = cmd.split(None, 1)[1]
                            with open(ppm, "w") as f:
                                f.write(PPM)
                        if len(served) == 1:
                            conn.sendall(b"\r\n(qemu) ")
                        if (self.power_off_after_sendkeys is not None and
                                sum(c.startswith("sendkey ") for c in self.commands)
                                >= self.power_off_after_sendkeys):
                            self._srv.close()
                            os.unlink(self.sock_path)
                            return
                        if len(served) == 1:
                            # No more replies, so a client that reads until
                            # EOF does not wait for its timeout.
                            conn.shutdown(socket.SHUT_WR)
            except Exception:
                pass
            finally:
                conn.close()


def run_walkthrough(tess, magick_ae=5000, magick_stddev=0.5, steps="2",
                    flavor="de", strict=False, timeout=120, tess_neg=None,
                    spec=None, power_off_after_sendkeys=None,
                    have_tesseract=True, extra_env=None):
    """Run the script against the fake monitor + stubs.

    *tess* maps frame number (str) -> OCR text. *tess_neg* is the same for the
    negated copy the OCR fallback makes, so a test can give the plain pass
    noise and the negated pass words. Returns (proc, summary_json).
    """
    tmp = Path(tempfile.mkdtemp(prefix="walkthrough-test-"))
    try:
        outdir = tmp / "out"
        outdir.mkdir()
        sock = str(tmp / "monitor.sock")
        fakebin = tmp / "bin"
        fakebin.mkdir()
        (fakebin / "magick").write_text(MAGICK_STUB)
        (fakebin / "magick").chmod(0o755)
        if have_tesseract:
            (fakebin / "tesseract").write_text(TESSERACT_STUB)
            (fakebin / "tesseract").chmod(0o755)
        else:
            # The host can have a real tesseract, so give the script only the
            # tools that the magick stub needs.
            for tool in ("cp", "sed"):
                (fakebin / tool).symlink_to(shutil.which(tool))

        mon = FakeQEMUMonitor(sock, str(outdir), power_off_after_sendkeys)
        mon.start()

        env = dict(os.environ)
        env["PATH"] = str(fakebin) + os.pathsep + env.get("PATH", "")
        if not have_tesseract:
            env["PATH"] = str(fakebin)
        env["MAGICK_AE"] = str(magick_ae)
        env["MAGICK_STDDEV"] = str(magick_stddev)
        job_summary = tmp / "job-summary.md"
        env["GITHUB_STEP_SUMMARY"] = str(job_summary)
        # The settle waits exist for a real guest to redraw; the fake monitor
        # has written the frame before it answers, so they only cost time.
        env["TBOX_WALKTHROUGH_WAIT_SCALE"] = "0"
        for k, v in tess.items():
            env[f"TESS_{k}"] = v
        for k, v in (tess_neg or {}).items():
            env[f"TESSNEG_{k}"] = v

        env.update(extra_env or {})

        cmd = [sys.executable, str(SCRIPT), sock, str(outdir), steps, flavor]
        if strict:
            cmd.append("--strict")
        if spec is not None:
            cmd.append(f"--spec={spec}")
        proc = subprocess.run(cmd, capture_output=True, text=True, env=env,
                              timeout=timeout)

        summary = None
        summary_path = outdir / f"walkthrough-{flavor}.json"
        if summary_path.exists():
            summary = json.loads(summary_path.read_text())
        run_walkthrough.last_commands = list(mon.commands)
        run_walkthrough.last_connections = [list(c) for c in mon.connections]
        run_walkthrough.last_files = sorted(
            str(f.relative_to(outdir)) for f in outdir.rglob("*") if f.is_file())
        run_walkthrough.last_job_summary = (
            job_summary.read_text() if job_summary.exists() else "")
        return proc, summary
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ── Scenarios ────────────────────────────────────────────────────────────────

class TestRendersAdvancesScreens:
    def test_summary_reports_the_proposed_hostname_without_gating(self):
        proc, summary = run_walkthrough(
            {"00": "Welcome to TunaOS installer. Get Started",
             "01": "Choose the disk where the system will be installed.",
             "02": "Confirm installation\n"
                   "Image: ghcr.io/tuna-os/marlin:pantheon\n"
                   "Hostname: marlin-a1b2\n"
                   "Disk: /dev/vda"},
        )

        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert summary["proposed_hostname"] == {
            "value": "marlin-a1b2",
            "classification": "branded",
            "variant": "marlin",
        }
        assert "proposed hostname: marlin-a1b2 (branded" in proc.stdout
        assert "proposed hostname: marlin-a1b2 (branded" in (
            run_walkthrough.last_job_summary)

    def test_ocr_states_carry_the_text_of_each_page(self):
        filler = "some words that fill the page\n" * 40
        proc, summary = run_walkthrough(
            {"00": "Welcome to TunaOS installer. Get Started",
             "01": "Confirm installation\nImage: marlin\nH0stname: marlin",
             "02": f"Confirm installation\n{filler}% Hostname: m@rlin\n{filler}"},
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        states = summary["ocr_states"]
        assert [s["state"] for s in states] == [0, 1, 2]
        assert states[1]["frame"] == "walkthrough-de-01.png"
        assert states[1]["text"] == "confirm installation\nimage: marlin\nh0stname: marlin"
        assert len(states[2]["text"]) <= 600
        assert "hostname: m@rlin" in states[2]["text"]

    def test_ocr_states_use_the_most_readable_frame_of_a_state(self):
        _, summary = run_walkthrough(
            {"00": "hm", "01": "Confirm installation of the system", "02": "i]"},
            magick_ae=0,
        )
        [state] = summary["ocr_states"]
        assert state["frame"] == "walkthrough-de-01.png"

    def test_happy_path_reaches_welcome_and_disk(self):
        proc, summary = run_walkthrough(
            {"00": "Welcome to TunaOS installer. Get Started",
             "01": "Choose the disk where the system will be installed.",
             "02": "Choose the disk where the system will be installed."},
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert summary["frames"] == 3
        assert summary["rendered_frames"] == 3
        assert summary["advanced_transitions"] == 2
        assert summary["visual_states"] == 3
        assert summary["screens"]["welcome"] is True
        assert summary["screens"]["disk"] is True
        assert "ok - de: reached 'welcome' screen" in proc.stdout
        assert "ok - de: reached 'disk' screen" in proc.stdout

    def test_prose_on_welcome_does_not_credit_later_screens(self):
        # The positional fix: welcome prose that mentions disk keywords must
        # NOT credit the disk screen, because the installer never advanced to
        # a state that shows it (frames 1,2 are still the welcome screen).
        proc, summary = run_walkthrough(
            {"00": "Welcome to TunaOS installer. You will choose the disk "
                   "where the system will be installed. Get Started",
             "01": "Welcome to TunaOS installer. Get Started",
             "02": "Welcome to TunaOS installer. Get Started"},
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert summary["screens"]["welcome"] is True
        assert summary["screens"]["disk"] is False
        assert "not ok - de: reached 'disk' screen" in proc.stdout

    def test_no_advance_escalates_activation_and_groups_one_state(self):
        # AE=0: nothing on screen ever changes. The harness must escalate
        # ret -> spc, keep a single visual state, and only credit screens
        # visible on state 0 (welcome).
        proc, summary = run_walkthrough(
            {"00": "Welcome to TunaOS installer. Get Started",
             "01": "Welcome to TunaOS installer. Get Started",
             "02": "Welcome to TunaOS installer. Get Started"},
            magick_ae=0,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert summary["advanced_transitions"] == 0
        assert summary["visual_states"] == 1
        assert summary["activation_key"] == "spc"
        assert summary["screens"]["welcome"] is True
        assert summary["screens"]["disk"] is False

    def test_blank_frames_fail_render_check_in_strict_mode(self):
        proc, summary = run_walkthrough(
            {"00": "", "01": "", "02": ""},
            magick_stddev=0.0,
            strict=True,
        )
        assert proc.returncode == 1
        assert "not ok - de: screen is not blank" in proc.stdout
        assert summary["rendered_frames"] == 0
        assert summary["strict"] is True

    def test_blank_frames_pass_in_non_strict_mode(self):
        proc, summary = run_walkthrough(
            {"00": "", "01": "", "02": ""},
            magick_stddev=0.0,
        )
        assert proc.returncode == 0
        assert summary["rendered_frames"] == 0
        # Non-strict: the blank check reports but does not fail the run.
        assert "not ok - de: screen is not blank" in proc.stdout

    def test_nothing_matched_prints_diagnosis(self):
        # Renders + advances, but OCR never matches any screen keyword: the
        # harness must print the no-window diagnosis instead of six silent
        # "screen not reached" lines.
        proc, summary = run_walkthrough(
            {"00": "clock ticking 12:00", "01": "clock ticking 12:01",
             "02": "clock ticking 12:02"},
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert "DIAGNOSIS" in proc.stdout
        assert "no installer screen was ever detected" in proc.stdout
        assert summary["screens"]["welcome"] is False


class TestTapContract:
    def test_tap_summary_lines(self):
        proc, _ = run_walkthrough(
            {"00": "Welcome to TunaOS installer. Get Started",
             "01": "Welcome to TunaOS installer. Get Started",
             "02": "Welcome to TunaOS installer. Get Started"},
        )
        # Non-strict run with only the welcome screen reached: other screens
        # report as not-ok TAP lines but do not fail the run (exit 0).
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert "# Results:" in proc.stdout
        assert "screens reached: welcome" in proc.stdout


class TestLeavesTheShellOverview:
    """Run 32450214451's gnome leg: a mapped, correctly stamped installer
    window, 9 frames, 2 visual states, zero page advances.

    The frames showed why -- the session sat in GNOME's Activities overview
    with the installer as a thumbnail behind the "Type to search" entry, so
    every key went to the shell. The focus-widening loop then walked onto the
    thumbnail's CLOSE button, which is worse than useless: one more Return
    would have closed the installer.
    """

    def test_escape_is_sent_before_any_advance_key(self):
        """Escape must come first, or the overview eats the whole run."""
        run_walkthrough({"0": "Welcome", "1": "Welcome"}, steps="2")
        keys = [c.split(None, 1)[1] for c in run_walkthrough.last_commands
                if c.startswith("sendkey ")]
        assert keys, "no keys were sent at all"
        assert keys[0] == "esc", (
            f"first key sent was {keys[0]!r}, not 'esc' -- an overview would "
            f"swallow it and every key after it (full order: {keys})"
        )

    def test_escape_precedes_the_first_activation(self):
        run_walkthrough({"0": "Welcome"}, steps="2")
        keys = [c.split(None, 1)[1] for c in run_walkthrough.last_commands
                if c.startswith("sendkey ")]
        assert "ret" in keys, f"no activation key was sent: {keys}"
        assert keys.index("esc") < keys.index("ret")

    def test_a_dismissed_overlay_is_reported(self):
        """High pixel-diff stub => the screen changed when esc was pressed."""
        proc, summary = run_walkthrough(
            {"0": "Welcome", "1": "Disk", "2": "Disk"},
            magick_ae=5000, steps="2")
        assert "shell overlay was covering the installer" in proc.stdout, (
            f"the dismissal was not reported:\n{proc.stdout}"
        )
        entry = _find_tap(summary, "frontmost at session start")
        assert entry is not None, "no frontmost assertion in the summary"
        assert entry["ok"] is False

    def test_no_overlay_is_reported_when_escape_changes_nothing(self):
        """magick_ae=0 => esc changed no pixels => nothing was covering it."""
        proc, summary = run_walkthrough(
            {"0": "Welcome", "1": "Welcome", "2": "Welcome"},
            magick_ae=0, steps="2")
        assert "shell overlay was covering the installer" not in proc.stdout
        entry = _find_tap(summary, "frontmost at session start")
        assert entry is not None
        assert entry["ok"] is True

    def test_the_overlay_finding_does_not_fail_the_run_on_its_own(self):
        """Reported, not enforced -- the wizard behind it has never been
        exercised on gnome, so failing here would swap one unknown for
        another. It must still be in the record."""
        _, summary = run_walkthrough(
            {"0": "Welcome", "1": "Disk", "2": "Disk"},
            magick_ae=5000, steps="2")
        entry = _find_tap(summary, "frontmost at session start")
        assert entry["enforced"] is False


def _find_tap(summary, needle):
    if not summary:
        return None
    for entry in summary.get("tap", []):
        if needle in entry.get("desc", ""):
            return entry
    return None


class TestVmPowersOffMidWalk:
    """Run 40309516730: the gnome leg's focus sweep powered the VM off at
    step 10 and the harness died on FileNotFoundError with no verdict/JSON."""

    def test_vm_exit_is_an_enforced_failure_with_summary(self):
        # 1 'esc' (overview probe) + step 1 'ret' + step 2 'ret' -> gone.
        proc, summary = run_walkthrough(
            {"00": "Welcome", "01": "Disk"}, steps="4",
            power_off_after_sendkeys=3)
        assert "Traceback" not in proc.stderr, proc.stderr
        assert proc.returncode == 1, proc.stdout + proc.stderr
        assert summary is not None
        assert summary["vm_gone_step"] == 2
        entry = _find_tap(summary, "VM stayed up")
        assert entry == {"ok": False, "desc": "de: VM stayed up for the whole "
                         "walkthrough", "enforced": True}

    def test_vm_that_stays_up_passes_the_check(self):
        proc, summary = run_walkthrough(
            {"00": "Welcome", "01": "Disk", "02": "Disk"})
        assert summary["vm_gone_step"] is None
        assert _find_tap(summary, "VM stayed up")["ok"] is True


WELCOME = "Welcome to Marlin\nGet Started"
DISK = "Select a disk\nvda 64 GB"
ENCRYPTION = "Disk encryption\nEncrypt this disk\nType Passphrase\nPassphrase\nConfirm"
SUMMARY = ("Confirm installation\nImage: ghcr.io/tuna-os/marlin:pantheon\n"
           "Hostname: marlin-a1b2\nDisk encryption: Passphrase")
CREDITS = "Credits\nCode by the contributors"
ACTIVATE = {"ret", "spc"}


def _steps():
    """The keys sent before each numbered frame, without the overview probe."""
    steps, keys = [], []
    for command in run_walkthrough.last_commands:
        verb, arg = command.split(None, 1)
        if verb == "sendkey":
            keys.append(arg)
        elif "/filled/" not in arg:
            steps.append(keys)
            keys = []
    # Frame 00 is taken twice: before and after the 'esc' of the probe.
    assert steps[:2] == [[], ["esc"]]
    return steps[2:]


def _typed(keys):
    """What was typed at each focus position: the text after each Tab."""
    return [entry for entry in
            "".join(" " if k == "tab" else k for k in keys if k not in ACTIVATE).split()]


class TestPassphrasePage:
    """Run 51070237717: the walk never typed a passphrase, so the page never
    let it continue to the summary (#5533)."""

    def test_the_same_value_goes_to_several_focus_positions(self):
        proc, _ = run_walkthrough({"00": ENCRYPTION, "01": SUMMARY}, steps="1")
        assert proc.returncode == 0, proc.stdout + proc.stderr
        [keys] = _steps()
        values = _typed(keys)
        assert len(values) >= 6
        assert len(set(values)) == 1
        assert values[0].isalnum() and values[0].islower() and values[0][0].isalpha()
        first = next(i for i, key in enumerate(keys) if key in ACTIVATE)
        assert _typed(keys[:first]) == values, "a key activated a widget mid-sweep"

    def test_the_sweep_uses_one_monitor_connection(self):
        run_walkthrough({"00": ENCRYPTION, "01": SUMMARY}, steps="1")
        [sweep] = [c for c in run_walkthrough.last_connections if len(c) > 1]
        assert len(_typed([c.split()[1] for c in sweep])) >= 6

    def test_the_filled_page_is_captured_apart_from_the_numbered_frames(self):
        _, summary = run_walkthrough({"00": ENCRYPTION, "01": SUMMARY}, steps="1")
        assert summary["frames"] == 2
        filled = [f for f in run_walkthrough.last_files if f.startswith("filled/")]
        assert len(filled) == 1
        assert len([f for f in run_walkthrough.last_files
                    if f.endswith(".png") and "/" not in f]) == 2

    def test_one_sweep_per_arrival(self):
        run_walkthrough({"00": ENCRYPTION, "01": ENCRYPTION, "02": WELCOME,
                         "03": ENCRYPTION, "04": SUMMARY}, steps="4")
        assert [bool(_typed(keys)) for keys in _steps()] == [True, False, False, True]

    @pytest.mark.parametrize("text", [
        SUMMARY,
        "Review your choices\nPassphrase: set",
        "Your account\nPassword\nComputer name",
        "Your account\nPassword\nDevice name",
        "Disk encryption\nPassphrase\nHostname",
    ])
    def test_it_never_types_where_the_hostname_can_be(self, text):
        run_walkthrough({"00": text, "01": text, "02": text}, steps="2")
        assert not any(_typed(keys) for keys in _steps())

    def test_a_password_page_without_a_spec_entry_is_filled(self):
        run_walkthrough({"00": "Your account\nPassword", "01": SUMMARY}, steps="1")
        assert _typed(_steps()[0])

    def test_a_spec_without_an_encryption_page_does_not_crash(self, tmp_path):
        spec = tmp_path / "screens.yaml"
        spec.write_text('screens:\n  - id: welcome\n    keywords: ["welcome"]\n')
        proc, summary = run_walkthrough(
            {"00": ENCRYPTION, "01": WELCOME, "02": ENCRYPTION}, steps="3", spec=spec)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert summary["frames"] == 4

    def test_a_vm_that_dies_during_the_sweep_is_reported(self):
        proc, summary = run_walkthrough(
            {"00": ENCRYPTION}, steps="3", power_off_after_sendkeys=10)
        assert "Traceback" not in proc.stderr, proc.stderr
        assert proc.returncode == 1
        assert summary["vm_gone_step"] == 1


class TestKeyMemory:
    def _choice(self, keys):
        """(tabs, activation key) of a step, without the typing sweep."""
        last = max((i for i, k in enumerate(keys) if k not in ACTIVATE | {"tab"}),
                   default=-1)
        rest = keys[last + 1:]
        return rest.count("tab"), rest[-1]

    def test_a_choice_that_went_back_is_not_repeated(self):
        run_walkthrough({"00": WELCOME, "01": ENCRYPTION, "02": WELCOME,
                         "03": ENCRYPTION, "04": WELCOME, "05": ENCRYPTION,
                         "06": SUMMARY}, steps="6")
        steps = [self._choice(keys) for keys in _steps()]
        on_encryption = [steps[1], steps[3], steps[5]]
        assert len(set(on_encryption)) == 3
        # The next tab count, not a new start from 0.
        assert [tabs for tabs, _ in on_encryption] == [0, 1, 2]
        # The choice that led forward from Welcome is used again.
        assert steps[0] == steps[2] == steps[4]

    def test_credits_is_closed_and_its_choice_is_not_repeated(self):
        run_walkthrough({"00": WELCOME, "01": CREDITS, "02": DISK}, steps="2")
        first, second = _steps()
        assert "esc" not in first
        assert second[0] == "esc"
        assert self._choice(first) != self._choice(second)

    def test_a_choice_that_stays_on_the_page_is_not_repeated(self):
        """A toggled switch changes pixels, but the page is the same."""
        run_walkthrough({f"{i:02d}": DISK for i in range(6)}, steps="5")
        keys = _steps()
        assert keys[0] == ["ret"]
        assert keys[1] == ["spc"]
        # Focus stays where it is, so one more Tab reaches the next widget.
        assert keys[2:] == [["tab", "spc"]] * 3

    def test_return_is_tried_again_on_a_new_page(self):
        run_walkthrough({"00": WELCOME, "01": WELCOME, "02": DISK, "03": SUMMARY},
                        steps="3", extra_env={"MAGICK_AE_01": "0"})
        assert _steps() == [["ret"], ["spc"], ["ret"]]

    def test_a_long_stall_neither_crashes_nor_stops_the_walk(self):
        proc, summary = run_walkthrough(
            {f"{i:02d}": DISK for i in range(25)}, magick_ae=0, steps="24")
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert summary["frames"] == 25
        assert any("esc" in keys for keys in _steps())


class TestWithoutPageDetection:
    # ret, spc, then one more tab per step to 8, then esc and a new sweep.
    EXPECTED = ([["ret"], ["spc"]] + [["tab"] * n + ["spc"] for n in range(1, 9)]
                + [["esc", "spc"], ["tab", "spc"]])

    def test_no_tesseract_keeps_the_key_sequence(self):
        proc, summary = run_walkthrough({"00": ENCRYPTION}, magick_ae=0, steps="12",
                                        have_tesseract=False)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert summary["ocr"] is False
        assert _steps() == self.EXPECTED

    def test_an_unknown_page_keeps_the_key_sequence(self):
        run_walkthrough({"00": "clock ticking"}, magick_ae=0, steps="12")
        assert _steps() == self.EXPECTED


class TestStopAtHostname:
    FRAMES = {"00": WELCOME, "01": SUMMARY, "02": "Installing image"}
    STOP = {"TBOX_WALKTHROUGH_STOP_AT_HOSTNAME": "true"}

    def test_a_measurement_run_stops_at_a_readable_hostname(self):
        proc, summary = run_walkthrough(self.FRAMES, steps="5", extra_env=self.STOP)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert len(_steps()) == 1
        assert summary["frames"] == 2
        assert summary["proposed_hostname"]["value"] == "marlin-a1b2"

    @pytest.mark.parametrize("env", [
        {}, {"TBOX_WALKTHROUGH_STOP_AT_HOSTNAME": "false"},
        {"TBOX_WALKTHROUGH_STOP_AT_HOSTNAME": ""}])
    def test_a_normal_run_takes_every_step(self, env):
        run_walkthrough(self.FRAMES, steps="3", extra_env=env)
        assert len(_steps()) == 3

    def test_a_summary_without_a_readable_hostname_does_not_stop(self):
        frames = dict(self.FRAMES, **{"01": "Confirm installation\nHostname: ma"})
        run_walkthrough(frames, steps="3", extra_env=self.STOP)
        assert len(_steps()) == 3
