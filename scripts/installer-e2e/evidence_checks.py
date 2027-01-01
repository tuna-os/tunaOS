#!/usr/bin/env python3
"""Judge what a lane already recorded about the installed system (tunaOS#5982).

Run 50838111534 was green on cells with failed units, with a language that the
install lost, and with a window over the installer. The stage records held all
of it and nothing read them. These checks read the records and return
warnings. They change no stage status and no exit code.

Usage: evidence_checks.py CELL STAGES.json [...]   judge the records of a run again
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import sys
import tomllib
from pathlib import Path

KNOWN_FAILED_UNITS = Path(__file__).resolve().parent / "known_failed_units.toml"

# "● foo.service loaded failed failed Description". The bullet depends on the
# locale, and the record holds the output of other commands around these lines.
FAILED_UNIT_RE = re.compile(
    r"^(?:\S\s+)?(\S+\.(?:service|socket|target|mount|automount|swap|timer|path|slice|scope|device))"
    r"\s+\S+\s+failed\s+\S+",
    re.MULTILINE,
)
LOCALE_RE = re.compile(r"^\s*System Locale:.*?\bLANG=(\S+)", re.MULTILINE)
KEYBOARD_FIELDS = ("VC Keymap", "X11 Layout")
# What localectl prints, and fishermand can write, for a keymap that is not set.
NO_VALUE = ("(unset)", "n/a", "none")


def load_known(path=KNOWN_FAILED_UNITS):
    return tomllib.loads(Path(path).read_text())["known"]


def failed_units(text):
    """The units that `systemctl --failed --no-legend` names in TEXT."""
    return list(dict.fromkeys(FAILED_UNIT_RE.findall(text or "")))


def judge_failed_units(text, cell, known):
    """(units with no issue, {unit: issue}) of the failed units in TEXT."""
    new, tracked = [], {}
    for unit in failed_units(text):
        issue = next(
            (
                k["issue"] for k in known
                if any(fnmatch.fnmatchcase(unit, p) for p in k["units"])
                and any(fnmatch.fnmatchcase(cell, p) for p in k["cells"])
            ),
            None,
        )
        if issue is None:
            new.append(unit)
        else:
            tracked[unit] = issue
    return new, tracked


def system_locale(text):
    """LANG of `localectl status` in TEXT, or None."""
    match = LOCALE_RE.search(text or "")
    return match.group(1) if match else None


def lost_locale(live, installed, chosen=None):
    """A warning when the installed system has another language than the live session.

    CHOSEN is the locale the test picked on the installer's page: the two may
    then differ. A record with no answer is no evidence, so it gives None.
    """
    if chosen:
        return None
    want, got = system_locale(live), system_locale(installed)
    if not want or not got or want == got:
        return None
    return f"the live session has LANG={want}, the installed system has LANG={got}"


def locale_values(text):
    """LANG, VC Keymap and X11 Layout of `localectl status` in TEXT, or None.

    None means TEXT has no answer of localectl. A field with no line is "none".
    """
    lang = system_locale(text)
    values = {"LANG": lang or "none"}
    answered = lang is not None
    for name in KEYBOARD_FIELDS:
        match = re.search(rf"^\s*{name}:[ \t]*(\S.*?)[ \t]*$", text or "", re.MULTILINE)
        values[name] = match.group(1) if match else "none"
        answered = answered or match is not None
    return values if answered else None


def lost_keyboard(live, installed, chosen=None):
    """A warning when the installed system lost the keymap of the live session.

    LIVE and INSTALLED are locale_values() results. A live session with no
    keymap has none to carry over. CHOSEN is a keyboard the test picked.
    """
    if chosen:
        return None
    lost = [n for n in KEYBOARD_FIELDS if live[n] not in NO_VALUE and installed[n] != live[n]]
    if not lost:
        return None
    return "; ".join(
        f"the live session has {n}={live[n]}, the installed system has {n}={installed[n]}" for n in lost
    )


def live_locale(live):
    """The record of the live session that holds an answer of localectl."""
    # The record at the end has no answer when a page took the session's
    # shell down (the niri cells of run 50838111534).
    at_end = live.get("locale-at-end")
    return at_end if locale_values(at_end) else live.get("locale-at-start")


def _settings(text):
    """{name: value} of the `name=value` lines of TEXT, without quotes."""
    return {
        name: value.strip().strip("\"'")
        for name, _, value in (line.partition("=") for line in text.splitlines() if "=" in line)
    }


def _section(text, title):
    """The lines below `--- TITLE` in a LOCALE_STATE record."""
    match = re.search(rf"^--- {re.escape(title)}.*\n((?:(?!--- ).*\n?)*)", text or "", re.MULTILINE)
    return match.group(1) if match else ""


def unlock_keymap_fault(live, installed, chosen=None):
    """Why the disk unlock prompt does not get the chosen layout, or None.

    LIVE and INSTALLED are LOCALE_STATE records. CHOSEN is a keyboard the test
    picked; else the layout of the live session is the one the install carries.
    None too when there is nothing to carry: no layout, or "us", which the
    prompt has with no setting (tunaOS#5090).
    """
    values = locale_values(live) or {}
    keymap = values.get("VC Keymap", "none")
    # An XKB layout can have another name on the console (gb is uk there).
    by_layout = bool(chosen) or keymap in NO_VALUE
    want = chosen or (values.get("X11 Layout", "none").split(",")[0] if by_layout else keymap)
    if want in (*NO_VALUE, "us"):
        return None
    conf = _settings(_section(installed, "/etc/vconsole.conf"))
    got = conf.get("KEYMAP")
    if not got or (got != want and not (by_layout and conf.get("XKBLAYOUT", "").split(",")[0] == want)):
        return (
            f"the installer chose the keyboard {want}, the installed vconsole.conf "
            f"has KEYMAP={got or 'none'}"
        )
    cmdline = _settings(_section(installed, "cmdline"))
    argument = cmdline.get("rd.vconsole.keymap") or cmdline.get("vconsole.keymap")
    for image in _section(installed, "initramfs keymap").split("@@ initramfs ")[1:]:
        own, _, files = image.partition("@@ vconsole.conf\n")[2].partition("@@ keymap files\n")
        # The kernel argument wins over the file in the initramfs.
        selected = argument or _settings(own).get("KEYMAP")
        if selected == got and any(name.startswith(f"{got}.map") for name in files.split()):
            return None
    return (
        f"the disk unlock prompt does not get the keyboard {got}: no initramfs holds "
        "its keymap file and selects it (kernel argument or vconsole.conf)"
    )


def apply_unlock_keymap(result, live, tpm):
    """Fail RESULT, the desktop-status record, on an unlock_keymap_fault().

    LIVE is the live-boot record. With a TPM the disk opens with no prompt.
    """
    if tpm:
        return
    fault = unlock_keymap_fault(
        live_locale(live), result.get("installed-system"), live.get("keyboard-chosen")
    )
    if fault:
        result["status"] = "fail"
        result["error"] = "; ".join(filter(None, [result.get("error"), fault]))


def covering_windows(windows, app):
    """The windows of `niri msg --json windows` that are not the installer's.

    The live session starts the installer and nothing else, so each other
    window is one that the user has to close first (tunaOS#5975). The
    installer has its own app id (installer-medium/frontends/niri/live-setup);
    a window titled "<Image name> Installer" is the installer too.
    """
    try:
        found = json.loads(windows)
    except (TypeError, ValueError):
        return []
    if not isinstance(found, list):
        return []
    others = []
    for window in found:
        if not isinstance(window, dict):
            continue
        title = window.get("title") or ""
        app_id = window.get("app_id") or ""
        if app_id == app or title.endswith(" Installer"):
            continue
        others.append(f"{title!r} ({app_id or 'no app id'})")
    return others


def unfocused_installer(windows):
    """A warning when no window of the installer has the focus.

    WINDOWS is the AT-SPI record of the live session before the first page.
    Another window in front takes the focus, and the toolkit then drops the
    "active" state. An empty record is no evidence.
    """
    if not windows or any("active" in w.get("states", []) for w in windows):
        return None
    names = ", ".join(repr(w.get("name") or "") for w in windows)
    return f"no window of the installer has the focus: {names}"


def judge(cell, stages, known=None):
    """{"warnings": [...], "known": [...], "notices": [...]} for the stage records of one lane."""
    known = load_known() if known is None else known
    by_id = {s.get("id"): s for s in stages}
    live = by_id.get("live-boot", {})
    installed = by_id.get("desktop-status", {})
    warnings, tracked, notices = [], [], []

    others = covering_windows(live.get("windows"), live.get("app"))
    if others:
        warnings.append("live-boot: another window is open with the installer: " + ", ".join(others))
    unfocused = unfocused_installer(live.get("installer-windows"))
    if unfocused:
        warnings.append(f"live-boot: {unfocused}")

    new, issues = judge_failed_units(installed.get("guest"), cell, known)
    if new:
        warnings.append("desktop-status: failed units with no issue: " + ", ".join(new))
    tracked += [f"desktop-status: failed unit {unit} (#{issue})" for unit, issue in issues.items()]

    seen = live_locale(live)
    lost = lost_locale(seen, installed.get("installed-system"), live.get("locale-chosen"))
    if lost:
        warnings.append(f"desktop-status: {lost}")
    before, after = locale_values(seen), locale_values(installed.get("installed-system"))
    if before and after:
        notices.append(
            "desktop-status: "
            + "; ".join(
                f"{system} " + ", ".join(f"{name}={value}" for name, value in values.items())
                for system, values in (("live", before), ("installed", after))
            )
        )
        lost = lost_keyboard(before, after, live.get("keyboard-chosen"))
        if lost:
            warnings.append(f"desktop-status: {lost}")

    # The COSMIC cells only (tunaOS#4517). A `fail` fails the stage itself.
    language = installed.get("language-page") or {}
    if language.get("status") == "unverified":
        reason = " ".join(str(language.get("reason")).split())
        warnings.append(f"desktop-status: the language page is unverified: {reason}")
    elif language.get("status") == "pass":
        notices.append(
            f"desktop-status: the language page shows {language.get('rows')} rows, "
            f"locale -a lists {language.get('utf8-locales')} UTF-8 locales"
        )

    if (installed.get("visual-receipt") or {}).get("disk-passphrase-asked"):
        warnings.append(
            "desktop-status: on the restart for the greeter picture, a TPM lane "
            "asked for the disk passphrase"
        )
    if by_id.get("switch-rollback", {}).get("disk-passphrase-asked"):
        warnings.append(
            "switch-rollback: the TPM opened the disk on the first boot, "
            "and after the switch the system asked for the passphrase"
        )
    return {"warnings": warnings, "known": tracked, "notices": notices}


def report(cell, boot, result):
    """Print the result: annotations in the job log, a list in the run summary."""
    for text in result["notices"]:
        print(f"measured: {cell} {boot}: {text}")
        print(f"::notice title={cell} {boot}::{text}")
    if not result["warnings"] and not result["known"]:
        return
    for text in result["warnings"]:
        print(f"::warning title={cell} {boot}::{text}")
    for text in result["known"]:
        print(f"known: {cell} {boot}: {text}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if not summary:
        return
    lines = [f"### {cell} {boot}: defects that no stage fails on", ""]
    lines += [f"- :warning: {text}" for text in result["warnings"]]
    lines += [f"- known: {text}" for text in result["known"]]
    with open(summary, "a") as fh:
        fh.write("\n".join(lines) + "\n\n")


def main(argv):
    if len(argv) < 3:
        print(__doc__, file=sys.stderr)
        return 2
    for path in argv[2:]:
        lane = json.loads(Path(path).read_text())
        report(argv[1], lane.get("boot", "?"), judge(argv[1], lane.get("stages", [])))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
