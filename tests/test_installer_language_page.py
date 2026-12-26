"""The installer e2e reads the COSMIC "Select a language" page (tunaOS#4517).

skipjack:cosmic (iso-builder run 43167831576) showed the page with an empty
list and a disabled Next. No VM here: the pictures are word lists, the guest is
the text of LANGUAGE_PROBE, and the probe itself runs with stub commands.
"""

import importlib.util
import json
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
E2E = ROOT / "scripts/installer-e2e"


def load(name):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, E2E / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


for _name in ("atspi_match", "qmp_input", "tree_dump", "stages", "proposed_hostname", "qemu_cmd"):
    load(_name)
ocr_fallback = load("ocr_fallback")
load("guest_checks")
load("stage_walkers")
evidence_checks = load("evidence_checks")
DriverError = load("driver").DriverError
load("qmp_client")
run_e2e = load("run_e2e")

NEXT = (900, 650)
FULL_LIST = ["C", "C.utf8", "POSIX", "de_DE.utf8", "en_US.UTF-8", "fr_FR.utf8"]


def line(y, text, x=400):
    return [(word, x + 90 * i, y, 80, 16) for i, word in enumerate(text.split())]


def language_words(*rows, title="Select a language"):
    # The clock of the panel above and the button row below are no rows.
    found = line(5, "Dec 23 08:43") + line(120, title) + line(170, "Type to search")
    for i, row in enumerate(rows):
        found += line(220 + 40 * i, row)
    return found + line(642, "Back Next", x=780)


def at(button):
    return run_e2e.click_at(*button, run_e2e.SCREEN_W, run_e2e.SCREEN_H)[0]


A11Y = line(120, "Accessibility") + line(200, "Screen reader") + line(642, "Next", x=880)
WIFI = line(120, "Get connected") + line(200, "No networks have been found") + line(642, "Back Next", x=780)
LANGUAGES = language_words("Deutsch (Deutschland)", "English (United States)", "Suomi (Suomi)", "Italiano (Italia)")
ONLY_LANG = language_words("English (United States)")


def guest(names=FULL_LIST, process="1200 /usr/bin/cosmic-initial-setup", markers="", rc=0):
    return "\n".join([
        "@@ locale-a", *names, "@@ locale-a-exit", str(rc), "@@ localectl-locales", str(len(names)),
        "@@ localectl-status", "System Locale: LANG=en_US.UTF-8", "@@ done-markers", markers,
        "@@ process", process, "@@ journal", "",
    ])


def measure(monkeypatch, pages, answer=None, hover=False, looks=None):
    """Run cosmic_language_page. PAGES are (words, button); a press turns the page.

    With HOVER, a button below the pointer has another shade: it is not found.
    LOOKS gives the words of each picture instead of those of the page."""
    seen = types.SimpleNamespace(at=0, presses=0, shots=[], pointer=None, pressed_at=[])

    class FakeQmp:
        def run(self, *commands):
            for command in commands:
                events = command["arguments"]["events"]
                if events[0]["type"] == "abs":
                    seen.pointer = command
                elif events[0]["data"]["down"]:
                    seen.presses += 1
                    seen.pressed_at.append(seen.pointer)
                    seen.at = min(seen.at + 1, len(pages) - 1)

    def accent_button(*_a):
        button = pages[seen.at][1]
        return None if hover and button and seen.pointer == at(button) else button

    def shot(name):
        seen.shots.append(name)
        return name

    def root(_command, timeout=120):
        if isinstance(answer, Exception):
            raise answer
        return 0, guest() if answer is None else answer

    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)
    monkeypatch.setattr(ocr_fallback, "ocr_available", lambda: True)
    monkeypatch.setattr(ocr_fallback, "words", lambda _png: pages[seen.at][0] if looks is None else next(looks, []))
    monkeypatch.setattr(ocr_fallback, "raw_rgb", lambda _png: b"")
    monkeypatch.setattr(ocr_fallback, "accent_button", accent_button)
    return run_e2e.cosmic_language_page(shot, FakeQmp(), root), seen


def test_a_walk_from_the_accessibility_page_reads_the_list_and_stops_there(monkeypatch):
    record, seen = measure(monkeypatch, [(A11Y, NEXT), (LANGUAGES, NEXT), ([], None)])
    assert (record["status"], record["rows"], record["next-enabled"]) == ("pass", 4, True)
    assert (record["utf8-locales"], record["lang"]) == (4, "en_US.UTF-8")
    assert seen.presses == 1 and seen.shots[-1] == "6-language-page"


def test_the_pointer_leaves_the_button_so_that_the_next_page_shows_it(monkeypatch):
    # Image-installer run 51401423203: the walk stopped on the Wi-Fi page.
    record, seen = measure(monkeypatch, [(A11Y, NEXT), (WIFI, NEXT), (LANGUAGES, NEXT)], hover=True)
    assert (record["status"], record["rows"], record["next-enabled"]) == ("pass", 4, True)
    assert (record["presses"], record["remembered-presses"]) == (2, 0)
    assert seen.presses == 2 and seen.pointer != at(NEXT)


def test_a_button_that_stays_lost_is_pressed_where_it_was(monkeypatch, capsys):
    record, seen = measure(monkeypatch, [(A11Y, NEXT), (WIFI, None), (LANGUAGES, NEXT)])
    assert record["status"] == "pass"
    assert (record["presses"], record["remembered-presses"]) == (2, 1)
    assert seen.pressed_at == [at(NEXT), at(NEXT)]
    # One look is not enough: the page may still be turning.
    assert [n for n in seen.shots if n.startswith("6-setup-")] == [f"6-setup-{i:02d}" for i in range(4)]
    looks = [text for text in capsys.readouterr().err.splitlines() if "get connected" in text]
    assert len(looks) == 2 and all("None" in text for text in looks) and looks[0] != looks[1]


def test_a_lost_button_never_gets_more_presses_than_the_limit(monkeypatch):
    record, seen = measure(monkeypatch, [(A11Y, NEXT)] + [(WIFI, None)] * 9)
    assert record["status"] == "unverified"
    assert seen.presses <= run_e2e.LANGUAGE_PAGE_PRESSES


@pytest.mark.parametrize("words", [
    [], line(120, "~~ |"),
    language_words("English", "Suomi", "Deutsch", title="5e1ect language"),
])
def test_a_remembered_button_is_not_pressed_on_a_blank_or_language_page(monkeypatch, words):
    record, seen = measure(monkeypatch, [(A11Y, NEXT), (words, None), (LANGUAGES, NEXT)])
    assert record["status"] == "unverified" and record["remembered-presses"] == 0
    assert seen.presses == 1


def test_a_page_seen_once_between_others_is_not_pressed(monkeypatch):
    other = line(120, "Something else entirely here")
    looks = iter([A11Y, WIFI, [], WIFI, other, WIFI, []])
    record, seen = measure(monkeypatch, [(A11Y, NEXT), (WIFI, None)], looks=looks)
    assert record["status"] == "unverified" and seen.presses == 1


def test_a_disabled_next_after_a_remembered_press_is_not_enabled(monkeypatch):
    record, seen = measure(monkeypatch, [(A11Y, NEXT), (WIFI, None), (ONLY_LANG, None)])
    assert (record["status"], record["rows"], record["next-enabled"]) == ("fail", 1, False)
    assert record["remembered-presses"] == 1 and seen.presses == 2


@pytest.mark.parametrize("words,rows", [(ONLY_LANG, 1), (language_words(), 0)])
def test_a_page_without_a_list_fails(monkeypatch, words, rows):
    record, seen = measure(monkeypatch, [(words, None)])
    assert (record["status"], record["rows"], record["next-enabled"]) == ("fail", rows, False)
    assert seen.presses == 0


def test_a_page_without_a_button_row_is_not_judged(monkeypatch):
    words = [w for w in LANGUAGES if w[0] not in ("Back", "Next")]
    assert measure(monkeypatch, [(words, None)])[0]["status"] == "unverified"


def test_an_accent_block_in_the_list_is_not_its_end():
    page = ocr_fallback.language_page(LANGUAGES, (600, 230))
    assert (page["rows"], page["next-enabled"]) == (4, False)


def test_a_language_page_with_an_unread_title_is_not_left(monkeypatch):
    words = language_words("English", "Suomi", "Deutsch", title="5e1ect language")
    record, seen = measure(monkeypatch, [(words, NEXT)])
    assert record["status"] == "unverified" and seen.presses == 0


@pytest.mark.parametrize("names", [["C", "C.utf8", "POSIX"], ["C", "C.UTF-8", "POSIX"], ["C", "POSIX"]])
def test_a_base_without_locales_fails_even_when_the_app_does_not_run(monkeypatch, names):
    record, seen = measure(monkeypatch, [([], None)], guest(names, process=""))
    assert record["status"] == "fail" and seen.shots == []


@pytest.mark.parametrize("answer", [
    subprocess.TimeoutExpired("ssh", 120), OSError("no ssh"), "no answer", "",
    guest(process=""), guest(process="", markers="cosmic-initial-setup-done"),
    guest(names=[], process="", rc=127), guest(names=["C"], process="", rc=124),
])
def test_no_measurement_is_unverified_with_a_reason(monkeypatch, answer):
    record, seen = measure(monkeypatch, [([], None)], answer)
    assert record["status"] == "unverified" and record["reason"]
    assert seen.presses == 0


@pytest.mark.parametrize("page,presses", [((A11Y, NEXT), 4), ((A11Y, None), 0)])
def test_a_walk_that_never_arrives_is_unverified(monkeypatch, page, presses):
    record, seen = measure(monkeypatch, [page])
    assert record["status"] == "unverified" and seen.presses == presses


def test_no_ocr_and_a_broken_screen_are_unverified(monkeypatch):
    monkeypatch.setattr(ocr_fallback, "ocr_available", lambda: False)
    root = lambda _command: (0, guest())
    assert run_e2e.cosmic_language_page(lambda _n: None, None, root)["status"] == "unverified"

    def broken(_name):
        raise DriverError("QMP connection closed")

    monkeypatch.setattr(ocr_fallback, "ocr_available", lambda: True)
    record = run_e2e.cosmic_language_page(broken, None, root)
    # The guest facts outlive the failed walk.
    assert (record["status"], record["utf8-locales"]) == ("unverified", 4)


def test_the_probe_reads_the_guest(monkeypatch, tmp_path):
    """The real shell text, with a Latin-1 alias that glibc prints in locale -a."""
    stubs = {
        "getent": f"echo 'tester:x:1000:1000::{tmp_path}:/bin/bash'",
        "locale": r"printf 'C\nC.utf8\nPOSIX\nfran\347ais\nen_US.UTF-8\nde_DE.utf8\n'",
        "localectl": '[ "$1" = status ] && echo "System Locale: LANG=de_DE.UTF-8" || printf "a\\nb\\n"',
        "pgrep": "echo '7 cosmic-initial-setup'",
        "journalctl": "echo other; echo 'cosmic-initial-setup[7]: hello'",
    }
    for name, body in stubs.items():
        (tmp_path / name).write_text(f"#!/bin/bash\n{body}\n")
        (tmp_path / name).chmod(0o755)
    (tmp_path / ".config").mkdir()
    (tmp_path / ".config/gnome-initial-setup-done").touch()
    out = subprocess.run(
        ["bash", "-c", run_e2e.LANGUAGE_PROBE], capture_output=True, text=True, check=True,
        env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"},
    ).stdout
    record = run_e2e.language_verdict(out, {"title": False})
    assert (record["utf8-locales"], record["localectl-locales"], record["lang"]) == (3, 2, "de_DE.UTF-8")
    assert record["done-markers"] == ["gnome-initial-setup-done"]
    assert record["process"] == "7 cosmic-initial-setup"
    assert record["journal"] == "cosmic-initial-setup[7]: hello"


def run_lane(monkeypatch, tmp_path, flavor, status, processes="cosmic-panel", candidate=None, verdict=(True, {})):
    """The real _run_stages with stage 6 of a FLAVOR session; its calls and its record."""
    calls = []
    session = " 8 1000 tester seat0 2141 user tty2 no -\n"

    def ssh_run(_port, _key, command, **_k):
        if command == "bootc status --format=json":
            return 0, "{}"
        if command.startswith("ps -u"):
            return 0, processes
        return 0, session if "loginctl" in command else ""

    def pages(_args, _shot, _qmp, stage_results, *_a):
        stage_results.append({"id": "installer-pages", "status": "pass"})
        return 0

    def language(*_a):
        calls.append("language")
        return {"status": status, "reason": "the reason", "rows": 4, "utf8-locales": 300}

    def switch(*_a, **_k):
        calls.append("switch")
        raise DriverError("the test ends here")

    ok = {"id": "first-boot-setup", "status": "pass"}
    for name, value in {
        "Qmp": lambda _sock: types.SimpleNamespace(screendump=lambda _p: None),
        "ssh_run": ssh_run,
        "to_png": lambda *_a: tmp_path / "x.png",
        "blank": lambda _p: False,
        "middle_stages_ocr": pages,
        "wait_installed_system": lambda *_a, **_k: (True, "proof"),
        "installer_made_account": lambda *_a: True,
        "installer_account_login": lambda *_a: dict(ok),
        "bootc_digest": lambda _t: "sha256:1",
        "recovery_key_opens_the_disk": lambda _a: True,
        "picture_verdict": lambda *_a: verdict,
        "watched_bootc_switch": switch,
        "cosmic_language_page": language,
    }.items():
        monkeypatch.setattr(run_e2e, name, value)
    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)
    monkeypatch.setitem(run_e2e.RUN_META, "cell", f"skipjack:{flavor}")
    if candidate:
        monkeypatch.setattr(run_e2e.json, "loads", lambda _t: {"spec": {"image": {"image": "ghcr.io/x/y:z"}}})
    args = types.SimpleNamespace(
        work=str(tmp_path), cell=f"skipjack:{flavor}", ssh_port=1, ssh_key="k", virgl=False, tpm=False,
        no_atspi=True, filesystem="btrfs", baseline=None, candidate=candidate, secure_boot=False,
    )
    code = run_e2e.run_stages(args, "usb", tmp_path, tmp_path, lambda: None)
    monkeypatch.undo()
    record = json.loads((tmp_path / "usb-stages.json").read_text())
    stage = next(s for s in record["stages"] if s["id"] == "desktop-status")
    return calls, stage, code, record


@pytest.mark.parametrize("flavor", ["cosmic", "cosmic-hwe", "cosmic-nvidia"])
def test_only_a_fail_changes_stage_6(monkeypatch, tmp_path, flavor):
    codes = {}
    for status, want in (("pass", "pass"), ("unverified", "pass"), ("fail", "fail")):
        calls, stage, codes[status], record = run_lane(monkeypatch, tmp_path, flavor, status)
        assert calls == ["language"]
        assert (stage["status"], stage["language-page"]["status"]) == (want, status)
        assert ("the reason" in stage.get("error", "")) == (status == "fail")
        assert any("the reason" in w for w in record["warnings"]) == (status == "unverified")
    assert codes["unverified"] == codes["pass"]


def test_stage_7_still_runs_after_a_failed_language_page(monkeypatch, tmp_path):
    calls, stage, _, _ = run_lane(monkeypatch, tmp_path, "cosmic", "fail", candidate="sha256:2")
    assert calls == ["language", "switch"] and stage["status"] == "fail"


@pytest.mark.parametrize("flavor,processes", [
    ("gnome", ""), ("kde", ""), ("niri", ""), ("xfce", "xfce4-panel"), ("cosmic", "cosmic-comp"),
])
def test_other_flavors_and_a_session_without_its_shell_are_not_asked(monkeypatch, tmp_path, flavor, processes):
    calls, stage, _, _ = run_lane(monkeypatch, tmp_path, flavor, "fail", processes)
    assert calls == [] and "language-page" not in stage


def test_a_pass_shows_its_counts_in_the_job_log(capsys):
    stage = {"id": "desktop-status", "status": "pass",
             "language-page": {"status": "pass", "rows": 9, "utf8-locales": 347}}
    judged = evidence_checks.judge("skipjack:cosmic", [stage], known=[])
    assert judged["warnings"] == []
    evidence_checks.report("skipjack:cosmic", "usb", judged)
    lines = capsys.readouterr().out.splitlines()
    assert [text.startswith("::notice") for text in lines] == [False, True]
    assert all("9" in text and "347" in text for text in lines)


def test_the_verdict_block_names_the_language_page_of_each_lane(tmp_path):
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    for boot, extra in (("usb", {"language-page": {"status": "unverified", "reason": "why"}}), ("cdrom", {})):
        stage = {"id": "desktop-status", "status": "pass", **extra}
        (evidence / f"{boot}-stages.json").write_text(json.dumps({"stages": [stage]}))
    out = subprocess.run(
        [sys.executable, "-I", str(E2E / "failed_lane_log.py"), "--verdicts-only", str(tmp_path)],
        capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    found = [text for text in out if "language-page" in text]
    assert len(found) == 1 and found[0].startswith("usb-stages") and "unverified" in found[0]


def test_the_desktop_picture_follows_the_language_walk_and_changes_no_status(monkeypatch, tmp_path):
    taken = []
    monkeypatch.setattr(run_e2e, "first_run_picture", lambda *_a: taken.append("desktop") or {"note": "x"})
    calls, stage, _, _ = run_lane(monkeypatch, tmp_path, "cosmic", "pass", candidate="sha256:2")
    assert (stage["status"], stage["first-run-windows"]) == ("pass", {"note": "x"})
    assert taken == ["desktop"] and calls == ["language", "switch"]


def test_a_missing_cosmic_panel_fails_stage_6_by_name(monkeypatch, tmp_path):
    verdict = (False, {"cosmic-panel-on-screen": False})
    calls, stage, _, _ = run_lane(monkeypatch, tmp_path, "cosmic", "pass", verdict=verdict)
    assert stage["status"] == "fail" and calls == []
    assert stage["error"] == "the picture is no desktop: the COSMIC panel is not on the screen"
    assert "shell-diagnostics" in stage
