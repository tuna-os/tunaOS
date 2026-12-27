"""tunaOS#5977: Pantheon greeter user-card count and guest evidence at stages 5 and 7.

In image-installer run 50838111534, marlin:pantheon showed one "Tester" card
after the first boot (usb-5-greeter.png) and two identical "Tester" cards side
by side after bootc switch and rollback (usb-7-switch.png, cdrom-7-switch.png,
usb-7-switch-rollback.png) for a single uid 1000 account.

The harness now counts user cards on Pantheon greeter screenshots at stage 5
and stage 7, captures guest evidence (/etc/passwd, /var/lib/AccountsService/users/,
AccountsService ListCachedUsers (name and uid of each object), lightdm --show-config, accounts-daemon
and lightdm journals, and /var/log/lightdm), and fails the stage when the card
count exceeds the number of human accounts.

Falsification: behavioural. Before the change, guest_checks has no card counter
and run_e2e passes stages 5 and 7 on marlin:pantheon even when two "Tester"
cards are shown for one human account.
"""

from __future__ import annotations

import importlib.util
import json
import struct
import sys
import time
import types
import zlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
E2E = ROOT / "scripts/installer-e2e"


def load(name):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, E2E / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


for _name in (
    "atspi_match",
    "qmp_input",
    "tree_dump",
    "stages",
    "ocr_fallback",
    "driver",
    "qmp_client",
    "proposed_hostname",
    "evidence_checks",
    "qemu_cmd",
    "guest_checks",
    "stage_walkers",
):
    load(_name)
run_e2e = load("run_e2e")
ocr = sys.modules["ocr_fallback"]

PASSWD_ONE_USER = (
    "root:x:0:0:root:/root:/bin/bash\n"
    "nobody:x:65534:65534:Kernel Overflow User:/:/usr/bin/nologin\n"
    "lightdm:x:970:970:Light Display Manager:/var/lib/lightdm:/usr/bin/nologin\n"
    "tester:x:1000:1000:Tester:/home/tester:/bin/bash\n"
)

PROBE_REPLY = (
    "@@ passwd\n"
    f"{PASSWD_ONE_USER}"
    "@@ accounts-service-users\n"
    "total 4\n"
    "-rw-r--r-- 1 root root 58 Dec 21 05:00 tester\n"
    "--- /var/lib/AccountsService/users/tester\n"
    "[User]\n"
    "Session=pantheon-wayland\n"
    "SystemAccount=false\n"
    "@@ accounts-service-list\n"
    'ao 1 "/org/freedesktop/Accounts/User1000"\n'
    "@@ lightdm-show-config\n"
    "[Seat:*]\n"
    "greeter-session=io.elementary.greeter\n"
    "user-session=pantheon-wayland\n"
    "@@ accounts-service-cached-users\n"
    '/org/freedesktop/Accounts/User1000 s "tester" t 1000\n'
    "@@ journal-accounts-lightdm\n"
    "[12.345] accounts-daemon[500]: started\n"
    "[13.456] lightdm[550]: Seat seat0: Starting\n"
    "@@ lightdm-logs\n"
    "--- /var/log/lightdm/lightdm.log\n"
    "[+1.00s] DEBUG: Greeter start authentication for tester\n"
)

ONE_CARD_WORDS = [
    ("Tester", 615, 420, 50, 16),
    ("Password", 605, 470, 62, 14),
]

TWO_CARD_WORDS = [
    ("Tester", 430, 420, 50, 16),
    ("Password", 420, 470, 62, 14),
    ("Tester", 790, 420, 50, 16),
]

ZERO_CARD_WORDS = [
    ("e2e-host", 10, 8, 60, 12),
]


def _minimal_png(path: Path, width: int, height: int) -> Path:
    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00" + b"\x00\x00\x00" * width)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b""))
    return path


def test_human_accounts_ignores_system_and_nologin_entries():
    assert run_e2e.human_accounts(PASSWD_ONE_USER) == [("tester", "Tester")]


def test_card_counter_reads_one_card_and_two_card_fixtures(monkeypatch, tmp_path):
    accounts = run_e2e.human_accounts(PASSWD_ONE_USER)
    assert run_e2e.count_greeter_cards_in_words(ONE_CARD_WORDS, accounts) == 1
    assert run_e2e.count_greeter_cards_in_words(TWO_CARD_WORDS, accounts) == 2
    assert run_e2e.count_greeter_cards_in_words([("e2e-host", 10, 8, 60, 12)], accounts) == 0

    one_png = _minimal_png(tmp_path / "one.png", 1280, 800)
    two_png = _minimal_png(tmp_path / "two.png", 1280, 800)
    small_png = _minimal_png(tmp_path / "small.png", 640, 400)

    monkeypatch.setattr(ocr, "ocr_available", lambda: False)
    assert run_e2e.pantheon_greeter_card_count(one_png, accounts) is None

    seen_regions = []

    def fake_words(png, contrast=False, region=None):
        seen_regions.append((Path(png).name, contrast, region))
        if Path(png).name == "two.png":
            return TWO_CARD_WORDS if contrast else ONE_CARD_WORDS
        return ONE_CARD_WORDS

    monkeypatch.setattr(ocr, "ocr_available", lambda: True)
    monkeypatch.setattr(ocr, "words", fake_words)

    assert run_e2e.pantheon_greeter_card_count(one_png, accounts) == 1
    assert run_e2e.pantheon_greeter_card_count(two_png, accounts) == 2
    assert run_e2e.pantheon_greeter_card_count(small_png, accounts) == 1
    assert ("one.png", False, run_e2e.PANTHEON_GREETER_REGION) in seen_regions
    assert ("small.png", False, None) in seen_regions

    monkeypatch.setattr(ocr, "words", lambda *_a, **_k: ZERO_CARD_WORDS)
    assert run_e2e.pantheon_greeter_card_count(one_png, accounts) == 0

    def failing_words(*_a, **_k):
        raise OSError("tesseract missing")

    monkeypatch.setattr(ocr, "words", failing_words)
    assert run_e2e.pantheon_greeter_card_count(one_png, accounts) is None


def test_multiword_display_name_is_counted_once_per_card():
    accounts = [("alice", "Alice Smith")]
    words = [
        ("Alice", 400, 420, 40, 16),
        ("Smith", 448, 420, 45, 16),
        ("Alice", 760, 420, 40, 16),
        ("Smith", 808, 420, 45, 16),
    ]
    assert run_e2e.count_greeter_cards_in_words(words, accounts) == 2


class PantheonGuest:
    CANDIDATE = "sha256:" + "c" * 64
    BASELINE = "sha256:" + "b" * 64
    GREETER = "1 970 lightdm seat0 100 greeter tty1\n"
    USER_SESSION = "2 1000 tester seat0 200 user tty2\n"

    def __init__(self, card_words_by_shot):
        self.boot = 0
        self.pictures = {}
        self.card_words_by_shot = card_words_by_shot
        self.probes = []

    def ssh_run(self, _port, _key, command, user="liveuser", timeout=120):
        if command == run_e2e.PANTHEON_GREETER_PROBE:
            self.probes.append(user)
            return 0, PROBE_REPLY
        if "systemctl reboot" in command:
            self.boot += 1
            return 0, ""
        if command.startswith("cat /proc/sys/kernel/random/boot_id"):
            return 0, f"boot-{self.boot}"
        if command.startswith("bootc status"):
            digest = self.CANDIDATE if self.boot == 1 else self.BASELINE
            image = {"image": {"image": "ghcr.io/tuna-os/marlin:pantheon"}, "imageDigest": digest}
            return 0, json.dumps({"spec": {"image": {"image": "ghcr.io/tuna-os/marlin:pantheon"}}, "status": {"booted": {"image": image}}})
        if "loginctl list-sessions" in command:
            return 0, self.USER_SESSION if self.boot == 0 else self.GREETER
        if "getenforce;" in command:
            return 0, "Enforcing\nactive\nactive\n" + self.USER_SESSION
        if "ps -u " in command:
            return 0, "/usr/bin/io.elementary.wingpanel\n/usr/bin/io.elementary.dock\n"
        return 0, ""

    def send_keys(self, *_k):
        pass

    def screendump(self, ppm):
        stem = Path(ppm).stem.removeprefix("usb-")
        self.pictures[stem] = True
        _minimal_png(Path(ppm).with_suffix(".png"), 1280, 800)


def _run_pantheon(
    monkeypatch, tmp_path, card_words_by_shot, candidate="", ocr_available=True, blank_shots=(), blank_once=()
):
    guest = PantheonGuest(card_words_by_shot)
    monkeypatch.setattr(run_e2e, "time", types.SimpleNamespace(**{**vars(time), "sleep": lambda _s: None}))
    monkeypatch.setattr(run_e2e, "Qmp", lambda _sock: guest)
    monkeypatch.setattr(run_e2e, "ssh_run", guest.ssh_run)
    monkeypatch.setattr(run_e2e, "to_png", lambda _ppm, png: png)
    taken = {}

    def is_blank(png):
        stem = Path(png).stem.removeprefix("usb-")
        taken[stem] = taken.get(stem, 0) + 1
        return stem in blank_shots or (stem in blank_once and taken[stem] == 1)

    monkeypatch.setattr(run_e2e, "blank", is_blank)
    monkeypatch.setattr(run_e2e, "DISPLAY_RECORDS", {})
    monkeypatch.setattr(run_e2e, "type_disk_passphrase", lambda *_a: False)
    monkeypatch.setattr(run_e2e, "middle_stages_atspi", lambda *_a: 0)
    monkeypatch.setattr(run_e2e, "wait_installed_system", lambda *_a, **_k: (True, "installed"))
    monkeypatch.setattr(run_e2e, "drive_initial_setup", lambda *_a: (True, ["pressed 'Finish Setup'"], True))
    monkeypatch.setattr(run_e2e, "recovery_key_opens_the_disk", lambda *_a: True)
    monkeypatch.setattr(run_e2e, "picture_verdict", lambda *_a: (True, {}))
    monkeypatch.setattr(run_e2e, "first_run_picture", lambda *_a: {"note": "ok"})
    monkeypatch.setattr(run_e2e, "apply_el10_cmdline_check", lambda _args, result: result)
    monkeypatch.setattr(run_e2e, "watched_bootc_switch", lambda *_a: {"rc": 0, "samples": [], "output": ""})
    monkeypatch.setattr(ocr, "ocr_available", lambda: ocr_available)
    monkeypatch.setattr(
        ocr,
        "words",
        lambda png, **_k: card_words_by_shot.get(Path(png).stem.removeprefix("usb-"), []),
    )
    args = types.SimpleNamespace(
        work=tmp_path,
        virgl=False,
        tpm=False,
        no_atspi=False,
        ssh_port=2222,
        ssh_key="id",
        cell="marlin:pantheon",
        filesystem="ext4",
        baseline=guest.BASELINE,
        candidate=candidate,
    )
    code = run_e2e._run_stages(args, "usb", tmp_path, tmp_path, lambda: None, [], {})
    stages = {s["id"]: s for s in json.loads((tmp_path / "usb-stages.json").read_text())["stages"]}
    return guest, code, stages


@pytest.mark.parametrize(
    ("cards", "ocr_ok", "want_status", "want_cards", "want_code"),
    [
        (ONE_CARD_WORDS, True, "pass", 1, 3),  # stage 7 is "todo" (no candidate) -> code 3
        (TWO_CARD_WORDS, True, "fail", 2, 3),
        (ZERO_CARD_WORDS, True, "fail", 0, 3),
        (ONE_CARD_WORDS, False, "unverified", None, 3),
    ],
)
def test_stage_5_pantheon_checks_greeter_cards_and_evidence(
    monkeypatch, tmp_path, cards, ocr_ok, want_status, want_cards, want_code
):
    guest, code, stages = _run_pantheon(monkeypatch, tmp_path, {"5-greeter": cards}, ocr_available=ocr_ok)
    assert code == want_code
    stage5 = stages["first-boot-setup"]
    assert stage5["status"] == want_status
    assert len(stage5["greeter-cards"]) == 1
    gc = stage5["greeter-cards"][0]
    assert gc["picture"] == "5-greeter"
    assert gc["cards"] == want_cards
    assert gc["human-accounts"] == 1
    assert gc["accounts"] == ["tester"]
    assert gc["ok"] is (want_status == "pass")
    for section in (
        "passwd",
        "accounts-service-users",
        "accounts-service-list",
        "lightdm-show-config",
        "accounts-service-cached-users",
        "journal-accounts-lightdm",
        "lightdm-logs",
    ):
        assert gc["evidence"][section]
    assert guest.probes == ["root"]
    if want_status != "pass":
        assert "5-greeter" in stage5["error"]
        assert gc["error"] in stage5["error"]


@pytest.mark.parametrize(
    ("cards", "ocr_ok", "want_status", "want_cards"),
    [
        (ONE_CARD_WORDS, True, "pass", 1),
        (TWO_CARD_WORDS, True, "fail", 2),
        (ZERO_CARD_WORDS, True, "fail", 0),
        (ONE_CARD_WORDS, False, "unverified", None),
    ],
)
def test_stage_5_installer_account_login_checks_pantheon_greeter_cards(
    monkeypatch, tmp_path, cards, ocr_ok, want_status, want_cards
):
    guest = PantheonGuest({"5-greeter": cards})
    monkeypatch.setattr(run_e2e, "time", types.SimpleNamespace(**{**vars(time), "sleep": lambda _s: None}))
    monkeypatch.setattr(run_e2e, "ssh_run", guest.ssh_run)
    monkeypatch.setattr(run_e2e, "log_in_at_greeter", lambda *_a: None)
    monkeypatch.setattr(ocr, "ocr_available", lambda: ocr_ok)
    monkeypatch.setattr(ocr, "words", lambda *_a, **_k: cards)
    png = _minimal_png(tmp_path / "usb-5-greeter.png", 1280, 800)
    args = types.SimpleNamespace(ssh_port=2222, ssh_key="id", cell="marlin:pantheon")
    result = run_e2e.installer_account_login(args, lambda _n: png, None, "proof")
    assert result["status"] == want_status
    assert len(result["greeter-cards"]) == 1
    check = result["greeter-cards"][0]
    assert check["cards"] == want_cards
    assert check["ok"] is (want_status == "pass")
    if want_status != "pass":
        assert "5-greeter" in result["error"]
        assert check["error"] in result["error"]


def test_non_pantheon_cell_skips_greeter_card_check(monkeypatch, tmp_path):
    assert not run_e2e.is_pantheon_cell("albacore:gnome")
    assert run_e2e.is_pantheon_cell("marlin:pantheon")
    assert run_e2e.is_pantheon_cell("icefish:pantheon-nvidia")

    guest = PantheonGuest({"5-greeter": TWO_CARD_WORDS})
    monkeypatch.setattr(run_e2e, "time", types.SimpleNamespace(**{**vars(time), "sleep": lambda _s: None}))
    monkeypatch.setattr(run_e2e, "ssh_run", guest.ssh_run)
    monkeypatch.setattr(run_e2e, "log_in_at_greeter", lambda *_a: None)
    monkeypatch.setattr(ocr, "ocr_available", lambda: True)
    monkeypatch.setattr(ocr, "words", lambda *_a, **_k: TWO_CARD_WORDS)
    png = _minimal_png(tmp_path / "usb-5-greeter.png", 1280, 800)
    args = types.SimpleNamespace(ssh_port=2222, ssh_key="id", cell="albacore:gnome")
    result = run_e2e.installer_account_login(args, lambda _n: png, None, "proof")
    assert result["status"] == "pass"
    assert "greeter-cards" not in result
    assert guest.probes == []


def test_probe_timeout_records_error_without_crashing(monkeypatch, tmp_path):
    import subprocess

    def failing_ssh(*_a, **_k):
        raise subprocess.TimeoutExpired("ssh", 90)

    monkeypatch.setattr(run_e2e, "ssh_run", failing_ssh)
    monkeypatch.setattr(ocr, "ocr_available", lambda: True)
    monkeypatch.setattr(ocr, "words", lambda *_a, **_k: ONE_CARD_WORDS)
    png = _minimal_png(tmp_path / "5-greeter.png", 1280, 800)
    args = types.SimpleNamespace(ssh_port=2222, ssh_key="id", cell="marlin:pantheon")
    record = run_e2e.check_pantheon_greeter(args, png, "5-greeter")
    assert record["ok"] is True
    assert record["cards"] == 1
    assert record["human-accounts"] is None
    assert record["probe-error"]

    monkeypatch.setattr(ocr, "words", lambda *_a, **_k: TWO_CARD_WORDS)
    excess = run_e2e.check_pantheon_greeter(args, png, "5-greeter")
    assert excess["ok"] is False
    assert excess["status"] == "fail"
    assert excess["cards"] == 2

    monkeypatch.setattr(ocr, "words", lambda *_a, **_k: ZERO_CARD_WORDS)
    zero = run_e2e.check_pantheon_greeter(args, png, "5-greeter")
    assert zero["ok"] is False
    assert zero["status"] == "unverified"
    assert zero["cards"] == 0

    monkeypatch.setattr(ocr, "ocr_available", lambda: False)
    no_ocr = run_e2e.check_pantheon_greeter(args, png, "5-greeter")
    assert no_ocr["ok"] is False
    assert no_ocr["status"] == "unverified"
    assert no_ocr["cards"] is None


def test_check_pantheon_greeter_ocr_exception_is_unverified(monkeypatch, tmp_path):
    import subprocess

    guest = PantheonGuest({})
    monkeypatch.setattr(run_e2e, "ssh_run", guest.ssh_run)
    monkeypatch.setattr(ocr, "ocr_available", lambda: True)

    def broken_ocr(*_a, **_k):
        raise subprocess.CalledProcessError(1, "tesseract")

    monkeypatch.setattr(ocr, "words", broken_ocr)
    png = _minimal_png(tmp_path / "5-greeter.png", 1280, 800)
    args = types.SimpleNamespace(ssh_port=2222, ssh_key="id", cell="marlin:pantheon")
    record = run_e2e.check_pantheon_greeter(args, png, "5-greeter")
    assert record["ok"] is False
    assert record["status"] == "unverified"
    assert record["cards"] is None


def test_check_pantheon_greeter_no_human_accounts_in_passwd(monkeypatch, tmp_path):
    no_humans_probe = "@@ passwd\nroot:x:0:0:root:/root:/bin/bash\n"
    monkeypatch.setattr(run_e2e, "ssh_run", lambda *_a, **_k: (0, no_humans_probe))
    monkeypatch.setattr(ocr, "ocr_available", lambda: True)
    png = _minimal_png(tmp_path / "5-greeter.png", 1280, 800)
    args = types.SimpleNamespace(ssh_port=2222, ssh_key="id", cell="marlin:pantheon")

    monkeypatch.setattr(ocr, "words", lambda *_a, **_k: ZERO_CARD_WORDS)
    zero = run_e2e.check_pantheon_greeter(args, png, "5-greeter")
    assert zero["ok"] is False
    assert zero["status"] == "unverified"
    assert zero["cards"] == 0
    assert zero["human-accounts"] == 0

    monkeypatch.setattr(ocr, "words", lambda *_a, **_k: ONE_CARD_WORDS)
    one = run_e2e.check_pantheon_greeter(args, png, "5-greeter")
    assert one["ok"] is False
    assert one["status"] == "fail"
    assert one["cards"] == 1
    assert one["human-accounts"] == 0


@pytest.mark.parametrize(
    ("switch_cards", "rollback_cards", "want_code", "bad_pictures"),
    [
        (ONE_CARD_WORDS, ONE_CARD_WORDS, 0, ()),
        (TWO_CARD_WORDS, ONE_CARD_WORDS, 1, ("7-switch",)),
        (ONE_CARD_WORDS, TWO_CARD_WORDS, 1, ("7-switch-rollback",)),
        (TWO_CARD_WORDS, TWO_CARD_WORDS, 1, ("7-switch", "7-switch-rollback")),
        (ZERO_CARD_WORDS, ONE_CARD_WORDS, 1, ("7-switch",)),
    ],
)
def test_stage_7_pantheon_checks_greeter_cards_and_evidence(
    monkeypatch, tmp_path, switch_cards, rollback_cards, want_code, bad_pictures
):
    guest, code, stages = _run_pantheon(
        monkeypatch,
        tmp_path,
        {"5-greeter": ONE_CARD_WORDS, "7-switch": switch_cards, "7-switch-rollback": rollback_cards},
        candidate=PantheonGuest.CANDIDATE,
    )
    stage7 = stages["switch-rollback"]
    assert code == want_code
    assert stage7["status"] == ("pass" if want_code == 0 else "fail")
    entries = stage7["greeter-cards"]
    assert [e["picture"] for e in entries] == ["7-switch", "7-switch-rollback"]
    assert guest.boot == 2
    assert len(guest.probes) == 3
    for entry, words in zip(entries, (switch_cards, rollback_cards)):
        want_count = 2 if words is TWO_CARD_WORDS else (0 if words is ZERO_CARD_WORDS else 1)
        assert entry["cards"] == want_count
        assert entry["human-accounts"] == 1
        assert entry["ok"] is (entry["picture"] not in bad_pictures)
    for bad in bad_pictures:
        assert bad in stage7["error"]
    assert all(
        e["evidence"]["passwd"] and e["evidence"]["accounts-service-users"] and e["evidence"]["lightdm-show-config"]
        for e in entries
    )


def test_stage_7_ocr_unavailable_is_unverified_and_runs_rollback(monkeypatch, tmp_path):
    guest, code, stages = _run_pantheon(
        monkeypatch,
        tmp_path,
        {"5-greeter": ONE_CARD_WORDS, "7-switch": ONE_CARD_WORDS, "7-switch-rollback": ONE_CARD_WORDS},
        candidate=PantheonGuest.CANDIDATE,
        ocr_available=False,
    )
    assert code == 3
    assert guest.boot == 2
    assert len(guest.probes) == 3
    assert stages["first-boot-setup"]["status"] == "unverified"
    stage7 = stages["switch-rollback"]
    assert stage7["status"] == "unverified"
    entries = stage7["greeter-cards"]
    assert [e["picture"] for e in entries] == ["7-switch", "7-switch-rollback"]
    assert all(e["cards"] is None and e["ok"] is False and e["status"] == "unverified" for e in entries)
    assert "7-switch" in stage7["error"] and "7-switch-rollback" in stage7["error"]


def test_stage_7_preserves_switch_card_error_when_rollback_screen_is_blank(monkeypatch, tmp_path):
    guest, code, stages = _run_pantheon(
        monkeypatch,
        tmp_path,
        {"5-greeter": ONE_CARD_WORDS, "7-switch": TWO_CARD_WORDS, "7-switch-rollback": ONE_CARD_WORDS},
        candidate=PantheonGuest.CANDIDATE,
        blank_shots={"7-switch-rollback"},
    )
    assert code == 1
    assert guest.boot == 2
    stage7 = stages["switch-rollback"]
    assert stage7["status"] == "fail"
    assert [e["picture"] for e in stage7["greeter-cards"]] == ["7-switch"]
    assert "7-switch" in stage7["error"]
    assert "7-switch-rollback" in stage7["error"]


def test_blank_greeter_picture_is_unverified_not_a_card_failure(monkeypatch, tmp_path):
    monkeypatch.setattr(run_e2e, "ssh_run", PantheonGuest({}).ssh_run)
    monkeypatch.setattr(ocr, "ocr_available", lambda: True)
    monkeypatch.setattr(ocr, "words", lambda *_a, **_k: ZERO_CARD_WORDS)
    png = _minimal_png(tmp_path / "5-greeter.png", 1280, 800)
    args = types.SimpleNamespace(ssh_port=2222, ssh_key="id", cell="marlin:pantheon")
    record = run_e2e.check_pantheon_greeter(args, png, "5-greeter", blank=True)
    assert record["status"] == "unverified"
    assert record["ok"] is False
    assert record["cards"] is None
    assert record["evidence"]["passwd"]


def test_stage_5_waits_for_a_greeter_that_is_still_painting(monkeypatch, tmp_path):
    _, _, stages = _run_pantheon(
        monkeypatch, tmp_path, {"5-greeter": ONE_CARD_WORDS}, blank_once={"5-greeter"}
    )
    stage5 = stages["first-boot-setup"]
    assert stage5["status"] == "pass"
    assert [c["cards"] for c in stage5["greeter-cards"]] == [1]


def test_stage_5_blank_greeter_is_not_a_failed_card_count(monkeypatch, tmp_path):
    _, _, stages = _run_pantheon(monkeypatch, tmp_path, {"5-greeter": ZERO_CARD_WORDS}, blank_shots={"5-greeter"})
    stage5 = stages["first-boot-setup"]
    assert stage5["status"] == "unverified"
    assert [c["status"] for c in stage5["greeter-cards"]] == ["unverified"]


@pytest.mark.parametrize(
    ("blank_once", "blank_always", "want_status", "want_cards"),
    [(True, False, "pass", 1), (False, True, "unverified", None)],
)
def test_installer_account_login_settles_the_pantheon_greeter_picture(
    monkeypatch, tmp_path, blank_once, blank_always, want_status, want_cards
):
    guest = PantheonGuest({})
    monkeypatch.setattr(run_e2e, "time", types.SimpleNamespace(**{**vars(time), "sleep": lambda _s: None}))
    monkeypatch.setattr(run_e2e, "ssh_run", guest.ssh_run)
    monkeypatch.setattr(run_e2e, "log_in_at_greeter", lambda *_a: None)
    monkeypatch.setattr(ocr, "ocr_available", lambda: True)
    monkeypatch.setattr(ocr, "words", lambda *_a, **_k: ONE_CARD_WORDS)
    greeter_pictures = []

    def is_blank(png):
        if Path(png).stem != "5-greeter":
            return False
        greeter_pictures.append(png)
        return blank_always or (blank_once and len(greeter_pictures) == 1)

    monkeypatch.setattr(run_e2e, "blank", is_blank)
    args = types.SimpleNamespace(ssh_port=2222, ssh_key="id", cell="marlin:pantheon")
    result = run_e2e.installer_account_login(
        args, lambda name: _minimal_png(tmp_path / f"{name}.png", 1280, 800), None, "proof"
    )
    assert result["status"] == want_status
    assert [c["cards"] for c in result["greeter-cards"]] == [want_cards]
    assert len(greeter_pictures) > 1


FAKE_BUSCTL = """#!/bin/sh
# busctl as AccountsService answers it with two objects for one account.
case "$1" in
call) echo 'ao 2 "/org/freedesktop/Accounts/User1000" "/org/freedesktop/Accounts/User1001"' ;;
get-property)
    case "$5" in
    UserName) echo 's "tester"' ;;
    Uid) echo 't 1000' ;;
    esac
    ;;
esac
"""


def test_probe_lists_name_and_uid_of_each_cached_user_object(tmp_path, monkeypatch):
    """Two AccountsService objects for one account must be visible in the evidence."""
    import subprocess

    fake = tmp_path / "busctl"
    fake.write_text(FAKE_BUSCTL)
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{__import__('os').environ['PATH']}")
    out = subprocess.run(
        ["bash", "-c", run_e2e.PANTHEON_GREETER_PROBE], capture_output=True, text=True, timeout=120, check=False
    ).stdout
    section = run_e2e.seed_facts(out)["accounts-service-cached-users"]
    objects = {line.split()[0]: line.split()[1:] for line in section.splitlines() if line.startswith("/")}
    assert objects == {
        "/org/freedesktop/Accounts/User1000": ["s", '"tester"', "t", "1000"],
        "/org/freedesktop/Accounts/User1001": ["s", '"tester"', "t", "1000"],
    }
