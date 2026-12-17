"""tunaOS#4090: the encrypted boot is unlocked on screen, not serial.

The installed LUKS boot keeps Plymouth and its normal console, so the
passphrase prompt never reaches serial. The gate must observe the branded
prompt in framebuffer pixels, reject a wrong passphrase, type the right one
with monitor sendkey, and retain no frame captured while a secret is typed.
A plain desktop greeter ("Password") must not count as a disk prompt, and a
TPM auto-unlock observation must not stop on a later login screen.

Falsification: behavioural. The tests draw the Plymouth/text-console frames,
run the real ScreenGate state machine with a fake guest, and assert prompt
classification, wrong-password rejection and the zero-capture-during-entry
invariant. Removing the serial-independent screen path, or typing into the
serial socket, makes the script tests fail.
"""

import importlib.util
import json
import sys
from pathlib import Path

ISO_E2E = (Path(__file__).resolve().parents[2] / "scripts" / "iso-e2e.sh").read_text()

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import luks_screen

PASSPHRASE = "tunaos-e2e-luks"
W, H = 1024, 768
CX, CY = W // 2, H // 2
PROMPT_INK = (10, 200, 30)
REJECT_INK = (200, 30, 180)
LOGO_INK = (240, 140, 20)
KERNEL_INK = (170, 170, 170)
GREETER_INK = (90, 90, 90)


def draw(kind):
    pixels = bytearray(W * H * 3)

    def rect(x0, y0, x1, y1, colour):
        for y in range(y0, y1):
            pixels[(y * W + x0) * 3 : (y * W + x1) * 3] = bytes(colour) * (x1 - x0)

    if kind in ("boot", "text_console"):
        rect(0, 0, 420, 14, KERNEL_INK)
    if kind in ("branded", "branded_reject", "splash"):
        rect(CX - 70, CY - 70, CX + 70, CY + 70, LOGO_INK)
    if kind in ("branded", "branded_reject", "blank_logo_prompt"):
        rect(CX - 150, CY + 128, CX + 150, CY + 146, PROMPT_INK)
        rect(CX - 80, CY + 156, CX + 80, CY + 172, PROMPT_INK)
    if kind == "branded_reject":
        rect(CX - 60, CY + 180, CX + 60, CY + 194, REJECT_INK)
    if kind == "text_console":
        rect(0, 16, 380, 30, PROMPT_INK)
    if kind == "greeter":
        # Only "Password" exists on a login screen, far from the Plymouth
        # prompt band; it must not satisfy the full-frame phrase match.
        rect(0, 0, W, 32, GREETER_INK)
    return b"P6\n%d %d\n255\n" % (W, H) + bytes(pixels)


def transformed(colour):
    return bytes(luks_screen._DARK_UI[c] for c in colour)


def fake_ocr(path):
    _, _, pixels = luks_screen.read_ppm(path)
    text = []
    if transformed(PROMPT_INK) in pixels:
        text.append("Please enter passphrase for disk root:\nEnter disk password")
    if transformed(REJECT_INK) in pixels:
        text.append("Sorry, try again")
    return "\n".join(text)


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class FakeGuest:
    """The installed boot through framebuffer, HMP sendkey and serial."""

    def __init__(
        self, clock, boot, passphrase=PASSPHRASE, accept_any=False, greeter_after_unlock=False
    ):
        self.clock = clock
        self.boot = list(boot)
        self.passphrase = passphrase
        self.accept_any = accept_any
        self.greeter_after_unlock = greeter_after_unlock
        self.screens = []
        self.typed = ""
        self.typing = False
        self.keys = []
        self.entries = []
        self.captures = []
        self.serial = b"Booting `Skipjack (ostree:0)'\n"
        self.unlocked = False

    def screen(self):
        if self.screens:
            return self.screens.pop(0) if len(self.screens) > 1 else self.screens[0]
        return self.boot.pop(0) if len(self.boot) > 1 else self.boot[0]

    def capture(self, path):
        self.clock.now += 1
        kind = self.screen()
        self.captures.append((self.typing, kind))
        Path(path).write_bytes(draw(kind))

    def sendkey(self, key):
        self.keys.append(key)
        if key != "ret":
            self.typing = True
            char = {"minus": "-", "spc": " "}.get(key, key)
            if char.startswith("shift-"):
                char = char[6:].upper()
            self.typed += char
            return
        self.typing = False
        self.entries.append(self.typed)
        correct = self.typed == self.passphrase
        self.typed = ""
        if correct or self.accept_any:
            self.unlocked = True
            self.screens = ["splash", "greeter" if self.greeter_after_unlock else "desktop"]
            self.serial += (
                b"TUNAOS_DESKTOP_CONTRACT_OK\nTUNAOS_BOOT_ID 4b1f0a92-1111-2222-3333-444455556666\n"
            )
        else:
            self.screens = ["splash", "branded_reject", "branded"]

    def poll_serial(self):
        self.clock.now += 1
        return self.serial


def gate(tmp_path, guest, clock, **options):
    options.setdefault("prompt_timeout", 120)
    return luks_screen.ScreenGate(
        tmp_path / "observation",
        options.pop("passphrase", PASSPHRASE),
        capture=guest.capture,
        ocr=fake_ocr,
        sendkey=guest.sendkey,
        poll_serial=guest.poll_serial,
        clock=clock,
        sleep=clock.sleep,
        log=lambda line: None,
        **options,
    )


def test_text_console_prompt_is_not_the_plymouth_prompt(tmp_path):
    clock = Clock()
    guest = FakeGuest(clock, ["boot", "text_console"])
    observed = gate(tmp_path, guest, clock).run()
    assert observed["prompt"] == "prompt_observed_unbranded"
    assert observed["unlocked"] is True


def test_a_greeter_password_is_not_a_disk_prompt(tmp_path):
    clock = Clock()
    guest = FakeGuest(clock, ["greeter"])
    observed = gate(tmp_path, guest, clock).run()
    assert observed["prompt"] == "prompt_not_observed"
    assert guest.keys == []


def test_wrong_passphrase_is_rejected_before_unlock(tmp_path):
    clock = Clock()
    guest = FakeGuest(clock, ["boot", "branded"])
    observed = gate(tmp_path, guest, clock, wrong_first=True).run()
    assert observed["wrong_password"] == "rejected"
    assert observed["unlocked"] is True
    assert guest.entries[0] != PASSPHRASE
    assert guest.entries[1] == PASSPHRASE


def test_no_frame_is_captured_while_a_secret_is_typed(tmp_path):
    clock = Clock()
    guest = FakeGuest(clock, ["boot", "branded"])
    observed = gate(tmp_path, guest, clock, wrong_first=True).run()
    assert observed["unlocked"] is True
    assert not any(typing for typing, _ in guest.captures)
    out = tmp_path / "observation"
    assert sorted(p.name for p in out.iterdir()) == ["frame-000.ppm", "observations.json"]
    report = json.loads((out / "observations.json").read_text())
    assert report["retained_frame"]["captured_before_secret_entry"] is True
    assert [e["frames_captured_during_entry"] for e in report["secret_entries"]] == [0, 0]
    published = (out / "observations.json").read_text()
    for secret in (PASSPHRASE, *luks_screen.WRONG_PASSPHRASES):
        assert secret not in published


def test_observe_only_ignores_the_later_greeter(tmp_path):
    clock = Clock()
    guest = FakeGuest(clock, ["boot", "greeter"], greeter_after_unlock=True)
    observed = gate(tmp_path, guest, clock, observe_only=True).run()
    # No prompt: the disk was already unlocked, so observe-only succeeds on
    # root serial and does not mistake the later greeter's Password for one.
    assert observed["prompt"] == "prompt_not_observed"
    assert guest.keys == []


def test_no_prompt_means_nothing_is_typed(tmp_path):
    clock = Clock()
    guest = FakeGuest(clock, ["boot"])
    observed = gate(tmp_path, guest, clock).run()
    assert observed["prompt"] == "prompt_not_observed"
    assert guest.keys == []


# ── luks-first-boot.py screen mode ──────────────────────────────────────────

spec = importlib.util.spec_from_file_location(
    "luks_first_boot_harness", ROOT / "tests/test_luks_first_boot.py"
)
harness = importlib.util.module_from_spec(spec)
spec.loader.exec_module(harness)


def run_script(
    tmp_path, monkeypatch, guest_options, serial_chunks, wrong_first="0", observe_only="0"
):
    guests = []
    real_gate = luks_screen.ScreenGate

    def production(output, passphrase, **options):
        clock = Clock()
        guest = FakeGuest(clock, **guest_options)
        guests.append(guest)
        options.update(capture=guest.capture, ocr=fake_ocr, sendkey=guest.sendkey)
        return real_gate(output, passphrase, **options)

    monkeypatch.setattr(luks_screen, "ScreenGate", production)
    monkeypatch.setattr("lib.luks_secret.read_passphrase", lambda *a, **k: PASSPHRASE)
    monkeypatch.setenv("TUNAOS_LUKS_SCREEN_OUTPUT", str(tmp_path / "observation"))
    monkeypatch.setenv("TUNAOS_LUKS_SCREEN_WRONG_FIRST", wrong_first)
    monkeypatch.setenv("TUNAOS_LUKS_SCREEN_OBSERVE_ONLY", observe_only)
    res = harness._run(
        [
            "luks-first-boot.py",
            "/tmp/serial.sock",
            "/tmp/monitor.sock",
            "--passphrase-stdin",
            "900",
            "300",
        ],
        serial_chunks=serial_chunks,
    )
    return res, guests[0]


def test_script_never_types_the_passphrase_into_serial(tmp_path, monkeypatch):
    res, guest = run_script(
        tmp_path,
        monkeypatch,
        {"boot": ["boot", "branded"]},
        [b"Please enter passphrase for disk root:\n"]
        + [b"\n"] * 12
        + [b"TUNAOS_DESKTOP_CONTRACT_OK\n"],
        wrong_first="1",
    )
    assert res["exit_code"] == 0, res["stdout"]
    assert res["serial_sent"] == ""
    assert guest.entries[-1] == PASSPHRASE
    assert "LUKS_SCREEN prompt=prompt_observed_branded" in res["stdout"]
    assert "LUKS_SCREEN wrong_password=rejected" in res["stdout"]
    assert "LUKS_SCREEN unlocked=yes" in res["stdout"]
    assert PASSPHRASE not in res["stdout"]


def test_script_fails_when_the_screen_has_no_prompt(tmp_path, monkeypatch):
    res, guest = run_script(
        tmp_path,
        monkeypatch,
        {"boot": ["boot"]},
        [b"Please enter passphrase for disk root:\n"],
    )
    assert res["exit_code"] == 2
    assert "prompt never appeared on screen" in res["stdout"]
    assert res["serial_sent"] == "" and guest.keys == []


def test_script_fails_when_the_wrong_passphrase_unlocks(tmp_path, monkeypatch):
    res, guest = run_script(
        tmp_path,
        monkeypatch,
        {"boot": ["branded"], "accept_any": True},
        [b"\n", b"\n", b"\n", b"TUNAOS_DESKTOP_CONTRACT_OK\n"],
        wrong_first="1",
    )
    assert res["exit_code"] == 6
    assert len(guest.entries) == 1
    assert "LUKS_SCREEN wrong_password=accepted" in res["stdout"]


def test_observe_only_succeeds_when_root_is_reached_without_a_prompt(tmp_path, monkeypatch):
    res, guest = run_script(
        tmp_path,
        monkeypatch,
        {"boot": ["boot"], "greeter_after_unlock": True},
        [b"TUNAOS_DESKTOP_CONTRACT_OK\n"],
        observe_only="1",
    )
    assert res["exit_code"] == 0, res["stdout"]
    assert guest.keys == []
    assert "root filesystem reached" in res["stdout"]


# ── iso-e2e.sh wiring ────────────────────────────────────────────────────────


def test_qualification_keeps_the_installed_plymouth_path():
    """No console=ttyS0/plymouth.enable=0 may reach the installed BLS."""
    start = ISO_E2E.index("append_installed_serial_kargs() {")
    bls = ISO_E2E[start : ISO_E2E.index("# Wait up to $2 seconds", start)]
    code = "\n".join(line for line in bls.splitlines() if not line.lstrip().startswith("#"))
    for forbidden in ("console=ttyS0", "rd.plymouth=0", "plymouth.enable=0"):
        assert forbidden not in code


def test_qualification_boot_is_iso_detached_and_screen_gated():
    start = ISO_E2E.index("start_installed_unlock_vm() {")
    boot = ISO_E2E[start : ISO_E2E.index("unlock_installed_screen() {", start)]
    assert "media=cdrom" not in boot and "scsi-cd" not in boot
    assert "bootindex=0" in boot
    assert "TUNAOS_LUKS_SCREEN_OUTPUT=" in ISO_E2E
    assert "TUNAOS_LUKS_SCREEN_VNC=" in ISO_E2E
    assert "TUNAOS_LUKS_SCREEN_WRONG_FIRST=" in ISO_E2E
    assert "--passphrase-stdin" in ISO_E2E


def test_qualification_reports_each_stage_and_distinct_boot_ids():
    for stage in (
        "stage=install",
        "stage=${phase}_boot",
        "stage=${phase}_session",
        "stage=complete",
        "warm boot reused the cold kernel boot ID",
    ):
        assert stage in ISO_E2E
    assert "TUNAOS_BOOT_ID" in ISO_E2E
    assert "TUNAOS_IMAGE_IDENTITY" in ISO_E2E


def test_no_observer_captures_during_secret_entry():
    # The timelapse recorder shares the monitor socket; it must be stopped
    # before the unlock helper types a key, and the helper itself refuses to
    # capture while an entry is in progress.
    assert 'bash "${SCRIPT_DIR}/record-timelapse.sh" stop "$TIMELAPSE_DIR"' in ISO_E2E
    assert (
        "capture_during_secret_entry" in (ROOT / "scripts" / "lib" / "luks_screen.py").read_text()
    )


def test_plain_and_encrypted_qualification_are_independent_modes():
    # Each dispatch runs one leg. A plain result must not inherit the LUKS
    # evidence gate, and an encrypted result must not inherit the plain
    # no-prompt observation.
    assert 'TUNAOS_E2E_QUALIFY_PLAIN' in ISO_E2E
    assert 'TUNAOS_PLAIN_QUALIFY' in ISO_E2E
    assert 'TUNAOS_E2E_QUALIFY_PLAIN=1' in ISO_E2E
    assert '[[ "$PLAIN" -eq 1 && "${TUNAOS_E2E_QUALIFY_PLAIN:-0}" -eq 1 ]]' in ISO_E2E
    assert '[[ "$LUKS" -eq 1 && "${TUNAOS_E2E_QUALIFY_ENCRYPTED:-0}" -eq 1 ]]' in ISO_E2E


def test_plain_qualification_boot_is_iso_detached_and_egress_disabled():
    start = ISO_E2E.index("start_installed_plain_vm() {")
    boot = ISO_E2E[start : ISO_E2E.index("run_qualified_plain_boot() {", start)]
    assert "media=cdrom" not in boot and "scsi-cd" not in boot
    assert "bootindex=0" in boot
    assert "restrict=on" in boot
    assert "TUNAOS_PLAIN_QUALIFY stage=complete" in ISO_E2E


def test_qualification_requires_a_real_session_and_offline_install():
    assert "export TUNAOS_E2E_SESSION_LOGIN=1 TUNAOS_E2E_REQUIRE_SESSION=1" in ISO_E2E
    assert 'record_qualification "${prefix} stage=${phase}_session status=pass"' in ISO_E2E
    assert '"$(e2e_offline)" -ne 1' in ISO_E2E


def test_qualification_boot_does_not_let_tpm_stand_in_for_the_passphrase():
    start = ISO_E2E.index("start_installed_unlock_vm() {")
    boot = ISO_E2E[start : ISO_E2E.index("unlock_installed_screen() {", start)]
    assert 'local -a tpm_args=()' in boot
    assert '"${tpm_args[@]}"' in boot
    # The qualification branch must not restart swtpm or pass TPM_ARGS.
    qual = boot[boot.index('if [[ "${TUNAOS_E2E_QUALIFY_ENCRYPTED:-0}" -eq 1 ]]'):]
    assert 'start_swtpm keep' not in qual.split('else')[0]


def test_plain_mode_uses_no_encryption_recipe():
    assert '[[ "$LUKS" -eq 1 && "$PLAIN" -ne 1 ]] && encryption_json=' in ISO_E2E
    assert "local encryption_json='{\"type\": \"none\"}'" in ISO_E2E


def test_plain_install_refuses_a_luks_header():
    assert 'plain_luks=' in ISO_E2E
    assert 'TUNAOS_PLAIN_QUALIFY stage=install status=fail reason=encrypted-header' in ISO_E2E
    assert 'grep -c crypto_LUKS' in ISO_E2E
