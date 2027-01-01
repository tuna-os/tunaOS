"""Guest-side probes, pixel checks and verdict helpers for the installer e2e run.

Split out of run_e2e.py (tunaOS#5052); the function bodies are unchanged.
run_e2e.py re-exports every name, so `run_e2e.<name>` still resolves.
"""

from __future__ import annotations

import collections
import json
import re
import shlex
import shutil
import subprocess
from pathlib import Path

import ocr_fallback

SCREEN_W, SCREEN_H = 1280, 800

# What the PICTURE of a Pantheon desktop holds (gurnard:pantheon run 46122173243:
# wallpaper and a lone '+', every shell process running). The top bar shows the
# clock of wingpanel-indicator-datetime; the dock shows its launchers as coloured
# icons on a translucent grey panel. The dock is the GTK4 io.elementary.dock: its
# AT-SPI tree names no launcher (run 46167189245: one node, "!", beside five icons
# on the screen), so the launchers are counted in the pixels.
MIN_DOCK_LAUNCHERS = 3
DOCK_BAND_TOP = 0.89  # the dock sits in the bottom 11% of the screen


def _panel(r, g, b):
    return max(r, g, b) >= 110 and max(r, g, b) - min(r, g, b) <= 30


def _icon(r, g, b):
    return max(r, g, b) >= 120 and max(r, g, b) - min(r, g, b) >= 70


def _runs(flags, gap, width):
    """(start, end) of runs of True in flags, bridging gaps shorter than `gap`
    and keeping runs at least `width` wide."""
    runs, start, last, idle = [], None, 0, 0
    for i, flag in enumerate([*flags, *([False] * (gap + 1))]):
        if flag:
            start = i if start is None else start
            last, idle = i, 0
        elif start is not None:
            idle += 1
            if idle >= gap:
                if last - start + 1 >= width:
                    runs.append((start, last))
                start = None
    return runs


def dock_icon_count(png):
    """Launcher icons on the dock panel of the screenshot: coloured blobs inside
    the widest grey band of the bottom strip. 0 when there is no dock, None when
    there is no ffmpeg to read the pixels."""
    if not shutil.which("ffmpeg"):
        return None
    try:
        header = Path(png).read_bytes()[16:24]
        width, height = int.from_bytes(header[:4], "big"), int.from_bytes(header[4:], "big")
        top = int(height * DOCK_BAND_TOP)
        band = height - top
        raw = subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-i", str(png), "-vf", f"crop={width}:{band}:0:{top},format=rgb24",
             "-f", "rawvideo", "-"],
            check=True, capture_output=True, timeout=60,
        ).stdout
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
        return None
    if len(raw) != width * band * 3:
        return None
    pixels = [raw[i:i + 3] for i in range(0, len(raw), 3)]
    columns = [pixels[x::width] for x in range(width)]
    grey = [sum(_panel(*c) for c in col) >= 4 for col in columns]
    panels = _runs(grey, 20, 1)
    if not panels:
        return 0
    left, right = max(panels, key=lambda r: r[1] - r[0])
    coloured = [sum(_icon(*c) for c in columns[x]) >= 6 for x in range(left, right + 1)]
    return len(_runs(coloured, 6, 10))


def top_bar_clock(png):
    """True when the top strip of the screenshot reads a clock, False when it
    does not, None when there is no OCR or no ffmpeg to say."""
    if not ocr_fallback.ocr_available() or not shutil.which("ffmpeg"):
        return None
    # The whole strip first. marlin:pantheon (installer run 47546954639, both
    # boots): over that wallpaper's stars the whole strip read as noise, though
    # the picture shows "Sat, Dec 5 17:59". Then the centred clock alone,
    # inverted to dark on light: it reads the time there, and still nothing on
    # the wallpaper-and-'+' picture of run 46122173243.
    reads = (("topbar", "crop=iw:40:0:0,scale=iw*3:-1,format=gray"),
             ("topbar-centre", "crop=iw*0.4:30:iw*0.3:0,scale=iw*3:-1,format=gray,negate"))
    for suffix, crop in reads:
        strip = Path(png).with_name(Path(png).stem + f"-{suffix}.png")
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", str(png), "-vf", crop, str(strip)],
                check=True, timeout=60,
            )
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
            return None
        if re.search(r"\b\d{1,2}[:.]\d{2}\b", ocr_fallback.ocr_text(strip, psm="7")):
            return True
    return False


# Rows inside cosmic-panel's bar, above and below its text. In run 50838111534
# at least 98% of each was the bar's colour on yellowfin:cosmic, and at most 5%
# of each was one colour on sailfin:cosmic, which showed only its wallpaper.
PANEL_ROWS = (1, 3, 5, 29)
PANEL_SHARE = 0.75
PANEL_HEIGHT = 32
PANEL_EDGE_FULL = 0.95


def cosmic_panel(png):
    """True when a bar spans the top of the screenshot, False when it does not,
    None when the picture cannot be read."""
    try:
        raw = ocr_fallback.raw_rgb(png) if png else b""
    except (subprocess.SubprocessError, OSError):
        return None
    if len(raw) != SCREEN_W * SCREEN_H * 3:
        return None

    def row(y):
        return raw[y * SCREEN_W * 3:(y + 1) * SCREEN_W * 3]

    # The median of the first row: the bar's colour, whatever the theme.
    bar = [sorted(row(PANEL_ROWS[0])[channel::3])[SCREEN_W // 2] for channel in range(3)]

    def spans(tolerance):
        return all(
            sum(all(abs(r[i + c] - bar[c]) <= tolerance for c in range(3)) for i in range(0, len(r), 3))
            >= SCREEN_W * PANEL_SHARE
            for r in map(row, PANEL_ROWS)
        )

    if spans(6):
        return True
    # A translucent bar shows the wallpaper through it (bonito-rawhide:cosmic,
    # run 51954301733: 57-61% of each row within 6, 99% within 18). A looser
    # match alone also takes a dark wallpaper (the greeter of that run, 98%),
    # so the bar must also end in a sharp edge: 100% of the columns there, 2%
    # on the greeter.
    last, below = row(PANEL_HEIGHT - 1), row(PANEL_HEIGHT)
    edge = sum(max(abs(last[i + c] - below[i + c]) for c in range(3)) > 12 for i in range(0, len(last), 3))
    if edge >= SCREEN_W * PANEL_SHARE and spans(18):
        return True
    # A bright wallpaper shows through more (grouper:cosmic, run 53136027241:
    # 58-63% of each row within 18, 86-88% within 40). A match that loose needs
    # the edge on nearly every column: 100% there, 2% on the greeter.
    return edge >= SCREEN_W * PANEL_EDGE_FULL and spans(40)


SSH_TIMEOUT = 600


STAMP_TIMEOUT = 300


PAGE_TIMEOUT = 600


def ssh_base(ssh_port, key_path, user="liveuser"):
    """Base SSH argv to the guest (BatchMode: never prompt in CI)."""
    return [
        "ssh",
        "-p",
        str(ssh_port),
        "-i",
        str(key_path),
        "-o",
        "StrictHostKeyChecking=no",
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=10",
        f"{user}@127.0.0.1",
    ]


# The account the first-boot setup makes (and the login the harness drives).
E2E_USER, E2E_PASSWORD = "tester", "tunae2epassword25"


# Runs a command as a user, from root over SSH. freedesktop-sdk builds
# util-linux with -Dbuild-runuser=disabled, so the BuildStream images
# (ohio:tuna) have no runuser: stage 5's AT-SPI dump got "runuser: command not
# found" and the first-boot app was never driven (run 48678087627). setpriv
# comes from the same util-linux on those images.
AS_USER = (
    'as_user() { u_="$1"; shift; if command -v runuser >/dev/null 2>&1; '
    'then runuser -u "$u_" -- "$@"; else setpriv --reuid="$u_" --regid="$(id -g "$u_")" '
    '--init-groups --reset-env -- "$@"; fi; }; '
)


# Why the first login did not start a session (gurnard:pantheon run 46112524928:
# the greeter showed "Tester" and stayed after the password). Printed over SSH to
# the installed system: sessions, the account and the TYPE of its password hash
# (the first four characters, never the hash), the home directory, the display
# manager and PAM journal, the greeter logs, SELinux denials and the session
# error log of the user.
LOGIN_DIAGNOSTICS = (
    "echo '--- sessions'; loginctl list-sessions --no-legend 2>&1; "
    f"echo '--- account'; getent passwd {E2E_USER} 2>&1; "
    f"getent shadow {E2E_USER} 2>&1 | cut -d: -f2 | cut -c1-4; "
    f"ls -ld /var/home/{E2E_USER} /home/{E2E_USER} 2>&1; "
    "echo '--- display manager'; "
    "journalctl -b --no-pager -o short-monotonic -u lightdm -u gdm -u sddm 2>&1 | tail -n 60; "
    "echo '--- greeter logs'; ls /var/log/lightdm 2>&1; "
    "tail -n 40 /var/log/lightdm/lightdm.log /var/log/lightdm/seat0-greeter.log "
    "/var/log/lightdm/x-0-greeter.log /var/log/lightdm/seat0-greeter-session.log 2>&1; "
    # lightdm rotates its logs to *.old when it restarts. After a failed login
    # systemd restarts lightdm.service, so the log of the failed session is the
    # .old one (bonito:xfce run 47052226564 had only the new greeter's log).
    "tail -n 80 /var/log/lightdm/lightdm.log.old /var/log/lightdm/seat0-greeter.log.old "
    "/var/log/lightdm/x-0.log.old 2>&1; "
    # A hostname change after X started breaks the X authority of the session
    # (bonito:xfce run 47052226564: bonito became ip-10-0-2-15.ec2.internal).
    "echo '--- hostname'; hostnamectl 2>&1 | head -n 4; "
    "journalctl -b --no-pager -o short-monotonic 2>&1 | grep -iE 'hostname|hostnamed' | tail -n 20; "
    # accounts-daemon logs the adduser and useradd it runs (flounder-sid run
    # 47052226564: "Failed to run adduser: Child process exited with code 71").
    "echo '--- accounts-daemon'; "
    "journalctl -b --no-pager -o short-monotonic -u accounts-daemon 2>&1 | tail -n 40; "
    "echo '--- auth'; "
    "journalctl -b --no-pager -o short-monotonic 2>&1 | grep -iE 'pam_|unix_chkpwd|accounts-daemon|lightdm.*(auth|login|session)|authentication' | tail -n 40; "
    "echo '--- selinux'; getenforce 2>&1; ausearch -m avc,user_avc -ts boot 2>&1 | tail -n 20; "
    f"echo '--- session errors'; tail -n 40 /var/home/{E2E_USER}/.xsession-errors "
    f"/home/{E2E_USER}/.xsession-errors 2>&1; "
    "echo '--- keyboard'; localectl status 2>&1; "
    # Which session did lightdm start, and from which configuration (gurnard:pantheon
    # run 46118111450: the user session ended at once with no DISPLAY).
    "echo '--- lightdm session choice'; "
    "grep -nE 'Greeter requests|Starting session|Session pid=[0-9]+: (Started|Running)|Failed to find session|Wayland|wayland|Seat seat0: (Starting|Switching)' "
    "/var/log/lightdm/lightdm.log 2>&1 | tail -n 40; "
    "echo '--- lightdm config'; cat /etc/lightdm/lightdm.conf /etc/lightdm/lightdm.conf.d/*.conf "
    "/usr/share/lightdm/lightdm.conf.d/*.conf 2>&1 | grep -v '^#' | grep -v '^$' | head -n 60; "
    "lightdm --show-config 2>&1 | head -n 60; "
    "echo '--- session files'; ls -l /usr/share/xsessions /usr/share/wayland-sessions /etc/X11/Xsession /usr/etc/X11 2>&1; "
    "grep -H -E '^(Type|Exec|TryExec)=' /usr/share/xsessions/*.desktop /usr/share/wayland-sessions/*.desktop 2>&1; "
    "echo '--- user session defaults'; cat /var/lib/AccountsService/users/tester 2>&1; "
    f"cat /var/home/{E2E_USER}/.dmrc 2>&1; ls -ld /var/home /home 2>&1; "
    "echo '--- x server'; tail -n 25 /var/log/lightdm/x-0.log 2>&1; true"
)


# Does the account exist? getent exits 0 for yes and 2 for no.
ACCOUNT_PROBE = f"timeout 20 getent passwd {E2E_USER}"


# The short form of LOGIN_DIAGNOSTICS for an annotation: (label, command) in the
# order of use, because failed_lane_log.py shows only the start. The password
# line is the first four characters of the field, never the hash.
LOGIN_SUMMARY_FACTS = (
    ("seat0", "timeout 20 loginctl list-sessions --no-legend | grep -w seat0"),
    ("account", ACCOUNT_PROBE),
    ("password type", f"timeout 20 getent shadow {E2E_USER} | cut -d: -f2 | cut -c1-4"),
    ("home", f"timeout 20 ls -ld /home/{E2E_USER} /var/home/{E2E_USER} 2>&1"),
    ("nsswitch", "timeout 20 grep '^passwd' /etc/nsswitch.conf 2>&1"),
    ("account file", f"timeout 20 grep -ls '^{E2E_USER}:' /etc/passwd /var/lib/extrausers/passwd"),
    (
        "AccountsService",
        (
            "timeout 20 busctl call org.freedesktop.Accounts /org/freedesktop/Accounts "
            "org.freedesktop.Accounts ListCachedUsers 2>&1"
        ),
    ),
    ("gdm config", "timeout 20 grep -E '^[[:space:]]*(AutomaticLogin|InitialSetup)' /etc/gdm3/custom.conf 2>&1"),
)


# Printed last: the longest part. The root logins of this harness write pam_
# lines of sshd and systemd-user that would fill the tail, and so do the audit
# copies of each PAM step (run 51566245507).
LOGIN_SUMMARY_JOURNAL = (
    "journal, newest first",
    (
        "timeout 20 journalctl -b --no-pager -o short-monotonic 2>&1 | grep -E 'gdm|pam_' "
        "| grep -vE 'sshd|systemd-user.*user root| audit(\\[[0-9]+\\])?: ' | tail -n 8 | tac | cut -c1-200"
    ),
)


LOGIN_SUMMARY = "".join(
    f"out=$({command}); echo \"{label}: ${{out:-none}}\"; "
    for label, command in (*LOGIN_SUMMARY_FACTS, LOGIN_SUMMARY_JOURNAL)
)


# The facts of a btrfs seed medium (tunaOS#4908), one "@@ NAME" line before
# each. It only looks: seed_migrate_record migrates. medium-seed-zram runs
# in the initrd, so its unit can be gone after switch-root; the journal has it.
SEED_PROBE = (
    'r() { if [ "$(id -u)" = 0 ]; then "$@"; else sudo -n "$@"; fi; }; '
    "echo '@@ seed-dev'; cat /run/medium-seed-dev 2>/dev/null; "
    "echo '@@ seed-zram'; cat /run/medium-seed-zram 2>/dev/null; "
    "echo '@@ findmnt'; for m in /var /sysroot; do "
    'findmnt -n -o TARGET,SOURCE,FSTYPE,OPTIONS -T "$m" 2>&1; done; '
    "echo '@@ btrfs-show'; r btrfs filesystem show 2>&1; "
    "echo '@@ units'; systemctl show --no-pager -p Id,LoadState,ActiveState,SubState,Result,ConditionResult "
    "medium-seed-zram.service medium-live-root.service medium-migrate.socket 2>&1; "
    "echo '@@ journal'; r journalctl -b --no-pager -u medium-seed-zram -u medium-live-root 2>&1 | tail -30; "
    "echo '@@ check'; r /usr/libexec/medium-migrate-btrfs --check 2>&1; rc=$?; "
    "echo '@@ check-exit'; echo $rc"
)


def seed_facts(output):
    """{name: text} of the sections that SEED_PROBE printed."""
    facts, name = {}, None
    for line in output.splitlines():
        if line.startswith("@@ "):
            name = line[3:].strip()
            facts[name] = []
        elif name is not None:
            facts[name].append(line)
    return {name: "\n".join(lines).strip() for name, lines in facts.items()}


# The migration of --btrfs-migrate (tunaOS#4908). The guest script stops the
# call at MIGRATE_LIMIT; the SSH limit is for a guest that no longer answers.
MIGRATE_PROBE = Path(__file__).with_name("migrate_probe.sh").read_text()


MIGRATE_LIMIT = 1800


MIGRATE_SSH_LIMIT = MIGRATE_LIMIT + 300


MIGRATE_DIAGNOSTICS = (
    "echo '@@ journal'; sudo -n journalctl -b --no-pager -u medium-migrate.service -u fishermand.service 2>&1 | tail -n 120; "
    "echo '@@ kernel'; sudo -n journalctl -b -k --no-pager 2>&1 | grep -i btrfs | tail -n 50; true"
)


def migrate_replies(text):
    """(replies of Run, the other lines) of what the Varlink client printed."""
    replies, other = [], []
    for line in text.splitlines():
        # varlinkctl --more puts a record separator (0x1e) before each reply.
        line = line.strip("\x1e \t")
        try:
            reply = json.loads(line)
        except ValueError:
            reply = None
        if isinstance(reply, dict) and set(reply) == {"step", "progress"}:
            replies.append(reply)
        elif line:
            other.append(line)
    return replies, "\n".join(other)


def stats_devices(text):
    """The device names in the output of `btrfs device stats PATH`.

    That command opens only PATH. `btrfs filesystem show PATH` opens every btrfs
    mount and stops at one that another file system covers: "not a btrfs
    filesystem: /usr" hid a good root in run 51502784899. A missing device has
    no path, and its name is devid:N."""
    return re.findall(r"^\[(.*)\]\.write_io_errs\s", text, re.MULTILINE)


# Fewer values than this is a bar that stands still (tunaOS#6499). A root of
# 4 GiB gives seven: btrfs allocates the copy in chunks of 1 GiB at most.
MIGRATE_MOVES = 3


def progress_problems(values, what):
    """[] when the progress VALUES of the copy, in percent, moved while it ran."""
    between = sorted({v for v in values if isinstance(v, int) and 0 < v < 100})
    if len(between) >= MIGRATE_MOVES:
        return []
    return [f"the progress of {what} stands still: {between or 'no value'} between 0 and 100"]


def install_problems(facts):
    """What is wrong with the install that fishermand did; [] when it worked."""
    events = []
    for line in facts.get("install-events", "").splitlines():
        try:
            events.append(json.loads(line))
        except ValueError:
            pass  # The error of the client, which run-exit reports.
    # fishermand gives the copy 5 to 90 % of install_os and reports its edges
    # itself, so only what is well inside counts as a bar that moves.
    step = [e["overallPct"] for e in events if e.get("stepId") == "install_os" and "overallPct" in e]
    low, high = min(step, default=0), max(step, default=0)
    inside = [v for v in step if 10 < (v - low) * 100 / max(high - low, 1) < 85]
    problems = progress_problems(inside, "install_os")
    last = events[-1] if events else {}
    if last.get("event") != "complete":
        problems.append(f"the last event of the install is not complete: {json.dumps(last)[:500]}")
    # fishermand says this when the medium has no record of medium-live-undo.
    problems += [
        f"fishermand warns: {e['message']}" for e in events
        if e.get("event") == "warning" and "stay on the installed system" in (e.get("message") or "")
    ]
    try:
        handoff = json.loads(facts.get("handoff") or "{}")
    except ValueError:
        handoff = {}
    if handoff.get("mode") != "migrate" or handoff.get("sessionKeepsRunning") is not True:
        problems.append(f"the handoff did not keep the session: {handoff or 'no answer'}")
    return problems


def migrate_problems(facts, replies, output, sprout, by_fishermand=False):
    """The checks of the migration that failed, in words; [] when it worked."""
    if "problem" in facts:
        return [f"no migration started: {facts['problem']}"]
    problems = []
    status = facts.get("run-exit")
    if status in ("124", "137"):
        problems.append(f"Run did not end in {MIGRATE_LIMIT} s")
    elif status != "0":
        said = facts.get("install-events", "") if by_fishermand else output
        problems.append(f"Run exited {status or 'with no status'}: {said[-500:] or 'no message'}")
    last = replies[-1] if replies else None
    if by_fishermand:
        problems += install_problems(facts)
    elif last != {"step": "done", "progress": 100}:
        problems.append(f"the last reply is not step done at 100: {last}")
    else:
        problems += progress_problems([r["progress"] for r in replies if r["step"] == "copy"], "the copy step")
    devices = stats_devices(facts.get("devices-after", ""))
    if len(devices) != 1 or devices[0] not in facts.get("mapper", "").split():
        problems.append(
            f"the live root must have exactly one device, the target mapper; it has: {', '.join(devices) or 'none'}"
        )
    if f"/dev/zram{sprout.get('seed-zram')}" in devices:
        problems.append("the zram device is still in the live root")
    if sprout.get("seed-dev") in devices:
        problems.append("the seed is still in the live root")
    for name, what in (("sha", "the marker file has another sha256"), ("boot-id", "the boot_id changed")):
        before, after = facts.get(f"{name}-before"), facts.get(f"{name}-after")
        if not before or before != after:
            problems.append(f"{what}: {before or 'none'} before, {after or 'none'} after")
    if facts.get("write-exit") != "0":
        problems.append("a new file below /var cannot be written and synced")
    # The guest runs the finish step only after a Run that worked.
    if status == "0" and not by_fishermand and facts.get("finish-exit") != "0":
        problems.append(
            f"medium-migrate-finish exited {facts.get('finish-exit') or 'with no status'}: "
            f"{facts.get('finish', '')[-500:] or 'no message'}"
        )
    return problems


# The last word of the reboot probe: an answer without it was cut short.
REBOOT_PROBE_END = "complete"


REBOOT_PROBE_ATTEMPTS = 5


REBOOT_PROBE_PAUSE = 10


# Seconds. One attempt is longer than the sum of the limits inside the probe.
REBOOT_PROBE_ATTEMPT_LIMIT = 200


REBOOT_PROBE_LIMIT = 480


def reboot_probe(marker):
    """The command that reads the migrated system after its restart, as "@@ NAME" sections.

    It only looks. "btrfs-show", "btrfs-exit" and the sections after "sha" are
    not judged: they say why a judged one is wrong. No section may be named id, status or error, which
    are keys of the record."""
    return (
        f"m={shlex.quote(marker)}; "
        't() { timeout -k 2 "$@" 2>&1; }; '
        # An ls without -Z, or a path that is absent, takes the second form.
        'l() { timeout -k 2 5 ls -ldZ -- "$1" 2>/dev/null || t 5 ls -ld -- "$1"; }; '
        "echo '@@ cmdline'; cat /proc/cmdline; "
        "echo '@@ boot-id'; cat /proc/sys/kernel/random/boot_id; "
        "echo '@@ root-fstype'; t 5 findmnt -n -o FSTYPE /sysroot; "
        "stats=$(t 20 btrfs device stats /sysroot); rc=$?; "
        "echo '@@ devices'; echo \"$stats\"; "
        "echo '@@ devices-exit'; echo $rc; "
        "show=$(t 20 btrfs filesystem show --raw /sysroot); rc=$?; "
        "echo '@@ btrfs-show'; echo \"$show\"; "
        "echo '@@ btrfs-exit'; echo $rc; "
        "echo '@@ chain'; for d in $(echo \"$stats\" | sed -n 's/^\\[\\(.*\\)\\]\\.write_io_errs .*/\\1/p'); do "
        't 10 lsblk -nrspo NAME,TYPE,FSTYPE,UUID "$d"; done; '
        'out=$(t 20 sha256sum -- "$m"); rc=$?; sum=; [ $rc != 0 ] || { sum=${out%% *}; out=; }; '
        "echo '@@ sha'; echo \"$sum\"; "
        "echo '@@ marker-exit'; echo $rc; "
        "echo '@@ marker-error'; echo \"$out\"; "
        # A copy in another directory: the live /var was not the installed one.
        "echo '@@ marker-found'; t 20 find /sysroot/ostree/deploy -maxdepth 6 -name \"${m##*/}\" -print | head -n 5; "
        "echo '@@ user'; t 5 id; "
        # medium-live-undo must have removed the live session (tunaOS#4908).
        "echo '@@ live-left'; grep -lE '^liveuser:' /etc/passwd /etc/shadow /etc/group 2>/dev/null; "
        "grep -rlsw liveuser /etc --exclude='*-'; "
        "for f in /etc/sudoers.d/medium-live /var/home/liveuser /var/lib/medium-live/undo; do "
        '[ ! -e "$f" ] || echo "$f"; done; '
        # What an install by fishermand gives the person (--fishermand-install).
        f"echo '@@ account'; getent passwd {E2E_USER}; id -nG {E2E_USER} 2>&1; "
        f"echo '@@ account-password'; printf '%s\\0' {E2E_PASSWORD} | t 10 unix_chkpwd {E2E_USER} nullok; echo $?; "
        f"echo '@@ account-file'; f=/var/home/{E2E_USER}/'Live session/Documents/letter.txt'; "
        'stat -c %U "$f" 2>&1; cat "$f" 2>&1; '
        "echo '@@ account-settings'; cat /etc/hostname 2>&1; grep ^LANG= /etc/locale.conf 2>&1; readlink /etc/localtime; "
        "echo '@@ live-undo'; t 5 systemctl show -p Result --value medium-live-undo.service; "
        "t 10 journalctl -b --no-pager -o cat -u medium-live-undo.service | tail -n 30; "
        "echo '@@ path'; echo \"$PATH\"; "
        "echo '@@ selinux'; if command -v getenforce >/dev/null; then t 5 getenforce; else echo 'no getenforce'; fi; "
        "echo '@@ mounts'; for p in /sysroot /var /var/tmp; do "
        't 5 findmnt -n -o TARGET,SOURCE,FSTYPE,OPTIONS -T "$p"; done; '
        "echo '@@ files'; l \"$m\"; l /var/tmp; for f in /var/tmp/medium-migrate-marker.*; do "
        '[ ! -e "$f" ] || [ "$f" = "$m" ] || l "$f"; done; '
        "echo '@@ system-state'; t 5 systemctl is-system-running; "
        # Journal lines start with "[" in this format; the errors of
        # journalctl itself do not, and stay in.
        "echo '@@ journal'; t 10 journalctl -b --no-pager -o short-monotonic "
        "| grep -iE 'btrfs|avc:|^[^[ ]' | tail -n 20 | cut -c1-300; "
        f"echo '@@ end'; echo {REBOOT_PROBE_END}"
    )


def last_section(facts):
    return next(reversed(facts), "none")


def short_hash(value):
    return (value or "none")[:12]


def reboot_summary(facts, probe, migrated):
    """The short facts of a failed restart, most useful first: failed_lane_log.py shows only the start."""
    if not probe:
        return "probe: not run"

    def said(name, limit=200):
        return "; ".join(facts.get(name, "").split("\n"))[:limit] or "none"

    devices = stats_devices(facts.get("devices", ""))
    devices_exit = facts.get("devices-exit") or "not read"
    return "\n".join((
        f"probe: {probe['attempts']} attempts, SSH status {probe['ssh-status']}, last section {last_section(facts)}",
        f"devices: {', '.join(devices)[:200] or 'none'}; exit {devices_exit}"
        + ("" if devices_exit == "0" else f": {said('devices')}"),
        f"chain: {said('chain', 300)}",
        (
            f"marker: exit {facts.get('marker-exit') or 'not read'}: {said('marker-error')}; "
            f"sha256 {short_hash(migrated.get('sha-before'))} live, {short_hash(facts.get('sha'))} now"
        ),
        f"marker found at: {said('marker-found', 300)}",
        f"live mounts: {'; '.join(migrated.get('live-mounts', '').split(chr(10)))[:300] or 'none'}",
        f"SELinux: {said('selinux')}",
        f"mounts now: {said('mounts', 400)}",
        f"btrfs filesystem show: exit {facts.get('btrfs-exit') or 'not read'}",
    ))


def account_problems(facts):
    """What the installed system lacks of the choices that fishermand got."""
    problems = []
    account = facts.get("account", "").split("\n")
    if not account[0].startswith(f"{E2E_USER}:"):
        return [f"there is no account {E2E_USER}: {account[0] or 'no answer'}"]
    if not {"wheel", "sudo"} & set(account[-1].split()):
        problems.append(f"the account is no administrator: {account[-1]}")
    if facts.get("account-password", "").split("\n")[-1] != "0":
        problems.append(f"the account does not take its password: {facts.get('account-password') or 'no answer'}")
    if facts.get("account-file") != f"{E2E_USER}\nsaved in the live session":
        problems.append(f"the file saved in the live session is not with the account: {facts.get('account-file') or 'no answer'}")
    settings = facts.get("account-settings", "")
    for want in ("tunae2e", "LANG=en_GB.UTF-8", "Europe/Berlin"):
        if want not in settings:
            problems.append(f"the installed system has no {want}: {settings or 'no answer'}")
    return problems


def seed_reboot_problems(facts, migrated):
    """The checks of the restart that failed, in words; [] when it worked."""
    problems = account_problems(facts) if migrated.get("installer") == "fishermand" else []
    cmdline = facts.get("cmdline", "").split()
    if not cmdline:
        problems.append("the kernel command line was not read")
    elif "tunaos.live" in cmdline:
        problems.append("this is still the live system: tunaos.live is on the kernel command line")
    if facts.get("root-fstype") != "btrfs":
        problems.append(f"/sysroot is {facts.get('root-fstype') or 'not read'}, not btrfs")
    stats = facts.get("devices", "")
    devices = stats_devices(stats)
    if len(devices) != 1 or facts.get("devices-exit") != "0":
        problem = f"the root must have exactly one device; it has: {', '.join(devices) or 'none'}"
        if facts.get("devices-exit") != "0":
            errors = "; ".join(line for line in stats.splitlines() if not line.startswith("["))
            problem += f" (btrfs exit {facts.get('devices-exit') or 'not read'}: {errors[:200] or 'no message'})"
        problems.append(problem)
    # The seed left with the medium: were it still a device, it would have no path.
    if any(device.startswith("devid:") for device in devices) or "missing" in stats:
        problems.append("btrfs says that a device of the root is missing")
    if any(device.startswith("/dev/zram") for device in devices):
        problems.append("a zram device is still in the root")
    chain = [line.split() for line in facts.get("chain", "").splitlines() if line.strip()]
    luks = migrated.get("luks-uuid")
    if not (luks and chain and "crypt" in chain[0] and any(c[-2:] == ["crypto_LUKS", luks] for c in chain)):
        problems.append(f"the root is not on the LUKS volume {luks or '(no UUID read)'} of the migration")
    left = facts.get("live-left")
    if left is None:
        problems.append("the leftovers of the live session were not read")
    elif left:
        problems.append(f"the live session is still on the disk: {', '.join(dict.fromkeys(left.split(chr(10))))}")
    if not facts.get("boot-id") or facts["boot-id"] == migrated.get("boot-id-before"):
        problems.append(f"the boot_id does not show a restart: {facts.get('boot-id') or 'none'}")
    if not facts.get("sha") or facts["sha"] != migrated.get("sha-before"):
        problems.append(
            f"the file written live has another sha256: {short_hash(migrated.get('sha-before'))} live, "
            f"{short_hash(facts.get('sha'))} now"
        )
    return problems


TPM_ASKED = "the system asked for the disk passphrase: the TPM did not unlock the disk"


def picture_words(png):
    """The OCR words of a picture, at most 200 characters; never raises."""
    if png is None:
        return "no picture"
    try:
        return ocr_fallback.page_text(ocr_fallback.words(png))[:200] or "none"
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        return f"not read: {exc}"[:200]


# The processes that make a desktop of its environment, by flavor. A session of
# the user with only the compositor is wallpaper (gurnard:pantheon run
# 46122173243: gala and a lone '+', no wingpanel, no dock). Matched against the
# full command lines of the user's processes.
# brussels:xfce run 46211400923 passed stage 6 with GNOME Shell on the screen
# (tester's installed session was GNOME's, the tour dialog showing): an XFCE
# cell needs the XFCE panel.
# sailfin:cosmic run 47052226564 passed stage 6 with only the wallpaper on the
# screen (usb-6-desktop-status.png): no top panel, no dock. cosmic-panel draws
# both (yellowfin:cosmic of the same run: "Workspaces", "Applications", the
# clock and the dock).
SHELL_PROCESSES = {
    "pantheon": ("io.elementary.wingpanel", "io.elementary.dock"),
    "xfce": ("xfce4-panel",),
    "xfce-nvidia": ("xfce4-panel",),
    "cosmic": ("cosmic-panel",),
    "cosmic-hwe": ("cosmic-panel",),
    "cosmic-nvidia": ("cosmic-panel",),
}


# A login over SSH may get no logind session, and then no XDG_RUNTIME_DIR:
# tromso:kde's sshd registers none (run 48680910185: `loginctl` listed only
# the autologin session, "$XDG_RUNTIME_DIR not defined"), so the stamp lookup
# read /tuna-installer-ready and stage 1 failed with the installer running.
# Every command that reads the user's runtime dir starts with this.
RUNTIME_DIR = 'export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"; '


# What the user's session says when its shell did not start.
SHELL_DIAGNOSTICS = (
    AS_USER +
    f"echo '--- processes'; ps -u {E2E_USER} -o pid=,args= 2>&1 | cut -c1-140; "
    f"echo '--- user journal'; journalctl _UID=$(id -u {E2E_USER}) -b --no-pager -o short-monotonic 2>&1 | tail -n 80; "
    f"echo '--- failed user units'; as_user {E2E_USER} env XDG_RUNTIME_DIR=/run/user/$(id -u {E2E_USER}) "
    "systemctl --user --no-pager --failed 2>&1; "
    f"echo '--- session errors'; tail -n 40 /var/home/{E2E_USER}/.xsession-errors 2>&1; "
    # A Rust shell component that panics exits 101 and its session restarts it,
    # so the tail above holds only the restarts: wolffish:cosmic's cosmic-panel
    # (run 47905867282) left no panic text in it. Search the whole boot's user
    # journal for the panic, and list core dumps for the components that abort.
    f"echo '--- rust panics'; journalctl _UID=$(id -u {E2E_USER}) -b --no-pager -o short-monotonic 2>&1 "
    "| grep -B2 -A20 -E 'panicked|RUST_BACKTRACE' | head -n 150; "
    "echo '--- core dumps'; if command -v coredumpctl >/dev/null 2>&1; then "
    "coredumpctl list --no-pager --no-legend 2>&1 | tail -n 10; "
    "coredumpctl info --no-pager 2>&1 | head -n 60; "
    "else echo 'no coredumpctl'; fi; true"
)


def missing_shell(flavor, processes):
    """The shell processes of the flavor that are not in the process list."""
    return [name for name in SHELL_PROCESSES.get(flavor, ()) if name not in processes]


# The "Select a language" page of cosmic-initial-setup on the installed system
# (tunaOS#4517: skipjack:cosmic, iso-builder run 43167831576, had an empty list
# and a disabled Next). The app starts for a normal user too, unless one of the
# done markers exists. The build gate (verify-locales.sh) counts locales in the
# image; only this reads the page.
COSMIC_FLAVORS = ("cosmic", "cosmic-hwe", "cosmic-nvidia")


# The first-run programs that covered 18 desktops of run 50838111534 (#6047).
# Matched against full command lines: pkill's process name stops at 15 letters.
FIRST_RUN_PROCESSES = r"(^|/)(gnome-tour|gnome-initial-setup|plasma-welcome|cosmic-initial-setup)( |$)"


# GNOME Shell's welcome dialog and DankMaterialShell's "What's new" are windows
# of the shell itself; Escape dismisses both.
ESCAPE_DESKTOPS = ("gnome", "tuna", "niri")


MAC_PROBE = (
    "echo SELINUX=$(getenforce 2>/dev/null || echo absent); "
    "echo APPARMOR=$(cat /sys/module/apparmor/parameters/enabled 2>/dev/null || echo absent); "
    "echo APPARMOR_PROFILES=$(cat /sys/kernel/security/apparmor/profiles 2>/dev/null | wc -l); "
    "echo APPARMOR_ENFORCING=$(grep ' (enforce)$' /sys/kernel/security/apparmor/profiles 2>/dev/null | wc -l); "
    "echo LSM=$(cat /sys/kernel/security/lsm 2>/dev/null || echo unknown)"
)


def mac_state(probe):
    """The mandatory access control of the installed system, from MAC_PROBE.

    Returns `{"module": "selinux"|"apparmor"|"none", "mode": ...}` plus the
    kernel's LSM list. SELinux counts by its mode (`Enforcing`, `Permissive`,
    `Disabled`). AppArmor requires an enforcing profile to count as enforcing;
    complain-only policies do not supply mandatory access control."""
    fields = {}
    for line in probe.splitlines():
        key, sep, value = line.strip().partition("=")
        if sep:
            fields[key] = value.strip()
    state = {"module": "none", "mode": "none", "lsm": fields.get("LSM", "unknown")}
    selinux = fields.get("SELINUX", "absent")
    if selinux in ("Enforcing", "Permissive", "Disabled"):
        state.update(module="selinux", mode=selinux)
    elif fields.get("APPARMOR", "absent").startswith("Y"):
        profiles = fields.get("APPARMOR_PROFILES", "0")
        enforcing_profiles = fields.get("APPARMOR_ENFORCING", "0")
        loaded = profiles.isdigit() and int(profiles) > 0
        enforcing = enforcing_profiles.isdigit() and int(enforcing_profiles) > 0
        if enforcing:
            state.update(module="apparmor", mode="Enforcing")
        elif not loaded:
            state.update(module="apparmor", mode="Permissive")
        # Loaded complain-only profiles leave the default none/none unchanged.
    return state


def user_session(sessions):
    """True when loginctl lists a session of the test user on a seat.

    `loginctl list-sessions --no-legend` rows read `SESSION UID USER SEAT ...`.
    A greeter session belongs to the display manager's own user (lightdm,
    gdm, sddm) and never counts: a login screen is no desktop."""
    for line in sessions.splitlines():
        fields = line.split()
        if len(fields) >= 4 and fields[2] == E2E_USER and fields[3].startswith("seat"):
            return True
    return False


def login_screen(sessions):
    """True when a greeter took the seat after the user's session started.

    Reads `loginctl list-sessions` rows: SESSION UID USER SEAT LEADER CLASS ...
    The first-boot setup is a greeter-class session as well. It starts before
    the user logs in and can stay listed behind the desktop (albacore:tuna,
    run 50838111534), so the order of the leader PIDs decides (#6047)."""
    user, greeter = 0, 0
    for line in sessions.splitlines():
        fields = line.split()
        if len(fields) < 6 or not fields[3].startswith("seat") or not fields[4].isdigit():
            continue
        if fields[2] == E2E_USER:
            user = max(user, int(fields[4]))
        elif fields[5].startswith("greeter"):
            greeter = max(greeter, int(fields[4]))
    return user > 0 and greeter > user


# Language and keyboard as the guest holds them: the files the install copies
# (systemd-firstboot --copy-locale/--copy-keymap), what localed reports, and the
# environment of the app that shows the pages (gnome-setup on the live medium,
# the first-boot app on the installed system). tunaOS#5064.
LOCALE_STATE = (
    "echo '--- cmdline'; tr ' ' '\\n' </proc/cmdline | grep -E '^locale\\.|^vconsole\\.|^rd\\.vconsole\\.'; "
    "for f in /etc/locale.conf /etc/vconsole.conf "
    "/etc/gnome-initial-setup/vendor.conf /usr/share/gnome-initial-setup/vendor.conf; do "
    'echo "--- $f"; cat "$f" 2>&1; done; '
    "echo '--- initramfs keymap (tunaOS#5090: the disk unlock prompt reads it there)'; "
    # The keymaps that the installed system and its command line name: the
    # listing holds hundreds, so only these files are looked up.
    "keymaps=$( { sed -n 's/^KEYMAP=//p' /etc/vconsole.conf; "
    "tr ' ' '\\n' </proc/cmdline | sed -nE 's/^(rd\\.)?vconsole\\.keymap=//p'; } 2>/dev/null "
    "| tr -d '\"' | sort -u); "
    "for i in /usr/lib/modules/*/initramfs.img /boot/initramfs-* /boot/initrd.img-*; do "
    "[ -f \"$i\" ] || continue; echo \"@@ initramfs $i\"; "
    "files=$(lsinitrd \"$i\" 2>/dev/null || lsinitramfs \"$i\" 2>/dev/null); "
    "printf '%s\\n' \"$files\" | grep -i -E 'vconsole|keymaps|/kbd' | head -20; "
    "echo '@@ vconsole.conf'; lsinitrd -f etc/vconsole.conf \"$i\" 2>/dev/null; "
    "echo '@@ keymap files'; for k in $keymaps; do "
    "printf '%s\\n' \"$files\" | grep -oE \"/$k\\.map(\\.[a-z0-9]+)?( |\\$)\" | tr -d '/ '; done; done; "
    "echo '--- localectl'; localectl status 2>&1; "
    "echo '--- app environment'; "
    "for p in $(pgrep -f '^(/[^ ]*/)?(gnome-setup|gnome-initial-setup|io\\.elementary\\.initial-setup)( |$)'); do "
    "ps -o pid=,user=,args= -p $p | cut -c1-120; "
    "tr '\\0' '\\n' </proc/$p/environ 2>/dev/null | grep -E '^(LANG|LANGUAGE|LC_[A-Z]+)='; done; "
    "echo '--- session manager'; systemctl --user show-environment 2>&1 | grep -E '^(LANG|LC_[A-Z]+)='; true"
)


# What the live medium ships for Flatpak (tunaOS#4115). Read-only commands:
# the record is evidence, never a verdict.
FLATPAK_STATE = (
    "echo '--- command -v rpak'; command -v rpak 2>&1 || echo 'rpak: not found'; "
    "echo '--- rpak contract'; cat /usr/share/tunaos/experience-contracts/rpak 2>&1; "
    "echo '--- flatpak version'; /usr/bin/flatpak --version 2>&1; "
    "echo '--- system remotes'; "
    "/usr/bin/flatpak remotes --system --columns=name,url,priority,options 2>&1; true"
)


# --installer-account: start the installer again with a recipe that asks for
# the account. The recipe of a tunaOS image lists no `user` step, and our
# installer on Rune then leaves the account to the first boot. The file is in
# the runtime directory of the live user, so nothing of it reaches the disk.
# gnome-session puts an autostart program in a scope, which cannot start again
# (run 53021880822). So the command of the autostart entry runs in a unit of its
# own, with the environment of the process that it replaces. The stamp goes
# before that: the new process writes its own.
# Stops the installer on Rune and starts its autostart line again. The part
# between sets `unit` and `extra` for systemd-run.
_STOP_AND_START_HEAD = r"""
import json, os, shlex, signal, subprocess, sys, time
from pathlib import Path

run = Path(f"/run/user/{os.getuid()}")
env = dict(os.environ, XDG_RUNTIME_DIR=str(run), DBUS_SESSION_BUS_ADDRESS=f"unix:path={run}/bus")
"""

_STOP_AND_START = r"""entry = Path("/etc/xdg/autostart/org.tunaos.installer-live.desktop").read_text()
command = shlex.split(next(line for line in entry.splitlines() if line.startswith("Exec="))[5:])
pids = subprocess.run(["pgrep", "-u", str(os.getuid()), "-f", "^/usr/bin/bootc-installer-"], capture_output=True, text=True).stdout.split()
if not pids:
    sys.exit("no installer on Rune runs")
old = [v for v in Path(f"/proc/{pids[0]}/environ").read_text().split("\0") if v.partition("=")[0].isidentifier()]
for pid in pids:
    os.kill(int(pid), signal.SIGTERM)
for _ in range(20):
    if not any(Path(f"/proc/{pid}").exists() for pid in pids):
        break
    time.sleep(0.5)
else:
    sys.exit("the first installer did not end")
(run / "tuna-installer-ready").unlink(missing_ok=True)
subprocess.run(
    ["systemd-run", "--user", "--collect", "--unit=" + unit, *(f"--setenv={v}" for v in old),
     *extra, "--", *command],
    env=env, check=True)
print("started again:", shlex.join(command))
"""

ASK_FOR_ACCOUNT = _STOP_AND_START_HEAD + r"""recipe = json.loads(Path("/etc/bootc-installer/recipe.json").read_text())
if any(step.get("template") == "user" for step in recipe["steps"].values()):
    sys.exit("the recipe of the image asks for the account already")
recipe["steps"]["user"] = {"template": "user"}
asks = run / "installer-e2e-recipe.json"
asks.write_text(json.dumps(recipe))
unit = "installer-e2e"
extra = [f"--setenv=BOOTC_CUSTOM_RECIPE={asks}"]
""" + _STOP_AND_START

# The same restart with the recipe of the image (--keyboard, tunaOS#5090).
RESTART_INSTALLER = _STOP_AND_START_HEAD + 'unit = "installer-e2e-keyboard"\nextra = []\n' + _STOP_AND_START


# The stamp of a sandboxed frontend is not in $XDG_RUNTIME_DIR of the host:
# flatpak binds $XDG_RUNTIME_DIR of the sandbox to .flatpak/APP/xdg-run, and an
# older one to app/APP (installer-smoke.yml and e2e-installer-gui-checks.sh
# read the same three places). bonito:kde run 45601458778 failed stage 1 for it.
STAMP_LOOKUP = (
    RUNTIME_DIR +
    "sh -c 'cat $XDG_RUNTIME_DIR/tuna-installer-ready "
    "$XDG_RUNTIME_DIR/.flatpak/*/xdg-run/tuna-installer-ready "
    "$XDG_RUNTIME_DIR/app/*/tuna-installer-ready 2>/dev/null | grep .'"
)


# Qt and libcosmic build the accessibility tree only when the session says an
# assistive client runs.
ENABLE_A11Y = (
    RUNTIME_DIR +
    "DBUS_SESSION_BUS_ADDRESS=unix:path=$XDG_RUNTIME_DIR/bus busctl --user set-property "
    "org.a11y.Bus /org/a11y/bus org.a11y.Status IsEnabled b true"
)


INSTALLED_PROBE = "cat /proc/cmdline; findmnt -no SOURCE /sysroot || findmnt -no SOURCE /"


# Stage 6 tries the recovery key on the installed LUKS volume. cryptsetup
# open tries LUKS2 tokens before the key file, and the systemd-tpm2 token
# opens the volume on the booted PCRs, so a token check would read "the key
# opens the disk" whatever the key is. --disable-external-tokens stops the
# plugin tokens (systemd-tpm2) but not cryptsetup's built-in token types
# (luks2-keyring), so --token-type names a type no volume has: only the
# keyslots are tried, as in fishermand's finalize check (fisherman#544).
RECOVERY_KEY_CHECK = (
    "cryptsetup open --test-passphrase --disable-external-tokens "
    "--token-type=fisherman-keyslots-only --key-file=- "
    "$(lsblk -nrpo NAME,FSTYPE | awk '$2==\"crypto_LUKS\"{print $1; exit}')"
)


def recovery_key_opens_the_disk(args):
    """True, False, or None when no key was read: does a key read from the screen open the disk?

    OCR can leave a few letters in doubt (t, f and l at 11 pixels), so it
    hands over every reading and the disk says which one is the key. Never
    logged: a key goes over stdin, and only the exit status comes back."""
    candidates = getattr(args, "recovery_key_candidates", None) or (
        [args.recovery_key] if getattr(args, "recovery_key", None) else []
    )
    if not candidates:
        return None
    for candidate in candidates:
        proc = subprocess.run(
            [*ssh_base(args.ssh_port, args.ssh_key, "root"), RECOVERY_KEY_CHECK],
            input=candidate, capture_output=True, text=True, timeout=120, check=False,
        )
        if proc.returncode == 0:
            return True
    return False


LUKS_METADATA = (
    "cryptsetup luksDump --dump-json-metadata "
    "$(lsblk -nrpo NAME,FSTYPE | awk '$2==\"crypto_LUKS\"{print $1; exit}')"
)


def disk_has_tpm_token(args):
    """True or False from the installed LUKS header, None when it was not read."""
    proc = subprocess.run(
        [*ssh_base(args.ssh_port, args.ssh_key, "root"), LUKS_METADATA],
        capture_output=True, text=True, timeout=120, check=False,
    )
    if proc.returncode != 0 or '"keyslots"' not in proc.stdout:
        return None
    return '"systemd-tpm2"' in proc.stdout


def nothing_sealed_verdict(stage_results, has_token):
    """An install that must seal nothing to the TPM fails unless the header shows that.

    Typing the passphrase at a prompt is not proof: a sealed disk shows no
    prompt and boots all the same (tuna-os/ohio#590)."""
    record = next((r for r in stage_results if r.get("id") == "unlock"), None)
    if record is None or has_token is False:
        return
    record["status"] = "fail"
    record["note"] = (
        "the disk is sealed to the TPM with Secure Boot off"
        if has_token
        else "the LUKS header was not read, so nobody saw that nothing is sealed to the TPM"
    )


def live_kernel_args(cmdline):
    """The live-only arguments in a /proc/cmdline line.

    A soft reboot keeps the whole kernel command line (tunaOS#4909). The
    installed system must boot without the live entry's `tunaos.live`, or its
    live-only units run again. Prefix matches cover the installer variants'
    `utah.live=`/`rd.live.*` arguments and the live root= of a CD boot.

    `rd.luks.uuid=` is not in this list: the installed entry needs it to
    open the encrypted root (hooks/post_finish.py).
    """
    live = []
    for arg in cmdline.split():
        if arg.startswith(("tunaos.live", "utah.live", "rd.live.", "root=live:")):
            live.append(arg)
    return live


def is_installed_system(probe_output):
    """True when the probe output is from the installed disk, not the live medium.

    The live boot has `tunaos.live` on the kernel command line. The target is
    the only virtio disk (/dev/vd*) or its LUKS mapping; the medium is a
    CD-ROM or a USB disk.
    """
    lines = probe_output.strip().splitlines()
    if len(lines) < 2 or "tunaos.live" in lines[0].split():
        return False
    return lines[-1].startswith(("/dev/vd", "/dev/mapper/", "/dev/dm-"))


# A disk that the TPM does not unlock asks for its passphrase on every boot
# (bonito:xfce run 45836677572 stopped at "Please enter passphrase for disk
# root"). The harness reads the boot screen and types the passphrase that the
# install page took.
DISK_PROMPT_WORDS = ("passphrase", "unlock disk")


# A TPM cell whose installed boot asks for the passphrase: the TPM did not
# unlock the disk. marlin:kde run 46703632252 waited 15 minutes at that prompt
# with the recovery key read on stage 4, and stage 5 recorded only "did not
# boot". The harness now types the recovery key there, as a user does, so the
# run goes on and the installed system says why the TPM failed. The TPM
# verdict is a fail all the same.
TPM_GRACE = 120


# What the installed system says about the TPM unlock (systemd-cryptsetup in
# the initrd, the kernel command line, the enrolled tokens).
TPM_DIAGNOSTICS = (
    "cat /proc/cmdline; ls -l /dev/tpm0 /dev/tpmrm0; "
    "journalctl -b -o short-monotonic --no-pager | "
    "grep -iE 'cryptsetup|tpm|tss|luks|token' | tail -n 80; "
    "systemd-cryptenroll $(lsblk -nrpo NAME,FSTYPE | awk '$2==\"crypto_LUKS\"{print $1; exit}')"
)


# What an installed boot that stops in the dracut emergency shell must say. The
# installed kernel command line has no console, so the shell's output goes to
# the serial port (serial-<boot>-installed.log) by redirecting the shell itself.
EMERGENCY_COMMANDS = (
    "exec >/dev/ttyS0 2>&1",
    "echo emergency-capture-begin",
    "cat /proc/cmdline",
    "tail -n 120 /run/initramfs/rdsosreport.txt",
    "ls -l /dev/disk/by-uuid /dev/mapper",
    "blkid",
    "ls /usr/lib/x86_64-linux-gnu/cryptsetup /usr/lib/cryptsetup",
    "ls /dev/tpm0 /dev/tpmrm0",
    "journalctl -b --no-pager -p warning | tail -n 80",
    "echo emergency-capture-end",
)


# A desktop has gradients and anti-aliased text: hundreds of colors. A kernel
# console is text in one or two colors on black. Fewer colors than this is no desktop.
DESKTOP_MIN_COLORS = 16


# A screen where this share of the pixels is one color has nothing on it but a line or two.
BLANK_SHARE = 0.995


# What a Snapper system says about its first boot: is snapd still seeding, did
# the units of the desktop start, does the account have its home, what did GDM,
# the greeter and the confined session log. Short facts come first:
# failed_lane_log.py shows only the start of this section in an annotation, so
# seat0 and GDM stand ahead of snapd's lists. In run 51566245507 each greeter
# session ended within a second and `-u gdm` did not hold why: the greeter
# section is the whole journal of the first one. Each command has its own
# limit, because snapd answers slowly while it seeds. Other images print
# nothing.
SNAPPER_UNITS = "gdm display-manager snapd snapd.seeded snapper-connect snapper-defaults"


SNAPPER_DIAG = (
    "if [ -d /usr/share/snapper ]; then echo '--- snapper'; "
    f"echo '== active: {SNAPPER_UNITS}'; timeout 20 systemctl is-active {SNAPPER_UNITS} 2>&1 | paste -sd' '; "
    "echo '== failed'; timeout 20 systemctl --failed --no-legend --no-pager 2>&1; "
    f"echo '== account'; timeout 20 getent passwd {E2E_USER} 2>&1; "
    f"timeout 20 ls -ld /home /home/{E2E_USER} /var/home/{E2E_USER} 2>&1; "
    "echo '== seat0'; timeout 20 loginctl list-sessions --no-legend 2>&1 | grep -w seat0; "
    "echo '== gdm'; timeout 20 journalctl -b --no-pager -o short-monotonic -u gdm -u gdm3 2>&1 | "
    "grep -v 'Child process' | tail -n 6 | cut -c1-160; "
    "echo '== greeter'; timeout 20 journalctl -b --no-pager -o short-monotonic 2>&1 | "
    "grep -vE 'apparmor=\"(STATUS|ALLOWED)\"|snap\\.pipewire| (SYSCALL|PROCTITLE|AUDIT1[01][0-9]{2}) |type=1[13][0-9]{2} ' | "
    "awk '/session opened for user gdm-greeter/{f=1} f{print} f && /session closed for user gdm-greeter/{c=1} "
    "c && ++n>5{exit}' | tail -n 40 | cut -c1-220; "
    "echo '== jobs'; timeout 20 systemctl list-jobs --no-pager 2>&1 | head -n 40; "
    # Does the profile series overlap the greeter, and does a later boot repeat it?
    "echo '== profile series'; timeout 20 systemctl show -p Id -p ActiveEnterTimestamp snapper-connect gdm 2>&1; "
    "p=$(timeout 20 snap changes 2>&1 | grep 'Regenerate security profiles'); "
    "echo \"count: $(printf '%s' \"$p\" | grep -c .)\"; printf '%s\\n' \"$p\" | sed -n '1p;$p'; "
    "echo '== snap changes'; timeout 20 snap changes 2>&1 | tail -n 15; "
    "echo '== snap list'; timeout 20 snap list 2>&1; "
    "echo '== session'; timeout 20 journalctl -b --no-pager -o short-monotonic 2>&1 | "
    "grep -E 'ubuntu-desktop-session|gnome-content-launch|snap-confine|apparmor=\"DENIED\"|"
    "Session never registered' | grep -v 'apparmor=\"STATUS\"' | tail -n 60 | cut -c1-240; fi; "
)


# The Snapper commands may take 20 s each, on top of the 120 s for the rest.
DESKTOP_DIAG_TIMEOUT = 120 + 20 * SNAPPER_DIAG.count("timeout 20 ")


# What the guest says about its display when the picture is blank: the
# DRM devices, the seat of each session, the kernel DRM lines, then what the
# compositor and the shell of the user session logged. Unit start and stop
# lines are left out: in albacore:kde run 46087879404 they filled the record
# and pushed the kwin_wayland lines out of it.
DESKTOP_DIAG = (
    # First: desktop_diagnosis keeps only the start of the text.
    SNAPPER_DIAG +
    AS_USER +
    "echo '--- cmdline'; cat /proc/cmdline; echo '--- dri'; ls -l /dev/dri; "
    "echo '--- sessions'; loginctl list-sessions --no-legend | while read -r s _; do "
    "loginctl show-session \"$s\" -p Name -p Type -p Class -p State -p VTNr -p Seat; done; "
    "echo '--- kernel'; journalctl -b -k --no-pager -o short-monotonic | "
    "grep -iE 'drm|virtio.?gpu|bochs|segfault' | head -30; "
    "echo '--- desktop'; journalctl -b --no-pager -o short-monotonic | "
    "grep -E 'kwin_wayland|plasmashell|kwin_|ksplash|startplasma|gnome-shell|cosmic-comp|niri' | "
    "grep -vE 'systemd\\[[0-9]+\\]: (Start|Stopp|Finish|Reach)' | head -150; "
    # What the compositor of the seat's user session says about its outputs:
    # in albacore:kde run 46100963160 the session started after the login
    # screen's kwin had gone and the screen stayed black all the same.
    "u=$(loginctl list-sessions --no-legend | awk '$4==\"seat0\" && $3!=\"plasmalogin\" {print $3; exit}'); "
    "if [ -n \"$u\" ]; then id=$(id -u \"$u\"); "
    "run() { as_user \"$u\" env XDG_RUNTIME_DIR=/run/user/$id "
    "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$id/bus WAYLAND_DISPLAY=wayland-0 \"$@\" 2>&1; }; "
    "echo '--- kscreen'; command -v kscreen-doctor >/dev/null && run kscreen-doctor -o | head -40; "
    "echo '--- kwin'; run busctl --user call org.kde.KWin /KWin org.kde.KWin supportInformation | "
    "sed 's/\\\\n/\\n/g' | grep -iE -A2 'output|compositing|openglis|renderer|backend|screen' | head -80; "
    "echo '--- user config'; ls -la \"$(getent passwd \"$u\" | cut -d: -f6)/.config\" 2>/dev/null | "
    "grep -iE 'kwin|kscreen|powerdevil|DankMaterialShell|dms'; "
    # niri's shell is DMS, a user unit: a grey screen with a pointer and no
    # bar is niri without DMS (bonito:niri run 46312029758).
    "echo '--- user shell'; run systemctl --user --no-pager status dms.service | head -15; "
    "journalctl -b --no-pager -o short-monotonic _UID=$id | "
    "grep -iE 'dms|quickshell|DankMaterialShell|qml' | tail -40; fi"
)


def blank(png):
    """True when the screenshot shows no desktop: one color, or only console text.

    Run 46008379629 (bonito:niri, hosted) passed stage 1 on a picture of one
    kernel console line on black ("tun: Universal TUN/TAP device driver"):
    the old check wanted every pixel the same. Now the picture is blank when
    one color covers 99.5% of it (a line or two of text), or when it has fewer
    than 16 distinct colors (a whole screen of console text)."""
    try:
        rgb = ocr_fallback.raw_rgb(png)
    except (OSError, subprocess.SubprocessError):
        return False
    pixels = len(rgb) // 3
    if pixels == 0:
        return False
    colors = collections.Counter(zip(rgb[0::3], rgb[1::3], rgb[2::3]))
    return len(colors) < DESKTOP_MIN_COLORS or colors.most_common(1)[0][1] >= BLANK_SHARE * pixels


# The sections of daemon_state, each with its own cap, in the order they are
# kept. The fishermand journal comes LAST and has the largest cap: it names
# the reason of a failed install. As the first part of one capture cut to its
# last 9000 characters, it was lost to Qt's AT-SPI warnings
# ("AtSpiAdaptor::applicationInterface does not implement
# GetApplicationBusAddress", one line every few seconds) and the KDE cells
# recorded internal_error with no reason (run 46703632252).
QT_ATSPI_NOISE = "GetApplicationBusAddress"


# Journal lines that only record the harness itself. PID1 at debug level
# (live_kargs=systemd.log_level=debug) logs every varlink message it serves,
# and each sudo of this capture logs a PAM session and its audit records: a
# 40-line journal tail held nothing else (runs 48206376855, 48214067693,
# #5593). The journal section drops them before the tail.
JOURNAL_NOISE = r"systemd\[1\]: varlink|audit\[[0-9]+\]: AUDIT11[0-9][0-9]|sudo\[[0-9]+\]: "

# xfwl4 logs this about 40 times a second where the image has no cursor theme.
# It filled the journal and frontend sections of wolffish:xfce (tunaOS#5352,
# run 52962383785).
CURSOR_NOISE = "Failed to find cursor for name"


# The kernel's word on the disks: I/O errors, partition rescans, device-mapper
# and LUKS, loop devices, file systems. A repart that wrote a table the kernel
# never saw left nothing else behind (#5593).
DISK_KMSG = "I/O error|blk_update|Buffer I/O|vda|device-mapper|dm-[0-9]|crypt|loop|BLKPG|EXT4|FAT-fs|xfs|btrfs"


DAEMON_SECTIONS = (
    (
        # Did userspace start again inside this boot (tunaOS#5352, run
        # 52987549899), and what stopped it? greetd.run dates the first greetd.
        "restarts",
        (
            "systemctl show -p SoftRebootsCount -p UserspaceTimestamp; stat -c '%y %n' /run/greetd.run; "
            "sudo journalctl -b --no-pager -o short-monotonic | grep -E "
            "'soft.?reboot|Shutting down|Stopping (Greeter|User Manager|OpenSSH)|greetd\\[' | head -n 40"
        ),
        3000,
    ),
    (
        # Whether the guest was starved while it did not answer: pressure
        # stall information, memory, hung tasks.
        "load",
        (
            "uptime; cat /proc/pressure/cpu /proc/pressure/io /proc/pressure/memory 2>&1; free -m; "
            "sudo dmesg | grep -iE 'blocked for more than|hung_task|out of memory|oom-kill' | tail -10"
        ),
        1500,
    ),
    (
        "security",
        (
            "getenforce; ls -dZ / /usr /etc /var /usr/lib64 /usr/lib64/libaudit.so.1; "
            "sudo dmesg | grep -E 'avc: +denied' | tail -25"
        ),
        2500,
    ),
    (
        # The finish step of gnome-setup is a unit; it waits for its job.
        "jobs",
        (
            "sudo systemctl --no-pager list-jobs; "
            "sudo systemctl --no-pager status 'medium-install-post@*' 2>&1 | head -30"
        ),
        2000,
    ),
    (
        "journal",
        (
            # The whole boot: with -n, the lines that are dropped here count too,
            # and 3000 cursor lines are about 80 seconds (tunaOS#5352).
            "sudo journalctl -b --no-pager -o short-monotonic "
            f"| grep -v {QT_ATSPI_NOISE} | grep -v '{CURSOR_NOISE}' "
            f"| grep -vE '{JOURNAL_NOISE}' | tail -40"
        ),
        4000,
    ),
    ("disks", "lsblk -o NAME,SIZE,TYPE,FSTYPE,PARTLABEL,MOUNTPOINTS", 1500),
    ("kernel", f"sudo dmesg | grep -iE '{DISK_KMSG}' | tail -40", 4000),
    (
        # The frontend: does it run, did it crash, what did it say.
        "frontend",
        (
            "pgrep -af 'tuna-installer|gnome-setup' | cut -c1-200; "
            "coredumpctl --no-pager list 2>&1 | tail -5; "
            "journalctl --user -b --no-pager 2>&1 | "
            "grep -iE 'niri|medium-live|tuna-installer|org.tunaos|gnome-setup|panic|wgpu|vulkan|EGL' "
            f"| grep -v '#[0-9]' | grep -v {QT_ATSPI_NOISE} | grep -v '{CURSOR_NOISE}' | tail -40"
        ),
        4000,
    ),
    (
        # The frontend's own install log ("writing the install log to ..."):
        # the steps and the error it got from fishermand.
        "install-log",
        (
            "f=$(ls -t $HOME/.var/app/org.tunaos.Installer*/data/tuna-os/*/install-*.log "
            "2>/dev/null | head -1); "
            '[ -n "$f" ] && { echo "$f"; tail -c 3000 "$f"; }'
        ),
        3200,
    ),
    (
        # polkit lets fishermand's calls through for an active, local session
        # of the live user only. Which session is active, and the cgroup (and
        # so the session) of the frontend (tunaOS#5352).
        "session",
        (
            "loginctl list-sessions --no-legend; loginctl show-seat seat0 -p ActiveSession; "
            "for s in $(loginctl list-sessions --no-legend | awk '{print $1}'); do "
            'loginctl show-session "$s" -p Id -p Name -p Class -p Type -p Seat -p Active -p Remote '
            "-p State | tr '\\n' ' '; echo; done; "
            "for p in $(pgrep -f 'tuna-installer|gnome-setup'); do "
            'echo "pid $p $(cat /proc/$p/cgroup)"; done'
        ),
        2000,
    ),
    (
        "fishermand",
        (
            "sudo journalctl -b --no-pager -u fishermand -u polkit -t medium-fishermand 2>&1 "
            f"| grep -v {QT_ATSPI_NOISE} | tail -100; systemctl is-active fishermand.service"
        ),
        # fishermand logs a failed systemd-repart's last 60 stderr lines, one
        # record each (tuna-os/installer#547), before its "install failed".
        14000,
    ),
)


SECTION_MARK = "@@installer-e2e-section "


def daemon_state_command():
    """One shell command for all DAEMON_SECTIONS, each after its marker line."""
    return " ".join(f"echo '{SECTION_MARK}{name}'; {{ {cmd}; }} 2>&1;" for name, cmd, _ in DAEMON_SECTIONS)


def cap_sections(out):
    """Cut each section of a daemon_state capture to its own cap, in order."""
    caps = {name: cap for name, _, cap in DAEMON_SECTIONS}
    parts, name, lines = [], None, []

    def flush():
        if name is None and not "".join(lines).strip():
            return
        text = "".join(lines)
        cap = caps.get(name, 1000)
        if len(text) > cap:
            text = "[...]\n" + text[-cap:]
        parts.append(f"--- {name or 'output'}\n{text}")

    for line in out.splitlines(keepends=True):
        if line.startswith(SECTION_MARK):
            flush()
            name, lines = line[len(SECTION_MARK):].strip(), []
        else:
            lines.append(line)
    flush()
    return "".join(p if p.endswith("\n") else p + "\n" for p in parts)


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


def process_names(probe):
    """The names of the running processes in GREETER_PROBE text."""
    _, _, rest = probe.partition("--- processes")
    return {line.strip() for line in rest.partition("--- lightdm.conf")[0].splitlines()}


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


# How long stage 5 waits for the greeter of a Snapper cell.
GREETER_TIMEOUT = 900


# How long stage 7 waits for the greeter of any cell, after each of its reboots.
SWITCH_GREETER_TIMEOUT = 300


# How often both stages ask.
GREETER_POLL = 10


# From the greeter's session record to a painted greeter.
GREETER_PAINT = 20


# How long a first-boot wizard may hold seat0 before a login greeter replaces it.
WIZARD_GRACE = 60


DISPLAY_MANAGER_USERS = ("gdm", "sddm", "lightdm")


# GDM runs the first-boot wizard as this user, in a session of class `greeter`.
WIZARD_USER = "gnome-initial-setup"


def seat0_users(listing):
    """The users of the sessions on seat0, from `loginctl list-sessions --no-legend`."""
    rows = [line.split() for line in listing.splitlines()]
    return [fields[2] for fields in rows if len(fields) >= 4 and fields[3] == "seat0"]


def wizard_on_seat(listing):
    """True when a first-boot wizard holds seat0 and no other session is there."""
    users = seat0_users(listing)
    return bool(users) and all(user.startswith(WIZARD_USER) for user in users)


def greeter_on_seat(listing):
    """True when a `loginctl list-sessions --no-legend` row is a greeter on seat0.

    Rows: SESSION UID USER SEAT LEADER CLASS TTY ... A greeter has the class
    `greeter` or belongs to the display manager (gdm, gdm-greeter, sddm,
    lightdm).
    """
    for line in listing.splitlines():
        fields = line.split()
        if len(fields) < 4 or fields[3] != "seat0":
            continue
        if "greeter" in fields[5:6] or fields[2].startswith(DISPLAY_MANAGER_USERS):
            return True
    return False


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


def is_pantheon_cell(cell):
    """True when CELL selects a Pantheon desktop (flavor is pantheon or pantheon-*)."""
    flavor = (cell or "").split(":")[-1]
    return flavor.split("-")[0] == "pantheon"


def human_accounts(passwd):
    """[(username, display_name)] of human accounts in /etc/passwd (uid 1000..59999 with a login shell)."""
    people = []
    for line in (passwd or "").splitlines():
        fields = line.split(":")
        if len(fields) < 7 or not fields[2].isdigit():
            continue
        uid = int(fields[2])
        if 1000 <= uid < 60000 and not fields[6].strip().endswith(("nologin", "false")):
            gecos = fields[4].split(",", 1)[0].strip()
            people.append((uid, fields[0], gecos or fields[0]))
    seen, out = set(), []
    for _, user, display in sorted(people):
        if user not in seen:
            seen.add(user)
            out.append((user, display))
    return out


def gdm_user_rank(passwd):
    """Position of the test user among the accounts GDM lists, by uid.

    `getent passwd` text after the `systemctl is-active` line. GDM lists the
    people (uid 1000 and up, with a login shell) and puts the one that logged
    in last first, which on a first boot is nobody: the order is the uid's.
    """
    names = [user for user, _ in human_accounts(passwd)]
    return names.index(E2E_USER) if E2E_USER in names else 0


# Center band of io.elementary.greeter where user cards sit side by side on
# 1280x800 (excludes the top panel and bottom margin while spanning multiple
# horizontal cards, tunaOS#5977).
PANTHEON_GREETER_REGION = (SCREEN_W // 8, SCREEN_H // 4, SCREEN_W * 3 // 4, SCREEN_H * 5 // 8)


# Guest evidence captured at stage 5 and stage 7 on pantheon cells (tunaOS#5977)
# to compare human accounts against AccountsService and LightDM state when
# io.elementary.greeter draws user cards. The greeter reads its list from
# AccountsService, so accounts-service-cached-users prints the name and uid of
# each object ListCachedUsers returns: two objects for one account show there.
PANTHEON_GREETER_PROBE = (
    "echo '@@ passwd'; cat /etc/passwd 2>&1; "
    "if [ -e /var/lib/extrausers/passwd ]; then echo '--- extrausers'; cat /var/lib/extrausers/passwd 2>&1; fi; "
    "echo '@@ accounts-service-users'; ls -la /var/lib/AccountsService/users 2>&1; "
    "for f in /var/lib/AccountsService/users/*; do [ -f \"$f\" ] && echo \"--- $f\" && cat \"$f\" 2>&1; done; "
    "echo '@@ accounts-service-list'; "
    "timeout 20 busctl call org.freedesktop.Accounts /org/freedesktop/Accounts "
    "org.freedesktop.Accounts ListCachedUsers 2>&1; "
    "echo '@@ lightdm-show-config'; timeout 20 lightdm --show-config 2>&1; "
    "echo '--- lightdm-data'; ls -la /var/lib/lightdm-data 2>&1; "
    "echo '@@ accounts-service-cached-users'; n=0; "
    "for p in $(timeout 20 busctl call org.freedesktop.Accounts /org/freedesktop/Accounts "
    "org.freedesktop.Accounts ListCachedUsers 2>/dev/null | grep -o '/org/freedesktop/Accounts/User[0-9]*'); do "
    "n=$((n+1)); echo \"$p $(timeout 20 busctl get-property org.freedesktop.Accounts \"$p\" "
    "org.freedesktop.Accounts.User UserName 2>&1) $(timeout 20 busctl get-property org.freedesktop.Accounts \"$p\" "
    "org.freedesktop.Accounts.User Uid 2>&1)\"; done; "
    "[ \"$n\" -gt 0 ] || echo '(no cached user objects)'; "
    "echo '@@ journal-accounts-lightdm'; "
    "timeout 20 journalctl -b --no-pager -o short-monotonic -u accounts-daemon -u lightdm 2>&1 | tail -n 120; "
    "echo '@@ lightdm-logs'; ls -la /var/log/lightdm 2>&1; "
    "for f in /var/log/lightdm/lightdm.log /var/log/lightdm/seat0-greeter.log "
    "/var/log/lightdm/x-0-greeter.log /var/log/lightdm/seat0-greeter-session.log; do "
    "[ -f \"$f\" ] && echo \"--- $f\" && tail -n 80 \"$f\" 2>&1; done; true"
)


def _png_size(png):
    try:
        header = Path(png).read_bytes()[:24]
    except OSError:
        return None
    if len(header) < 24 or header[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return int.from_bytes(header[16:20], "big"), int.from_bytes(header[20:24], "big")


def _greeter_label_tokens(accounts):
    """Deduplicated lowercase token lists for user cards, display names before usernames."""
    targets = accounts or [(E2E_USER, E2E_USER)]
    labels, seen = [], set()
    for user, display in targets:
        for raw in (display, user):
            tokens = tuple(re.sub(r"^[^\w]+|[^\w]+$", "", t).lower() for t in (raw or "").split())
            tokens = tuple(t for t in tokens if t)
            if tokens and tokens not in seen:
                seen.add(tokens)
                labels.append(list(tokens))
    return labels


def count_greeter_cards_in_words(found, accounts=None):
    """Count distinct user-card label matches in OCR word boxes [(text, x, y, w, h)]."""
    if not found:
        return 0
    tokens = [re.sub(r"^[^\w]+|[^\w]+$", "", w[0]).lower() for w in found]
    used, hits = set(), []
    for want in _greeter_label_tokens(accounts):
        span = len(want)
        for i in range(len(found) - span + 1):
            if any(j in used for j in range(i, i + span)) or tokens[i : i + span] != want:
                continue
            run = found[i : i + span]
            if max(r[2] for r in run) - min(r[2] for r in run) > 8:
                continue
            if any(not (0 <= run[k + 1][1] - (run[k][1] + run[k][3]) <= 40) for k in range(span - 1)):
                continue
            x, y = run[0][1], run[0][2]
            if any(abs(x - hx) < 40 and abs(y - hy) < 20 for hx, hy in hits):
                continue
            used.update(range(i, i + span))
            hits.append((x, y))
    return len(hits)


def pantheon_greeter_card_count(png, accounts=None):
    """Count user cards shown on a Pantheon greeter screenshot; None when OCR cannot run."""
    if png is None or not ocr_fallback.ocr_available():
        return None
    size = _png_size(png)
    rx, ry, rw, rh = PANTHEON_GREETER_REGION
    region = None if size is not None and (size[0] < rx + rw or size[1] < ry + rh) else PANTHEON_GREETER_REGION
    try:
        plain = ocr_fallback.words(png, region=region)
        contrasted = ocr_fallback.words(png, contrast=True, region=region)
    except (subprocess.SubprocessError, OSError):
        return None
    best = max(
        count_greeter_cards_in_words(plain, accounts),
        count_greeter_cards_in_words(contrasted, accounts),
    )
    if best == 0 and region is not None:
        try:
            full_plain = [w for w in ocr_fallback.words(png) if w[2] >= 40]
            full_contrasted = [w for w in ocr_fallback.words(png, contrast=True) if w[2] >= 40]
        except (subprocess.SubprocessError, OSError):
            return None
        best = max(
            count_greeter_cards_in_words(full_plain, accounts),
            count_greeter_cards_in_words(full_contrasted, accounts),
        )
    return best


def greeter_lists_users(png):
    """True when the screen is a GDM user list ("Not listed?" under the rows).

    brussels:xfce no-TPM CD lane (run 46229607390, cdrom-5-login.png): nobody
    was logged in, the list held "XFCE User" and "tester", and the driver typed
    the password into the first row.
    """
    if png is None or not ocr_fallback.ocr_available():
        return False
    return ocr_fallback.label_at(ocr_fallback.words(png), "Not", "listed?") is not None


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


# A live image without wl-clipboard (bonito:cosmic, run 46200071843) gets the
# runner's wl-paste for the run. It needs only libc and libwayland-client; the
# copy is used only when ldd finds every library and it runs, else removed.
GUEST_WL_PASTE = "/tmp/e2e-wl-paste"


GUEST_WL_PASTE_FIND = f"command -v wl-paste || {{ [ -x {GUEST_WL_PASTE} ] && echo {GUEST_WL_PASTE}; }}"


GUEST_WL_PASTE_INSTALL = (
    f"cat > {GUEST_WL_PASTE} && chmod 755 {GUEST_WL_PASTE} "
    f"&& ! ldd {GUEST_WL_PASTE} 2>&1 | grep -q 'not found' "
    f"&& {GUEST_WL_PASTE} --version >/dev/null 2>&1 "
    f"|| {{ rm -f {GUEST_WL_PASTE}; exit 1; }}"
)


def ocr_install_ended(page, text):
    """True when the header step or the body text says the copy is over.

    The progress log itself says "add a recovery key" on a TPM install
    (wolffish:niri run 49798521546), so body text does not count while the
    header still names the progress page.
    """
    if page.startswith(("recovery", "handoff", "done", "finished")):
        return True
    if page.startswith("installing"):
        return False
    return any(end in text for end in ("recovery key", " is installed", "restart now"))


def unlock_verdict(stage_results, key_opens, source):
    """Stage 4 passes only when the recovery key also opens the disk without the TPM.

    DESKTOP-STANDARD C.4. Stage 6 runs `cryptsetup open --test-passphrase`
    with the key on the installed system and the result lands here. A key
    that OCR read and that does not open the disk is "unverified": OCR can
    read one letter wrong. A key from the AT-SPI tree that does not open the
    disk is a fail."""
    record = next((r for r in stage_results if r.get("id") == "unlock"), None)
    if record is None:
        return
    record["recovery-key-opens-the-disk"] = key_opens
    record["recovery-key-source"] = source
    if record.get("status") != "pass":
        return
    if key_opens is None:
        record["status"] = "unverified"
        # A key read on stage 4 is not tried when the run stops before stage 6
        # (marlin:kde run 46703632252 said "not read" for a key it had read).
        record["note"] = (
            "the run stopped before stage 6, so nobody tried the key without the TPM"
            if record.get("recovery-key-present")
            else "the key was not read, so nobody tried it without the TPM"
        )
    elif not key_opens:
        record["status"] = "unverified" if source == "ocr" else "fail"
        record["note"] = "the recovery key did not open the disk"
