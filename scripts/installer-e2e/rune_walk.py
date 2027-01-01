#!/usr/bin/env python3
"""Install through the Rune installer of a booted live ISO (tunaOS#6612).

Usage: rune_walk.py MONITOR_SOCK OUTDIR [--ssh-port 2222] [--timeout 2400]

The frontend is a release Flatpak, so it has no self-driving test mode. This
reads its AT-SPI tree over SSH (atspi_dump_guest.py, run in the live session),
presses what a person would press through AT-SPI, and types through the QEMU
monitor. It never calls fisherman itself: the install is the frontend's own.
It needs a dev ISO (SSH) with python3-gi, and exits 0 on the last page of a
successful install.
"""

from __future__ import annotations

import argparse
import json
import shlex
import socket
import subprocess
import sys
import time
from pathlib import Path

from atspi_match import TARGET_RE, is_sensitive, is_showing, norm, text_of

APP_ID = "org.tunaos.InstallerXfce"
ACCOUNT = {
    "full name": "Rune Test",
    "username": "runetest",
    "password": "e2e-password",
    "confirm password": "e2e-password",
    "computer name": "rune-xfce",
}
BUTTON_ROLES = ("button", "push button", "toggle button")
ENTRY_ROLES = ("entry", "text", "password text")
ROW_ROLES = ("list item", "radio button", "table row")
# Buttons that never take the wizard forward.
NOT_NEXT = {
    "back", "credits", "show passwords", "hide passwords", "details", "cancel", "close",
    "minimize", "maximize", "network settings", "recheck", "filesystem",
}
# A button of a page that the install cannot go on from.
DEAD_ENDS = ("try again", "continue anyway", "power off")
# The frontend's Flatpak has a home of its own; `install.log` has what fisherman said.
APP_HOME = f'"$HOME"/.var/app/{APP_ID}'
INSTALLER_LOG = f"cat /tmp/rune-installer.log; cat {APP_HOME}/.local/state/tuna-installer/install.log"
# What else says why an install failed: file name in OUTDIR, command in the guest.
FAILURE_LOGS = {
    "guest-recipe": "sudo -n cat /etc/bootc-installer/recipe.json",
    "guest-live-source": "cat /etc/tunaos/live-source.json",
    "guest-media-input": "sudo -n ls -la /etc/bootc-installer /run/fisherman; sudo -n cat /etc/bootc-installer/media-input.json",
    "guest-store": "findmnt /var/lib/superiso-store; sudo -n ls -la /var/lib/superiso-store /var/lib/superiso-store/overlay-images",
    "guest-podman-images": "sudo -n podman images --all --digests",
    "guest-journal": "sudo -n journalctl -b --no-pager | grep -i fisherman | tail -n 500",
}


def next_action(nodes, memo):
    """What a person does on this page: (verb, node, text).

    `memo` holds what was chosen or typed already, so that a page is not
    filled in again on the next look.
    """
    showing = [n for n in nodes if is_showing(n)]
    buttons = [n for n in showing if n["role"] in BUTTON_ROLES]
    names = [norm(n["name"]) for n in buttons]
    for dead in DEAD_ENDS:
        if dead in names:
            words = " | ".join(n["name"] for n in showing if n["name"])
            return ("fail", f"the installer shows {dead!r}: {words[:600]}")
    if "not now" in names:
        return ("done",)
    # The question before the erase counts down, and is over the page.
    for button, name in zip(buttons, names):
        if name.startswith("erase everything"):
            return ("press", button) if is_sensitive(button) else ("wait",)
    for entry in showing:
        label = norm(entry["name"])
        if entry["role"] not in ENTRY_ROLES or label not in ACCOUNT or label in memo:
            continue
        memo.add(label)
        # The computer's name comes filled in.
        if label != "computer name" or not entry.get("text"):
            return ("type", entry, ACCOUNT[label])
    # A Rune list row is named with all its words, the disk's path among them.
    rows = [n for n in showing if n["role"] in ROW_ROLES]
    for key, matches in (("disk", TARGET_RE.search), ("encryption", lambda t: "no encryption" in t.lower())):
        row = next((r for r in rows if matches(text_of(r))), None)
        if row is not None and key not in memo:
            memo.add(key)
            return ("press", row)
    forward = [
        b for b, name in zip(buttons, names)
        if name not in NOT_NEXT and not name.startswith("try ")
    ]
    if forward and is_sensitive(forward[-1]):
        return ("press", forward[-1])
    return ("wait",)


def drop_bare_live_marker(guest, etc="/etc/bootc-installer"):
    """Remove `live-iso-mode` from a live session that has no media receipt.

    With the marker, fisherman requires `media-input.json` and else refuses
    with `local_source_unavailable`. customize-live.sh writes the marker on
    every live ISO, and `tacklebox build` writes no receipt. iso-e2e.sh does
    the same for its install.
    """
    marker, receipt = shlex.quote(f"{etc}/live-iso-mode"), shlex.quote(f"{etc}/media-input.json")
    script = f"if [ -e {marker} ] && [ ! -s {receipt} ]; then rm -f {marker} && echo dropped; fi"
    if guest.run("sudo -n sh -c " + shlex.quote(script), check=True).stdout.strip():
        print(f"no media-input.json: removed {etc}/live-iso-mode for this install", flush=True)


def collect_logs(guest, outdir, failed):
    """Copy the guest's logs to `outdir`. One that cannot be read loses no other."""
    wanted = {"rune-installer": INSTALLER_LOG}
    if failed:
        wanted.update(FAILURE_LOGS)
    for name, command in wanted.items():
        try:
            result = guest.run(command)
            text = result.stdout + result.stderr
        except (OSError, subprocess.SubprocessError) as error:
            text = f"{type(error).__name__}: {error}\n"
        (outdir / f"{name}.log").write_text(text)


def keys_for(text):
    """QEMU `sendkey` names for `text`, on the US layout of the live session."""
    named = {" ": "spc", "-": "minus"}
    return [named.get(c) or (f"shift-{c.lower()}" if c.isupper() else c) for c in text]


class Guest:
    """The live session over SSH, and the keyboard over the QEMU monitor."""

    def __init__(self, monitor, port, outdir):
        self.monitor, self.outdir = monitor, outdir
        self.ssh = [
            "sshpass", "-p", "live", "ssh", "-p", str(port), "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR", "liveuser@127.0.0.1",
        ]

    def run(self, command, stdin=None, check=False):
        return subprocess.run(self.ssh + [command], input=stdin, capture_output=True, text=True, timeout=120, check=check)

    def session(self, *words):
        """Run `words` with the environment of the Xfce session: it has a bus of its own."""
        script = (
            'mapfile -d "" E </proc/"$(pgrep -u liveuser -o xfce4-session)"/environ && '
            'exec env -i "${E[@]}" ' + shlex.join(words)
        )
        return self.run("bash -c " + shlex.quote(script))

    def start(self):
        """Turn accessibility on, then start the installer anew so it is on the bus."""
        source = Path(__file__).with_name("atspi_dump_guest.py").read_text()
        self.run("cat >/tmp/atspi_dump_guest.py", stdin=source, check=True)
        for prop in ("IsEnabled", "ScreenReaderEnabled"):
            self.session(
                "gdbus", "call", "--session", "--dest", "org.a11y.Bus", "--object-path", "/org/a11y/bus",
                "--method", "org.freedesktop.DBus.Properties.Set", "org.a11y.Status", prop, "<true>",
            ).check_returncode()
        self.session("flatpak", "kill", APP_ID)
        time.sleep(3)
        self.session("sh", "-c", f"setsid -f flatpak run {APP_ID} >/tmp/rune-installer.log 2>&1").check_returncode()

    def dump(self):
        result = self.session("python3", "/tmp/atspi_dump_guest.py", "dump", "installer")
        try:
            return json.loads(result.stdout or "[]")
        except ValueError:
            print(f"dump: {result.stderr.strip()[-400:]}", flush=True)
            return []

    def atspi(self, verb, node):
        return self.session("python3", "/tmp/atspi_dump_guest.py", verb, "installer", node["path"]).returncode == 0

    def hmp(self, command):
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as monitor:
            monitor.settimeout(10)
            monitor.connect(self.monitor)
            monitor.recv(65536)
            monitor.sendall(command.encode() + b"\n")
            monitor.recv(65536)
            time.sleep(0.1)

    def key(self, name):
        self.hmp(f"sendkey {name}")

    def screenshot(self, name):
        self.hmp(f"screendump {(self.outdir / name).resolve()}.ppm")

    def focus(self, node):
        """Give `node` the keyboard: through AT-SPI, else with Tab."""
        def focused():
            return any(n["path"] == node["path"] and "focused" in n["states"] for n in self.dump())

        self.atspi("focus", node)
        for _ in range(40):
            if focused():
                return True
            self.key("tab")
        return False

    def press(self, node, by_key):
        if not by_key and self.atspi("press", node):
            return
        if self.focus(node):
            self.key("spc")


def walk(guest, timeout, poll=3.0, stall=20):
    """Drive the wizard to its last page. Returns None, or why it did not get there."""
    memo, last, same, page = set(), None, 0, 0
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        nodes = guest.dump()
        seen = [(n["role"], n["name"], n["states"]) for n in nodes if is_showing(n)]
        installing = any(n["role"] == "progress bar" and is_showing(n) for n in nodes)
        if seen != last:
            last, same, page = seen, 0, page + 1
            guest.screenshot(f"rune-{page:02d}")
            (guest.outdir / f"rune-{page:02d}.json").write_text(json.dumps(nodes, indent=1))
        elif not installing:
            same += 1
        if same >= 3 * stall:
            return f"the page did not change: see rune-{page:02d}.json"
        # A page that stays: the AT-SPI action did nothing, so use the keys.
        if same and same % stall == 0:
            memo.clear()
        action = next_action(nodes, memo) if nodes else ("wait",)
        if action[0] == "done":
            guest.screenshot("rune-done")
            return None
        if action[0] == "fail":
            guest.screenshot("rune-failed")
            return action[1]
        if action[0] == "press":
            print(f"press {action[1]['role']} {action[1]['name']!r}", flush=True)
            guest.press(action[1], by_key=same >= stall)
        elif action[0] == "type":
            print(f"type into {action[1]['name']!r}", flush=True)
            if not guest.focus(action[1]):
                return f"no keyboard focus for {action[1]['name']!r}"
            for key in ["ctrl-a", *keys_for(action[2])]:
                guest.key(key)
        time.sleep(poll)
    guest.screenshot("rune-timeout")
    return f"no last page within {timeout}s"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("monitor")
    parser.add_argument("outdir", type=Path)
    parser.add_argument("--ssh-port", type=int, default=2222)
    parser.add_argument("--timeout", type=int, default=2400)
    args = parser.parse_args(argv)
    args.outdir.mkdir(parents=True, exist_ok=True)
    guest = Guest(args.monitor, args.ssh_port, args.outdir)
    why = "the walk did not finish"
    try:
        drop_bare_live_marker(guest)
        guest.start()
        why = walk(guest, args.timeout)
    finally:
        collect_logs(guest, args.outdir, failed=why is not None)
    if why:
        print(f"::error::{why}")
        return 1
    print("The Rune installer reported a finished install.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
