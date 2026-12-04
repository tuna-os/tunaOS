"""Page walkers, the guest AT-SPI reader and greeter pickers for run_e2e.py (tunaOS#5052)."""

from __future__ import annotations

import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

import ocr_fallback
from atspi_match import qualify
from driver import DriverError
from qmp_input import click_at
from tree_dump import (
    GUEST_DUMP_SOURCE,
    GUEST_PYTHON_ENV,
    parse_tree,
    ssh_dump_command,
    ssh_node_command,
    ssh_press_command,
    summarize,
)

from run_e2e_vm import E2E_PASSWORD, E2E_USER, PAGE_TIMEOUT, SCREEN_H, SCREEN_W, ssh_base


def log_snapshot(driver):
    """Actionable AT-SPI lines to the CI log; timeouts save the full JSON."""
    for line in summarize(driver.last_nodes):
        print(f"atspi: {line}", file=sys.stderr)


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


def walk_to_disk(driver, app, shot, max_pages=12, timeout=PAGE_TIMEOUT):
    """Click the primary action of each page until the disk page shows."""
    from atspi_match import Page

    deadline = time.monotonic() + timeout
    clicks = 0
    while time.monotonic() < deadline:
        page = driver.poll(app)
        if page is Page.FAILURE:
            raise DriverError(f"installer failed before the disk page: {driver.last_nodes!r}")
        if page is Page.DISK:
            return clicks
        if page is Page.WAIT and not driver.last_nodes:
            time.sleep(driver.poll_interval)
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
        if page in (Page.PROGRESS, Page.RECOVERY_KEY, Page.COMPLETE):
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


LIVE_MARKER = "/var/tmp/installer-e2e-live-marker"


NATIVE_APP_PREFIX = "org.tunaos.Installer"


NATIVE_NAMES = ("Install now", "Erase and Install", "Install", "Get started", "Next", "Continue")


ENTRY_ROLES = ("text", "entry", "password text")


def entry_value(node):
    """What the walk types into an entry, by its accessible name; None to leave it."""
    name = (node.get("name") or "").lower()
    if "password" in name or "passphrase" in name or node.get("role") == "password text":
        return E2E_PASSWORD
    if "user" in name and "name" in name:
        return E2E_USER
    return None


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
        f"p=$(pgrep -o -f {shlex.quote(process)}); [ -n \"$p\" ] || exit 9; "
        'u=$(ps -o user:64= -p "$p" | tr -d " "); d=/run/user/$(id -u "$u"); '
        "e=$(tr '\\0' '\\n' < /proc/$p/environ | "
        "grep -E '^(DBUS_SESSION_BUS_ADDRESS|AT_SPI_BUS_ADDRESS|DISPLAY|XAUTHORITY|WAYLAND_DISPLAY|XDG_RUNTIME_DIR)='); "
        'runuser -u "$u" -- env XDG_RUNTIME_DIR=$d DBUS_SESSION_BUS_ADDRESS=unix:path=$d/bus $e '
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
        nodes = [n for n in driver.last_nodes if is_showing(n)]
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
            if filled[key] == 1:
                act(app, "settext", node, value)
                wrote = True
            elif filled[key] <= 3 and not ready:
                # A password entry can read as empty when it is not: the
                # keyboard is for a page that does not let the user go on.
                act(app, "focus", node)
                keys(*value)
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
        chosen = any("checked" in n.get("states", []) for n in radios)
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


# The guest can stop answering SSH for a while: during the copy step of the
# install ("Copying the installer image", systemd-repart) the AT-SPI dumps of
# grouper:kde, guppy:gnome and guppy:kde got "Connection timed out during
# banner exchange", then one ssh ran past its 60 s limit. That TimeoutExpired
# was not caught, so the harness crashed and the USB lane never ran (run
# 46703632252). A poll that gets no answer reads as an empty screen; the stage
# fails only when no answer comes for SSH_STALL_TIMEOUT.
GUEST_TOOL_TIMEOUT = 60


SSH_STALL_TIMEOUT = 600


def host_load():
    """The runner's load and pressure, one line: is the host starving QEMU."""
    out = []
    for path in ("/proc/loadavg", "/proc/pressure/cpu", "/proc/pressure/io"):
        try:
            first = Path(path).read_text().splitlines()[0]
        except (OSError, IndexError):
            continue
        out.append(f"{Path(path).name}: {first}")
    return "; ".join(out) or "unknown"


class GuestAtspi:
    """The AT-SPI tool in the guest over SSH: dump, press and act.

    An SSH run that times out, or that ends with ssh's own status 255, is a
    guest that did not answer. Such polls return no nodes; the first poll
    after SSH_STALL_TIMEOUT s of only such polls raises DriverError.
    """

    def __init__(self, args, stall_timeout=SSH_STALL_TIMEOUT, clock=time.monotonic):
        self.args = args
        self.stall_timeout = stall_timeout
        self.clock = clock
        self.silent_since = None
        self.misses = 0
        self.last_miss = ""

    def _run(self, cmd):
        """Run one guest tool command. Returns (returncode, stdout, stderr)."""
        try:
            with GUEST_DUMP_SOURCE.open() as script:
                proc = subprocess.run(
                    cmd, stdin=script, capture_output=True, text=True,
                    timeout=GUEST_TOOL_TIMEOUT, check=False,
                )
        except subprocess.TimeoutExpired:
            return self._missed(f"ssh did not end in {GUEST_TOOL_TIMEOUT} s")
        if proc.returncode == 255:
            # ssh's own failure (no connection, no banner): the tool never ran.
            return self._missed(proc.stderr.strip()[-300:] or "ssh exited 255")
        self.silent_since, self.misses = None, 0
        return proc.returncode, proc.stdout, proc.stderr

    def _missed(self, why):
        now = self.clock()
        if self.silent_since is None:
            self.silent_since = now
        self.misses += 1
        self.last_miss = why
        # The host side of a starved guest: QEMU's main loop (SLIRP, which
        # carries SSH) competes with -smp 4 vCPU threads on a 4-CPU runner.
        print(
            f"atspi: the guest did not answer over SSH ({self.misses}): {why}; host: {host_load()}",
            file=sys.stderr,
        )
        silent = now - self.silent_since
        if silent >= self.stall_timeout:
            raise DriverError(
                f"the guest did not answer SSH for {int(silent)} s "
                f"({self.misses} polls in a row); last: {why}"
            )
        return 255, "", why

    def dump(self, app_name):
        rc, out, err = self._run(ssh_dump_command(self.args.ssh_port, self.args.ssh_key, app_name))
        if rc == 255 and not out:
            return []
        try:
            return parse_tree(out)
        except (ValueError, TypeError) as exc:
            # No tree yet (no session bus, no typelib) reads as an empty
            # screen; the reason goes to the log, and the poll loop times out.
            print(f"atspi dump: {exc}; stderr: {err.strip()[-300:]}", file=sys.stderr)
            return []

    def press(self, app_name, node):
        rc, _, err = self._run(
            ssh_press_command(self.args.ssh_port, self.args.ssh_key, app_name, node["path"])
        )
        if rc != 0:
            raise DriverError(f"press {node.get('name')!r}: {err.strip()[-200:]}")

    def act(self, app_name, verb, node, *words):
        rc, _, err = self._run(
            ssh_node_command(self.args.ssh_port, self.args.ssh_key, app_name, verb, node["path"], *words)
        )
        if rc != 0:
            print(f"{verb} {node.get('name')!r}: {err.strip()[-200:]}", file=sys.stderr)
        return rc == 0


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
    # $env splits into the two assignments on purpose.
    f"uid=$(id -u {E2E_USER}); home=$(getent passwd {E2E_USER} | cut -d: -f6); "
    'env="env DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$uid/bus XDG_RUNTIME_DIR=/run/user/$uid"; '
    "v=; p=; for _ in $(seq 1 12); do "
    f"p=$(runuser -u {E2E_USER} -- $env systemctl --user show-environment 2>/dev/null "
    "| sed -n 's/^DCONF_PROFILE=//p'); "
    f"v=$(runuser -u {E2E_USER} -- $env ${{p:+DCONF_PROFILE=$p}} gsettings get "
    "org.gnome.desktop.a11y.applications screen-reader-enabled 2>&1); "
    '[ "$v" = true ] && break; sleep 5; done; echo "gsettings=$v"; echo "dconf-profile=$p"; '
    'if [ -e "$home/.local/state/tunaos/first-login-accessibility.done" ]; '
    'then echo "first-login-done=yes"; else echo "first-login-done=no"; fi; '
    f'echo "atspi=$(runuser -u {E2E_USER} -- $env busctl --user get-property '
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


# The guest probe of stage 5: is GDM up, the accounts it lists, the names of
# the running processes (to find the greeter), and the LightDM configuration in
# the order LightDM reads it (the last value of a key wins).
GREETER_PROBE = (
    "systemctl is-active gdm.service; getent passwd; echo '--- processes'; ps -eo comm=; "
    "echo '--- lightdm.conf'; cat /usr/share/lightdm/lightdm.conf.d/*.conf "
    "/etc/xdg/lightdm/lightdm.conf.d/*.conf /etc/lightdm/lightdm.conf.d/*.conf "
    "/etc/lightdm/lightdm.conf 2>/dev/null; true"
)


# LightDM's sections that set the greeter of seat0.
LIGHTDM_SEAT_SECTIONS = ("Seat:*", "Seat:seat0", "SeatDefaults")


def lightdm_hides_users(conf):
    """True when LightDM's configuration (GREETER_PROBE text) sets greeter-hide-users=true.

    Debian ships /usr/share/lightdm/lightdm.conf.d/01_debian.conf with
    greeter-hide-users=true. lightdm-gtk-greeter then opens on an empty user
    name entry above the password entry: on flounder:xfce and
    flounder-sid:xfce (run 47052226564, usb-5-login.png) the password went into
    it and lightdm.log read "Greeter start authentication for
    tunae2epassword25". Fedora's configuration does not set the key and the
    greeter opens on a user list with the password entry focused (bonito:xfce,
    same run, usb-5-greeter.png).
    """
    section, hide = "", False
    for line in conf.splitlines():
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            continue
        key, sep, value = line.partition("=")
        if sep and section in LIGHTDM_SEAT_SECTIONS and key.strip() == "greeter-hide-users":
            hide = value.strip().lower() in ("true", "1", "yes")
    return hide


def greeter_asks_user_name(probe):
    """True when the running greeter opens on a user name entry: GREETER_PROBE text.

    The evidence is the guest's own state, not a list of greeter names:
    - gtkgreet has no user list at all. On yellowfin:xfce (run 46775854481,
      usb-5-greeter.png) it showed "Username:" and took the password as the
      user name (tunaOS#5280).
    - Any LightDM greeter hides the user list when LightDM's configuration
      sets greeter-hide-users=true (lightdm_hides_users).
    `ps -eo comm=` cuts names to 15 characters (lightdm-gtk-greeter reads
    lightdm-gtk-gre), so only the LightDM daemon is matched, not its greeter.
    """
    _, _, rest = probe.partition("--- processes")
    processes, _, conf = rest.partition("--- lightdm.conf")
    names = {line.strip() for line in processes.splitlines()}
    if "gtkgreet" in names:
        return True
    return "lightdm" in names and lightdm_hides_users(conf)


# The middle of the screen, where the DMS greeter draws its card and its user
# list: (left, top, width, height). On a busy wallpaper a read of the whole
# screen is noise: albacore:niri and bonito-rawhide:niri (run 47052226564,
# usb-5-greeter.png) read "4 © Cy Ls ..." and no "Select user...", and the
# contrast read (FORM_FILTER) read no more. A read of this part finds it on
# all four greeter pictures of both cells (tunaOS#5380).
GREETER_CARD = (SCREEN_W // 4, SCREEN_H * 3 // 8, SCREEN_W // 2, SCREEN_H // 2)


def greeter_word(png, match):
    """The first OCR word of the picture for which match(words, i) is true, or None.

    A read of the whole screen first, then of GREETER_CARD.
    """
    for region in (None, GREETER_CARD):
        found = ocr_fallback.words(png) if region is None else ocr_fallback.words(png, region=region)
        hit = match(found)
        if hit is not None:
            return hit
    return None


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


def other_seat_sessions(listing):
    """Ids of the sessions on seat0 that belong to neither the installed user nor the display manager.

    `loginctl list-sessions --no-legend` rows: SESSION UID USER SEAT ... A
    Brussels install autologins the image's own "XFCE User" (run 46065150653,
    usb-5-login.png) next to the account the installer made.
    """
    out = []
    for line in listing.splitlines():
        fields = line.split()
        if len(fields) > 5 and fields[3] == "seat0" and fields[5] == "user" and fields[2] != E2E_USER:
            out.append(fields[0])
    return out


def gdm_user_rank(passwd):
    """Position of the test user among the accounts GDM lists, by uid.

    `getent passwd` text after the `systemctl is-active` line. GDM lists the
    people (uid 1000 and up, with a login shell) and puts the one that logged
    in last first, which on a first boot is nobody: the order is the uid's.
    """
    people = []
    for line in passwd.splitlines():
        fields = line.split(":")
        if len(fields) < 7 or not fields[2].isdigit():
            continue
        uid = int(fields[2])
        if 1000 <= uid < 60000 and not fields[6].endswith(("nologin", "false")):
            people.append((uid, fields[0]))
    names = [name for _, name in sorted(people)]
    return names.index(E2E_USER) if E2E_USER in names else 0


def pick_gdm_user(shot, qmp, rank):
    """Select the RANK-th row of GDM's user list with the keys, then show the password entry."""
    for _ in range(rank):
        qmp.send_keys("down")
    qmp.send_keys("ret")
    time.sleep(3)
    shot("5-greeter-user")


def greeter_lists_users(png):
    """True when the screen is a GDM user list ("Not listed?" under the rows).

    brussels:xfce no-TPM CD lane (run 46229607390, cdrom-5-login.png): nobody
    was logged in, the list held "XFCE User" and "tester", and the driver typed
    the password into the first row.
    """
    if png is None or not ocr_fallback.ocr_available():
        return False
    return ocr_fallback.label_at(ocr_fallback.words(png), "Not", "listed?") is not None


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


def tpm_row(found):
    """The center of the "TPM" choice when the encryption page is in passphrase mode, or None.

    The niri frontend opens its encryption page on "Passphrase" with the
    entries showing ("Enter passphrase"), even with a TPM (karnataka pod,
    medium run 45828155977). The rows are "Passphrase", "TPM" and
    "TPM + passphrase": the TPM row is the "TPM" word with no "+" beside it.
    """
    if "enter passphrase" not in ocr_fallback.page_text(found):
        return None
    for word in found:
        if word[0] == "TPM" and not any(o[0] == "+" and abs(o[2] - word[2]) <= 8 for o in found):
            return word[1] + word[3] // 2, word[2] + word[4] // 2
    return None
