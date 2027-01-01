"""Installer, first-boot and greeter walkers (AT-SPI, OCR and GIS) for the e2e run.

Split out of run_e2e.py (tunaOS#5052); the function bodies are unchanged.
Imports from guest_checks, never from run_e2e, which re-exports every name.
"""

from __future__ import annotations

import difflib
import re
import shlex
import subprocess
import sys
import time

import evidence_checks
import ocr_fallback
from atspi_match import PRESS_ROLES, qualify
from driver import DriverError
from guest_checks import (
    AS_USER,
    E2E_PASSWORD,
    E2E_USER,
    PAGE_TIMEOUT,
    SCREEN_H,
    SCREEN_W,
    greeter_word,
    seed_facts,
    ssh_base,
)
from qmp_input import abs_move, click_at
from tree_dump import GUEST_PYTHON_ENV

# The app always adds the current LANG as a row, so one row proves no list.
MIN_LANGUAGE_ROWS = 3


# The pages before it are accessibility and, with a Wi-Fi device, Wi-Fi.
LANGUAGE_PAGE_PRESSES = 4


LANGUAGE_PAGE_LOOKS = 12


# The left edge at mid height: no panel, no dock and no setup window is there.
POINTER_REST = (0, SCREEN_H // 2)


# `locale -a` prints alias names in Latin-1, which ssh_run cannot decode: only
# ASCII goes through.
LANGUAGE_PROBE = (
    f"home=$(getent passwd {E2E_USER} | cut -d: -f6); "
    "names=$(timeout 20 locale -a 2>/dev/null); rc=$?; "
    "echo '@@ locale-a'; printf '%s\\n' \"$names\" | LC_ALL=C tr -cd '\\n\\040-\\176'; "
    "echo '@@ locale-a-exit'; echo \"$rc\"; "
    "echo '@@ localectl-locales'; timeout 20 localectl list-locales --no-pager 2>/dev/null | grep -c .; "
    "echo '@@ localectl-status'; timeout 20 localectl status 2>&1; "
    "echo '@@ done-markers'; for name in cosmic gnome; do "
    '[ -e "$home/.config/$name-initial-setup-done" ] && echo "$name-initial-setup-done"; done; '
    f"echo '@@ process'; pgrep -u {E2E_USER} -af cosmic-initial-setup; "
    "echo '@@ journal'; timeout 20 journalctl -b --no-pager -o short-monotonic 2>&1 "
    "| grep -F cosmic-initial-setup | tail -n 40; true"
)


def language_verdict(guest, page):
    """The `language-page` record from the LANGUAGE_PROBE text and the OCR facts.

    `page` is an ocr_fallback.language_page result, with `error` when the walk
    did not reach the page. A base without locales fails first: rows that OCR
    saw there are no list of languages."""
    facts = seed_facts(guest)
    names = [n.lower().replace(".utf-8", ".utf8") for n in facts.get("locale-a", "").split()]
    utf8 = [n for n in names if ".utf8" in n]
    answered = bool(names) and facts.get("locale-a-exit") == "0"
    count = facts.get("localectl-locales", "")
    record = {
        "utf8-locales": len(utf8) if answered else None,
        "localectl-locales": int(count) if count.isdigit() else None,
        "lang": evidence_checks.system_locale(facts.get("localectl-status")),
        "done-markers": facts.get("done-markers", "").split(),
        "process": facts.get("process", ""),
        "journal": facts.get("journal", ""),
        **page,
    }
    rows = page.get("rows")
    if answered and not any(n != "c.utf8" for n in utf8):
        status, reason = "fail", "locale -a lists no UTF-8 locale other than C.utf8"
    elif page.get("title") and rows is not None:
        status = "pass" if rows >= MIN_LANGUAGE_ROWS else "fail"
        reason = f"the page lists {rows} rows, {MIN_LANGUAGE_ROWS} or more prove a list"
    elif page.get("title"):
        status, reason = "unverified", "the page shows, but OCR found no button row below the list"
    elif "process" not in facts:
        status, reason = "unverified", page.get("error") or "the guest gave no answer to the probe"
    elif record["process"]:
        status, reason = "unverified", page.get("error") or "the walk did not reach the page"
    elif record["done-markers"]:
        status, reason = "unverified", f"the app does not run: {', '.join(record['done-markers'])} exists"
    else:
        status, reason = "unverified", "cosmic-initial-setup does not run"
    return {"status": status, "reason": reason, **record}


def same_page(text, other):
    """True when two OCR reads are of one page; the clock and noise may differ."""
    return difflib.SequenceMatcher(None, text, other, autojunk=False).ratio() >= 0.8


def walk_to_language_page(shot, qmp):
    """Press forward until the language page shows, and read it; never past it.

    Run 51401423203 lost the button after one press, on the Wi-Fi page: accent_button
    may not know the shade of a button below the pointer. So the pointer leaves the
    button after a press. A button that stays lost is pressed where it was last, on a
    readable page that showed twice in a row without one."""
    if not ocr_fallback.ocr_available():
        return {"title": False, "error": "no OCR on this host"}

    def look(name):
        png = shot(name)
        if png is None:
            return "", None, {"title": False}
        found = ocr_fallback.words(png)
        button = ocr_fallback.accent_button(ocr_fallback.raw_rgb(png), SCREEN_W, SCREEN_H)
        return ocr_fallback.page_text(found), button, ocr_fallback.language_page(found, button)

    presses = remembered = 0
    last_button = lost_text = None
    for step in range(LANGUAGE_PAGE_LOOKS):
        text, button, page = look(f"6-setup-{step:02d}")
        # A page that names a language may be the one whose title OCR missed:
        # a press there would leave it.
        may_press = not page["title"] and "language" not in text
        target = button if may_press else None
        if button is not None:
            last_button, lost_text = button, None
        elif not may_press or not ocr_fallback.readable(text):
            lost_text = None
        elif lost_text is not None and same_page(text, lost_text):
            target = last_button
        else:
            lost_text = text
        if presses == LANGUAGE_PAGE_PRESSES:
            target = None
        from_memory = target is not None and button is None
        print(
            f"language walk: look {step} button {button} remembered-press {from_memory} page {text[:80]!r}",
            file=sys.stderr,
        )
        if page["title"] or (button is not None and may_press and target is None):
            break
        if target is not None:
            presses += 1
            remembered += from_memory
            lost_text = None
            qmp.run(*click_at(*target, SCREEN_W, SCREEN_H))
            # A toolkit may handle the click and a move in one batch, with the
            # last pointer position: the button must see the release first.
            time.sleep(1)
            qmp.run(abs_move(*POINTER_REST, SCREEN_W, SCREEN_H))
        time.sleep(5)
    counts = {"presses": presses, "remembered-presses": remembered}
    if not page["title"]:
        error = f"the language page did not show after {presses} presses; last page: {text[:200] or 'no text'}"
        return {"title": False, **counts, "error": error}
    # The list may still load, so a short one is read again.
    for _ in range(3):
        _, _, again = look("6-language-page")
        if again["title"] and (again["rows"] or 0) >= (page["rows"] or 0):
            page = again
        if (page["rows"] or 0) >= MIN_LANGUAGE_ROWS:
            break
        time.sleep(5)
    return {**page, **counts}


def cosmic_language_page(shot, qmp, root):
    """The `language-page` record of a COSMIC session; never raises."""
    guest, page = "", {"title": False}
    try:
        _, guest = root(LANGUAGE_PROBE)
        if seed_facts(guest).get("process"):
            page = walk_to_language_page(shot, qmp)
    except (DriverError, OSError, subprocess.SubprocessError, ValueError, IndexError) as exc:
        page = {"title": False, "error": f"{type(exc).__name__}: {exc}"[:300]}
    return language_verdict(guest, page)


def add_language_page(result, language):
    """Put the record in the stage 6 result. Only a `fail` changes the stage."""
    result["language-page"] = language
    if language["status"] == "fail":
        result["status"] = "fail"
        error = f"the COSMIC language page: {language['reason']}"
        result["error"] = f"{result['error']}; {error}" if result.get("error") else error


APP_FALLBACKS = ("setup", "installer")


# "Install Now" is the choice on the try-or-install page of gnome-setup: the
# walk of run 45599811536 passed the language and keyboard pages and then
# found no button it knew there ("Try Albacore", "Install Now", "Back").
WALK_NAMES = (
    "Next",
    "Continue",
    "Install Now",
    "Install",
    "Install to Disk",
    "Accept",
    "Agree",
    "Start",
)


def resolve_app(dump, app, attempts=30, pause=5.0):
    """The app substring that has an AT-SPI tree: the stamp's id, then fallbacks."""
    candidates = [app, app.rsplit(".", 1)[-1], *APP_FALLBACKS]
    for _ in range(attempts):
        for candidate in candidates:
            if dump(candidate):
                return candidate
        time.sleep(pause)
    raise_from = ", ".join(repr(c) for c in candidates)
    print(f"atspi: no application tree for any of {raise_from}", file=sys.stderr)
    return app


def installer_windows(dump, app, tries=5, pause=2.0):
    """The windows of the installer with their states, before any page; never raises.

    A window that maps late has no "active" state yet, so the read repeats
    until one window has it. The children of the application are its windows
    in each toolkit; their role names differ.
    """
    windows = []
    for attempt in range(tries):
        if attempt:
            time.sleep(pause)
        try:
            nodes = dump(app)
        except DriverError as exc:
            # The walk that follows meets the same silent guest and reports it.
            print(f"installer windows: {exc}", file=sys.stderr)
            break
        found = [
            {"name": n.get("name", ""), "role": n["role"], "states": n["states"]}
            for n in nodes if n["path"].count(".") == 1
        ]
        windows = found or windows
        if any("active" in w["states"] for w in found):
            break
    return windows


def walk_to_disk(driver, app, shot, max_pages=12, timeout=PAGE_TIMEOUT, act=None, need_account=False):
    """Click the primary action of each page until the disk page shows.

    With act given, empty sensitive entries get the e2e account first:
    Snapper GNOME shows the user page here (tunaOS#5661) and its Next stays
    off until the entries hold values. Pages without entries walk as before.

    need_account: the disk page is an error until a username and a password
    were typed. gnome-setup skips a page name that it does not know, and the
    walk then passed with no account made (run 51308820651).
    """
    from atspi_match import Page, is_sensitive, is_showing

    deadline = time.monotonic() + timeout
    clicks = 0
    filled = {}
    typed = set()
    while time.monotonic() < deadline:
        page = driver.poll(app)
        if page is Page.FAILURE:
            raise DriverError(f"installer failed before the disk page: {driver.last_nodes!r}")
        if page is Page.DISK:
            missing = [
                what for what, value in (("username", E2E_USER), ("password", E2E_PASSWORD)) if value not in typed
            ]
            if need_account and missing:
                raise DriverError(
                    f"the installer reached the disk page and the walk typed no {' and no '.join(missing)}: "
                    "no usable user page was shown, so the install makes no account (tunaOS#5661)"
                )
            return clicks
        if page is Page.WAIT and not driver.last_nodes:
            time.sleep(driver.poll_interval)
            continue
        if act is not None:
            wrote = False
            for entry in [n for n in driver.last_nodes if is_showing(n)]:
                if entry.get("role") not in ENTRY_ROLES or not is_sensitive(entry) or entry.get("text"):
                    continue
                value = setup_entry_value(entry, "")
                if value is None:
                    continue
                key = (entry.get("path"), entry.get("name"))
                if filled.get(key, 0) >= 1:
                    continue
                filled[key] = 1
                if act(app, "settext", entry, value):
                    typed.add(value)
                wrote = True
            if wrote:
                time.sleep(2)
                continue
        if clicks >= max_pages:
            break
        try:
            node = driver.click_primary(app, names=WALK_NAMES)
        except DriverError:
            time.sleep(driver.poll_interval)
            continue
        clicks += 1
        # The click lands where AT-SPI says the node is; the log line and the
        # screenshot show whether that is where the button is on the screen.
        print(
            f"walk: click {clicks} on {node.get('role')} {node.get('name')!r} at {node.get('ext')}",
            file=sys.stderr,
        )
        shot(f"2-page-{clicks:02d}")
        time.sleep(3)
    raise DriverError(
        f"no disk page after {clicks} clicks; last page: "
        f"{[n.get('name') for n in driver.last_nodes if n.get('name')][:40]!r}"
    )


def leave_overview(shot, keys, read):
    """Press Escape when GNOME Shell's overview is over the setup window.

    The overview takes the keyboard from the window under it: the walk could
    not focus the disk row and Return went to the search field (ohio:tuna,
    run 52904392821). GNOME Shell does not let another program close it over
    D-Bus. Without the overview, Escape would go back a page, so the screen is
    read first.
    """
    png = shot("3-overview-check")
    if png is None or "type to search" not in read(png):
        return False
    keys("esc")
    time.sleep(2)
    return True


def photograph_progress(page, shot):
    """One picture of the install page when a walk ends on it.

    The page shows only while the copy runs and the stage 3 wait after the
    walk looks for the next page, so no other picture of a run has it
    (bonito:kde run 45836370728). A walk that ends on the key page or the
    done page (a fast copy) has no progress page to take."""
    from atspi_match import Page

    if page is Page.PROGRESS:
        shot("3-progress")


# The buttons of the disk pages of gnome-setup at the pinned commit
# (src/page/installer/disk/*.rs, *.blp), the most final one first. A
# mnemonic underscore is not in the accessible name.
INSTALL_NAMES = (
    "Erase and Install",
    "Install",
    "Start Installation",
    "Use Entire Disk",
    "Next",
    "Continue",
)


ROW_ROLES = ("list item", "table row", "row")


def walk_install(driver, app, shot, act, keys, max_steps=20, timeout=PAGE_TIMEOUT):
    """From the disk page to the running install: choose the disk, confirm.

    Each step presses the first known button; with none, it presses the
    first disk row. The VM has one disk the installer accepts, the target.
    """
    from atspi_match import TARGET_RE, Page, text_of

    deadline = time.monotonic() + timeout
    steps = 0
    while time.monotonic() < deadline:
        page = driver.poll(app)
        if page is Page.FAILURE:
            raise DriverError(f"installer failed before the install: {driver.last_nodes!r}")
        if page in (Page.PROGRESS, Page.PASSPHRASE, Page.RECOVERY_KEY, Page.COMPLETE):
            photograph_progress(page, shot)
            return steps
        if steps >= max_steps:
            break
        node = None
        try:
            node = driver.click_primary(app, names=INSTALL_NAMES)
        except DriverError:
            rows = [
                n
                for n in driver.last_nodes
                if n.get("role") in ROW_ROLES
                and TARGET_RE.search(text_of(n))
                and {"showing", "sensitive"} <= set(n.get("states", []))
            ]
            if rows:
                # A GTK list row has no accessible action (run 45611066032):
                # it takes the keyboard focus and Return.
                node = rows[0]
                focused = "focused" in node.get("states", []) or act(app, "focus", node)
                keys("ret" if focused else "tab")
        if node is None:
            time.sleep(driver.poll_interval)
            continue
        steps += 1
        print(f"install: step {steps} on {node.get('role')} {node.get('name')!r}", file=sys.stderr)
        shot(f"3-step-{steps:02d}")
        time.sleep(3)
    raise DriverError(
        f"the install did not start after {steps} steps; last page: "
        f"{[n.get('name') for n in driver.last_nodes if n.get('name')][:40]!r}"
    )


def enter_disk_passphrase(driver, app, act, keys, timeout=90):
    """Type the e2e passphrase in both entries of the passphrase page and go on.

    An install that seals nothing to the TPM asks for it between the copy and
    the recovery key page. The boot prompt types the same words.
    """
    from atspi_match import Page, is_sensitive, is_showing

    deadline = time.monotonic() + timeout
    sent = False
    while time.monotonic() < deadline:
        if driver.poll(app) is not Page.PASSPHRASE:
            return
        entries = [
            n
            for n in driver.last_nodes
            if n.get("role") in ENTRY_ROLES and is_showing(n) and is_sensitive(n)
        ]
        # Type and press once. The page stays up while the passphrase is
        # enrolled, and typing again then turns the button back on: the second
        # press skipped the recovery key page, so its key was never enrolled
        # (ohio:tuna, run 52918748033).
        if sent or len(entries) < 2:
            time.sleep(driver.poll_interval)
            continue
        for entry in entries:
            if not act(app, "settext", entry, E2E_PASSWORD):
                act(app, "focus", entry)
                keys(*E2E_PASSWORD)
        time.sleep(1)
        try:
            driver.click_primary(app, names=("Next", "Continue"))
        except DriverError:
            act(app, "focus", entries[-1])
            keys("ret")
        sent = True
        time.sleep(5)
    raise DriverError(
        "the disk passphrase page did not go away: "
        f"{[(n.get('role'), n.get('name')) for n in driver.last_nodes if n.get('name')][:40]!r}"
    )


LIVE_MARKER = "/var/tmp/installer-e2e-live-marker"


NATIVE_APP_PREFIX = "org.tunaos.Installer"


# Our installer on Rune for GNOME; the ones for the other desktops have
# NATIVE_APP_PREFIX. The last button before the copy is "Erase everything" or
# "Install", in a dialog.
RUNE_APP_PREFIX = "org.bootcinstaller.Installer"


NATIVE_NAMES = ("Erase everything", "Install now", "Erase and Install", "Install", "Get started", "Next", "Continue")


ENTRY_ROLES = ("text", "entry", "password text")


# Cells whose gnome-setup has the user page: their images have no first-boot
# wizard (Snapper: tunaOS#5661; Icefish: NixOS's GDM never starts one, #5291).
USER_PAGE_CELLS = ("snapper:", "icefish:")


def installer_made_account(app, cell):
    """True when the install made the account, so stage 5 logs in as it.

    Our installers on Rune (org.tunaos.Installer* and, on GNOME,
    org.bootcinstaller.Installer) ask for an account only where the image has
    no first-boot setup. On a GNOME or Pantheon cell the first boot makes it
    (run 52936010060). USER_PAGE_CELLS carry the user page
    (pages-snapper.conf), even though their app id is
    org.gnome.Setup: without this the harness would drive a first-boot wizard
    that never runs and record unverified.
    """
    if cell.startswith(USER_PAGE_CELLS):
        return True
    ours = app.startswith((RUNE_APP_PREFIX, NATIVE_APP_PREFIX))
    return ours and not cell.partition(":")[2].startswith(("gnome", "pantheon"))


def entry_value(node):
    """What the walk types into an entry, by its accessible name; None to leave it."""
    name = (node.get("name") or "").lower()
    if "password" in name or "passphrase" in name or node.get("role") == "password text":
        return E2E_PASSWORD
    if "user" in name and "name" in name:
        return E2E_USER
    return None


SELECT_ALL = ("ctrl", "a")


def replace_by_keyboard(driver, app, act, keys, node, value):
    """Type `value` over what the entry holds. Types nothing unless it has the focus."""
    act(app, "focus", node)
    if any(n.get("path") == node.get("path") and "focused" in n.get("states", []) for n in driver.dump(app)):
        keys(SELECT_ALL)
        keys(*value)


def key_press(driver, app, keys, name, role, tries=10):
    """Tab to the node and press Space. False when it never has the focus."""
    for _ in range(tries):
        node = qualify(driver.dump(app), name, role=role)
        if node is None:
            return False
        if "focused" in node.get("states", []):
            keys("spc")
            return True
        keys("tab")
        time.sleep(0.5)
    return False


# The check box of the recovery key page: gnome-setup, then the native frontends.
RECOVERY_ACK_NAMES = ("I backed up my recovery key", "I have saved my recovery key")


RECOVERY_DONE_NAMES = ("Done", "Next", "Continue")


def acknowledge_recovery_key(driver, app, keys, timeout=20, settle=5):
    """Tick the recovery key box and wait until Done is ready (tunaOS#5998).

    Returns the last states of the box and of the button (None when the tree
    has no such node) and the number of ticks. "ready" is True when the box is
    checked and the button is sensitive. A second tick is sent only when the
    tree still says "unchecked" `settle` seconds after the last one: a tick
    that is only slow to show must not be undone.
    """
    seen = {"ready": False, "ticks": 0, "box": None, "done": None}
    deadline = time.monotonic() + timeout
    ticked_at = None
    while True:
        nodes = driver.dump(app)
        driver.last_nodes = nodes
        box = next(
            (n for name in RECOVERY_ACK_NAMES
             if (n := qualify(nodes, name, role="check box", sensitive=False))), None)
        done = next(
            (n for name in RECOVERY_DONE_NAMES for role in PRESS_ROLES for sensitive in (True, False)
             if (n := qualify(nodes, name, role=role, sensitive=sensitive))), None)
        seen["box"] = sorted(box.get("states", [])) if box else None
        seen["done"] = sorted(done.get("states", [])) if done else None
        checked = "checked" in (seen["box"] or [])
        if checked and "sensitive" in (seen["done"] or []):
            seen["ready"] = True
            return seen
        now = time.monotonic()
        if now >= deadline:
            return seen
        if box and not checked and (ticked_at is None or now - ticked_at >= settle):
            # A GTK check box has no accessible action on EL10 (run
            # 45651057509): it takes Space.
            try:
                driver.click_named(app, box["name"], role="check box")
                sent = True
            except DriverError:
                sent = key_press(driver, app, keys, box["name"], "check box")
            if sent:
                seen["ticks"] += 1
                ticked_at = time.monotonic()
        time.sleep(1)


# The first-boot account app: gnome-initial-setup (GNOME), or
# io.elementary.initial-setup, which io.elementary.greeter runs as the
# greeter user on its X11 display when the system has no user (Pantheon).
# "initial-setup" names both on the AT-SPI desktop.
GIS = "initial-setup"


GIS_PROCESS = r"(^|/)(gnome-initial-setup|io\.elementary\.initial-setup)( |$)"


# "Start Setup" is the Welcome page of gnome-initial-setup 49 (Fedora 43, Tuna
# Desktop): bonito:tuna run 45996411588 stopped there, six "no button" steps.
GIS_NAMES = ("Start Setup", "Next", "Continue", "Accept", "Skip", "Set Up Later", "Done", "Select")


# The button that ends the setup: GNOME starts the session itself; elementary
# goes back to the greeter, where the new account logs in.
GIS_LAST = {"Start Using": False, "Finish Setup": True}


def session_app_command(args, process, verb, *words):
    """SSH command that runs the guest script in the session of the process.

    The bus and display come from the environment of the process: the greeter
    session of LightDM has no fixed bus path."""
    tail = " ".join(shlex.quote(w) for w in (verb, *words))
    return [
        *ssh_base(args.ssh_port, args.ssh_key, "root"),
        f"{AS_USER}p=$(pgrep -o -f {shlex.quote(process)}); [ -n \"$p\" ] || exit 9; "
        'u=$(ps -o user:64= -p "$p" | tr -d " "); d=/run/user/$(id -u "$u"); '
        "e=$(tr '\\0' '\\n' < /proc/$p/environ | "
        "grep -E '^(DBUS_SESSION_BUS_ADDRESS|AT_SPI_BUS_ADDRESS|DISPLAY|XAUTHORITY|WAYLAND_DISPLAY|XDG_RUNTIME_DIR)='); "
        'as_user "$u" env XDG_RUNTIME_DIR=$d DBUS_SESSION_BUS_ADDRESS=unix:path=$d/bus $e '
        f"$(cat {GUEST_PYTHON_ENV} 2>/dev/null) python3 - {tail}",
    ]


def initial_setup_command(args, verb, *words):
    """SSH command that runs the guest script in the session of the first-boot app."""
    return session_app_command(args, GIS_PROCESS, verb, GIS, *words)


# Ubuntu's gnome-initial-setup (grouper) keeps Next off on its Time Zone page
# until a city is chosen: no geolocation without Location Services, no network
# location (grouper:tuna run 46226872513: "Please search for a nearby city",
# 25 "no button" steps). A person types a city and takes the first match.
E2E_CITY = "Berlin"


CITY_RE = re.compile(r"\bcit(y|ies)\b")


# What takes the first match of the city entry's list, in turn: the list
# opens under the entry on typing, so Down+Return; Return alone when the
# first match is already highlighted; Tab+Return for a popover that took the
# focus.
CITY_KEYS = (("down", "ret"), ("ret",), ("tab", "ret"))


def setup_entry_value(node, label):
    """What stage 5 types into an entry: by its name, else by the label before it."""
    name = (node.get("name") or label or "").lower()
    if "full name" in name:
        return "Tester"
    # elementary's initial setup keeps "Finish Setup" off until the device
    # name is set (gurnard:pantheon run 46109887836).
    if "device name" in name:
        return "e2e-host"
    if CITY_RE.search(name):
        return E2E_CITY
    return entry_value({**node, "name": name})


def setup_row(nodes):
    """The list row to select when "Select" is off: English first, else the first row."""
    rows = [n for n in nodes if n.get("role") == "list item"]
    return next((n for n in rows if (n.get("name") or "").startswith("English")), rows[0] if rows else None)


# Dumps in a row that fail before the first page was read: the first-boot app
# is not on the AT-SPI desktop (no python gi, no process, no bus), and ten more
# minutes will not change that.
DUMP_ERROR_LIMIT = 24


def dump_failure(proc, exc):
    """Why a dump of the first-boot app gave no tree: exit code, stderr tail."""
    if proc is None or isinstance(exc, subprocess.TimeoutExpired):
        return f"{type(exc).__name__}: no answer in 60 s"
    err = (proc.stderr or "").strip().splitlines()
    tail = err[-1][:200] if err else ""
    return f"rc={proc.returncode} {tail or type(exc).__name__}".strip()


# What names the first-boot app on a system whose dump failed: the processes
# of the app and the AT-SPI bus, the python the guest script uses, and the
# environment file the image names for it.
FIRST_BOOT_DIAGNOSTICS = (
    "echo '--- processes'; ps -eo pid,user:20,args | grep -i -E 'initial-setup|at-spi|a11y|gdm' | grep -v grep | cut -c1-220; "
    "echo '--- guest python env'; cat /usr/share/medium-live/guest-python.env 2>&1; "
    "echo '--- Atspi typelib'; env $(cat /usr/share/medium-live/guest-python.env 2>/dev/null) python3 -c "
    "'import gi; gi.require_version(\"Atspi\", \"2.0\"); from gi.repository import Atspi; print(\"loads\")' 2>&1 | tail -3; "
    "echo '--- sessions'; loginctl list-sessions --no-legend"
)


def is_rune(nodes):
    """Whether the tree is that of our installer on Rune (tuna-os/installer)."""
    return any(
        n.get("role") == "application" and (n.get("name") or "").startswith("bootc-installer")
        for n in nodes
    )


def shown_nodes(nodes):
    """The nodes a person sees. Our installer on Rune puts Back and Next at the
    sides of the window and reports them as visible but not showing."""
    from atspi_match import is_showing

    rune = is_rune(nodes)
    return [
        n
        for n in nodes
        if is_showing(n)
        or (rune and n.get("name") in ("Back", "Next") and "visible" in n.get("states", []))
    ]


def walk_native(driver, app, shot, act, keys, record, max_steps=60, timeout=PAGE_TIMEOUT, a11y=None):
    """From the first page of a native frontend to the running install.

    Each step fills the entries of the page, presses the forward button, or
    chooses the first disk. `record(nodes)` gets the tree of the disk page:
    stage 2 is that page with the target disk on it. On the first page it
    ticks the "Screen reader" check box when there is one (XFCE,
    installer#491) and records it in `a11y`.
    """
    from atspi_match import PRESS_ROLES, TARGET_RE, Page, is_sensitive, is_showing, text_of

    deadline = time.monotonic() + timeout
    steps, filled, tried = 0, {}, {}
    while time.monotonic() < deadline and steps < max_steps:
        page = driver.poll(app)
        nodes = shown_nodes(driver.last_nodes)
        if page is Page.FAILURE:
            raise DriverError(f"installer failed: {[n.get('name') for n in nodes if n.get('name')][:40]!r}")
        if page in (Page.PROGRESS, Page.RECOVERY_KEY, Page.COMPLETE):
            photograph_progress(page, shot)
            return steps
        if page is Page.DISK:
            record(nodes)
        if a11y is not None and steps == 0 and "pressed" not in a11y:
            box = screen_reader_box(nodes)
            if box is not None:
                # Already ticked (the live session had it on): leave it.
                if "checked" not in box.get("states", []):
                    act(app, "focus", box)
                    keys("spc")
                time.sleep(1)
                driver.poll(app)
                after = screen_reader_box([n for n in driver.last_nodes if is_showing(n)])
                ticked = after is not None and "checked" in after.get("states", [])
                a11y.update({"pressed": True, "status": "pressed", "live-checked": ticked})
                shot("2-native-a11y")
                continue
        # A page with no account entry ends the visit: the next account page
        # is filled from the start. The installer can start again during the
        # walk, with the same paths and empty entries (run 53036475043). An
        # entry that is only insensitive for a moment does not end the visit:
        # our installer on Rune would get its value twice.
        if nodes and not any(n.get("role") in ENTRY_ROLES and entry_value(n) for n in nodes):
            filled.clear()
        wrote = False
        forward = {name.lower() for name in NATIVE_NAMES}
        ready = any(
            n.get("role") in PRESS_ROLES
            and (n.get("name") or "").strip().lower() in forward
            and is_sensitive(n)
            for n in nodes
        )
        for node in nodes:
            value = entry_value(node) if node.get("role") in ENTRY_ROLES else None
            # Qt puts the text of a password entry in its name (run 45647965089).
            if value in (None, node.get("name")) or not is_sensitive(node) or node.get("text"):
                continue
            # The text is read again on the next turn: an entry that stays
            # empty gets the keyboard.
            key = (node.get("path"), node.get("name"))
            filled[key] = filled.get(key, 0) + 1
            if is_rune(driver.last_nodes):
                # Our installer on Rune does not report what an entry holds,
                # so each entry gets its value once. A password entry takes
                # no text over AT-SPI: it gets the keyboard.
                if filled[key] == 1:
                    if node.get("role") == "password text" or not act(app, "settext", node, value):
                        act(app, "focus", node)
                        time.sleep(1)
                        keys(*value)
                    wrote = True
                continue
            if filled[key] == 1:
                act(app, "settext", node, value)
                wrote = True
            elif filled[key] <= 3 and not ready:
                # A password entry can read as empty when it is not: the
                # keyboard is for a page that does not let the user go on.
                replace_by_keyboard(driver, app, act, keys, node, value)
        if wrote:
            # Read the page again: the forward button follows the entries.
            continue
        radios = [
            n
            for n in nodes
            if n.get("role") in ("radio button", "list item") and TARGET_RE.search(text_of(n))
        ]
        if page is Page.DISK and not radios:
            radios = disk_radio_by_label(nodes)
        # Our installer on Rune: the row it marks has no "checked" state on every
        # desktop, but "Next" is off until a disk is chosen
        # (marlin:pantheon pressed the row 60 times, run 53037585594).
        chosen = (is_rune(driver.last_nodes) and ready) or any(
            {"checked", "selected"} & set(n.get("states", [])) for n in radios
        )
        # Our installer on Rune: a disk is a button, its size and path are the
        # description, and pressing it goes on.
        row = None
        if page is Page.DISK and not radios:
            row = next(
                (
                    n
                    for n in nodes
                    if n.get("role") in PRESS_ROLES and TARGET_RE.search(text_of(n)) and is_sensitive(n)
                ),
                None,
            )
        if page is Page.DISK and radios and not chosen:
            # The press action first, then the keyboard: Qt sends no toggled()
            # signal for an accessible action, and the model reads that signal.
            turn = tried[page] = tried.get(page, 0) + 1
            if turn % 2:
                driver.press(app, radios[0])
            else:
                act(app, "focus", radios[0])
                keys("spc")
            node = radios[0]
        elif row is not None:
            node = row
            driver.press(app, node)
        else:
            node = next(
                (
                    n
                    for name in NATIVE_NAMES
                    for n in nodes
                    if n.get("role") in PRESS_ROLES
                    and (n.get("name") or "").strip().lower() == name.lower()
                    and is_sensitive(n)
                ),
                None,
            )
            if node is not None:
                driver.press(app, node)
        if node is None:
            time.sleep(driver.poll_interval)
            continue
        steps += 1
        if a11y is not None and "pressed" not in a11y:
            # The first page had no screen reader control: "not run".
            a11y["pressed"] = False
        print(f"native: step {steps} on {node.get('role')} {node.get('name')!r}", file=sys.stderr)
        shot(f"2-native-{steps:02d}")
        time.sleep(3)
    raise DriverError(
        f"the install did not start after {steps} steps; last page: "
        f"{[n.get('name') for n in driver.last_nodes if n.get('name')][:60]!r}"
    )


# The first page has a screen reader control: COSMIC a "Turn on" button
# (tuna-os/installer#481, OCR walk), XFCE a "Screen reader" check box
# (installer#491, AT-SPI walk). The choice reaches the installed system through
# ConfigureTarget (tuna-os/fisherman#539): /etc/tunaos/accessibility.conf, and
# an autostart script that sets the GSettings key at the first login. The
# script runs after the login, so the read waits up to about 60 s.
#
# The read takes DCONF_PROFILE from the user manager: COSMIC's start-cosmic
# exports DCONF_PROFILE=cosmic (user-db:cosmic first) and imports it there, so
# the script's write lands in ~/.config/dconf/cosmic. A gsettings without it
# reads ~/.config/dconf/user and gets the default false (run 45826150571).
# cosmic-initial-setup turns the at-spi status on by itself, so the key alone
# does not prove the carry: the script's done marker must be there too
# (${XDG_STATE_HOME:-$HOME/.local/state}/tunaos/first-login-accessibility.done,
# fisherman#539 accessibilityScript; the session sets no XDG_STATE_HOME).
A11Y_READ = (
    AS_USER +
    # $env splits into the two assignments on purpose.
    f"uid=$(id -u {E2E_USER}); home=$(getent passwd {E2E_USER} | cut -d: -f6); "
    'env="env DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$uid/bus XDG_RUNTIME_DIR=/run/user/$uid"; '
    "v=; p=; for _ in $(seq 1 12); do "
    f"p=$(as_user {E2E_USER} $env systemctl --user show-environment 2>/dev/null "
    "| sed -n 's/^DCONF_PROFILE=//p'); "
    f"v=$(as_user {E2E_USER} $env ${{p:+DCONF_PROFILE=$p}} gsettings get "
    "org.gnome.desktop.a11y.applications screen-reader-enabled 2>&1); "
    '[ "$v" = true ] && break; sleep 5; done; echo "gsettings=$v"; echo "dconf-profile=$p"; '
    'if [ -e "$home/.local/state/tunaos/first-login-accessibility.done" ]; '
    'then echo "first-login-done=yes"; else echo "first-login-done=no"; fi; '
    f'echo "atspi=$(as_user {E2E_USER} $env busctl --user get-property '
    'org.a11y.Bus /org/a11y/bus org.a11y.Status ScreenReaderEnabled 2>&1)"; '
    # The image ships the reader (#5127), and the session started it.
    'if command -v orca >/dev/null 2>&1; then echo "orca-installed=yes"; '
    'else echo "orca-installed=no"; fi; '
    'if pgrep -u "$uid" -x orca >/dev/null 2>&1; then echo "orca-running=yes"; '
    'else echo "orca-running=no"; fi; '
    "cat /etc/tunaos/accessibility.conf 2>&1"
)


def a11y_result(output):
    """Read A11Y_READ's output: pass only when the key, the script's done
    marker and the record are all on."""
    lines = [ln.strip() for ln in output.splitlines()]

    def field(name):
        return next((ln.split("=", 1)[1] for ln in lines if ln.startswith(name + "=")), "")

    key = field("gsettings")
    done = field("first-login-done") == "yes"
    conf = "ScreenReader=yes" in lines
    installed = field("orca-installed") == "yes"
    return {
        "status": "pass" if key == "true" and done and conf and installed else "fail",
        "orca-installed": installed,
        "orca-running": field("orca-running") == "yes",
        "gsettings": key,
        "dconf-profile": field("dconf-profile"),
        "first-login-done": done,
        "accessibility-conf": conf,
        "guest": output[-800:],
    }


def screen_reader_box(nodes):
    """The unticked or ticked "Screen reader" check box of a page, or None."""
    return next(
        (
            n
            for n in nodes
            if n.get("role") == "check box"
            and (n.get("name") or "").strip().lower() == "screen reader"
        ),
        None,
    )


def press_screen_reader(found, qmp, a11y, shot):
    """Press "Turn on" of the screen reader row when the page shows it.

    COSMIC keeps the row in a panel behind one "Accessibility" button
    (owner review of the first page): a page that shows that button and no
    "Turn on" gets the button pressed first. Records a11y["pressed"]; a page
    without either leaves the result "not run". Returns the picture taken
    after the press, or None.
    """
    at = ocr_fallback.label_at(found, "Turn", "on")
    if at is None:
        opener = ocr_fallback.label_at(found, "Accessibility")
        if opener is not None:
            qmp.run(*click_at(opener[1] + 20, opener[0], SCREEN_W, SCREEN_H))
            time.sleep(2)
            png = shot()
            at = ocr_fallback.label_at(ocr_fallback.words(png), "Turn", "on") if png is not None else None
    if at is None:
        a11y["pressed"] = False
        return None
    qmp.run(*click_at(at[1] + 20, at[0], SCREEN_W, SCREEN_H))
    time.sleep(3)
    png = shot()
    after = ocr_fallback.page_text(ocr_fallback.words(png)) if png is not None else ""
    a11y.update({"pressed": True, "status": "pressed", "live-button-off": "turn off" in after})
    return png


def disk_radio_by_label(nodes):
    """The radio of the target disk when its name is the model, not the path.

    fisherman#537 names a virtio disk "Virtual disk"; the KDE radio takes that
    name and "/dev/vda • 64 GiB • VirtIO" is a label of its own, so no radio
    matched TARGET_RE (bonito:kde run 45742289429). Take the radio whose tree
    path shares the longest prefix with the label that names the target, and
    only when exactly one radio is that close. A Kirigami FormRadioDelegate
    holds an unnamed RadioButton indicator under the delegate radio, so both
    tie (bonito:kde run 45756690146): a radio inside another tied radio is
    part of the same row and drops out."""
    from atspi_match import TARGET_RE, text_of

    labels = [n for n in nodes if n.get("role") not in ("radio button", "list item") and TARGET_RE.search(text_of(n))]
    radios = [n for n in nodes if n.get("role") == "radio button"]
    if not labels or not radios:
        return []
    if len(radios) == 1:
        return radios

    def common(a, b):
        a, b = str(a or ""), str(b or "")
        n = 0
        for x, y in zip(a.split("."), b.split(".")):
            if x != y:
                break
            n += 1
        return n

    best = [(max(common(r.get("path"), l.get("path")) for l in labels), i) for i, r in enumerate(radios)]
    top = max(b for b, _ in best)
    near = [radios[i] for b, i in best if b == top]

    def inside(r, o):
        rp, op = str(r.get("path") or ""), str(o.get("path") or "")
        return r is not o and op != "" and rp.startswith(op + ".")

    near = [r for r in near if not any(inside(r, o) for o in near)]
    return near if len(near) == 1 else []


def pick_greeter_user(shot, qmp, png):
    """Choose the installed account on a greeter that opens on "Select user..." (DMS, niri).

    The DMS greeter of bonito:niri shows a user drop-down and no password
    entry until a user is chosen (karnataka pod, usb-5-greeter.png of medium
    run 45828155977). Other greeters take the password as they are.
    """
    if png is None or not ocr_fallback.ocr_available():
        return
    at = greeter_word(png, lambda found: ocr_fallback.label_at(found, "Select", "user..."))
    if at is None:
        return
    qmp.run(*click_at(at[1] + 40, at[0], SCREEN_W, SCREEN_H))
    time.sleep(3)
    menu = shot("5-greeter-users")
    if menu is None:
        return
    user = greeter_word(menu, lambda found: next((w for w in found if w[0] == E2E_USER), None))
    if user is None:
        return
    qmp.run(*click_at(user[1] + user[3] // 2, user[2] + user[4] // 2, SCREEN_W, SCREEN_H))
    time.sleep(3)
    shot("5-greeter-user")


def pick_gdm_user(shot, qmp, rank):
    """Select the RANK-th row of GDM's user list with the keys, then show the password entry."""
    for _ in range(rank):
        qmp.send_keys("down")
    qmp.send_keys("ret")
    time.sleep(3)
    shot("5-greeter-user")


def pick_listed_user(shot, qmp, png):
    """Click the installed account in a greeter that lists several users (GDM), by its OCR word.

    Without OCR the second row is chosen with the keys (the image's account is first).
    """
    if png is not None and ocr_fallback.ocr_available():
        at = next((w for w in ocr_fallback.words(png) if w[0] == E2E_USER), None)
        if at is not None:
            qmp.run(*click_at(at[1] + at[3] // 2, at[2] + at[4] // 2, SCREEN_W, SCREEN_H))
            time.sleep(3)
            shot("5-greeter-user")
            return
    qmp.send_keys("down", "ret")
    time.sleep(3)
    shot("5-greeter-user")


# How long the recovery-key page may take to draw the accent button after the
# box is ticked. wolffish:cosmic (image-installer run 48612894514) still drew
# the box empty and no Done button 2 s after the click, so the harness never
# clicked Done; the next screenshot showed both.
ACCENT_BUTTON_WAIT = 20.0


def wait_for_accent_button(shot, wait=ACCENT_BUTTON_WAIT, step=2.0, sleep=time.sleep):
    """Screenshot the ticked page until its accent button shows, or `wait` runs out."""
    waited = 0.0
    while True:
        sleep(step)
        waited += step
        png = shot("4-ticked")
        button = png and ocr_fallback.accent_button(ocr_fallback.raw_rgb(png), SCREEN_W, SCREEN_H)
        if button or waited >= wait:
            return button


# The live user's clipboard, read on the compositor's own socket (wl-paste
# uses the data-control protocol, so no window needs the focus).
def clipboard_read(wl_paste):
    """The guest command that prints the clipboard with `wl_paste`."""
    return (
        "export XDG_RUNTIME_DIR=/run/user/$(id -u); "
        "WAYLAND_DISPLAY=$(basename \"$(ls -d $XDG_RUNTIME_DIR/wayland-[0-9] 2>/dev/null | head -1)\"); "
        f"export WAYLAND_DISPLAY; timeout 10 {shlex.quote(wl_paste)} --no-newline 2>/dev/null"
    )
