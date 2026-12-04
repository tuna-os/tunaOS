"""Guest probe commands, their parsers and the picture checks for run_e2e.py (tunaOS#5052)."""

from __future__ import annotations

import collections
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

import ocr_fallback
from atspi_match import RECOVERY_KEY_RE
from driver import DriverError

from run_e2e_vm import DISPLAY_RECORDS, E2E_USER, ssh_base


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


# What the user's session says when its shell did not start.
SHELL_DIAGNOSTICS = (
    f"echo '--- processes'; ps -u {E2E_USER} -o pid=,args= 2>&1 | cut -c1-140; "
    f"echo '--- user journal'; journalctl _UID=$(id -u {E2E_USER}) -b --no-pager -o short-monotonic 2>&1 | tail -n 80; "
    f"echo '--- failed user units'; runuser -u {E2E_USER} -- env XDG_RUNTIME_DIR=/run/user/$(id -u {E2E_USER}) "
    "systemctl --user --no-pager --failed 2>&1; "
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
    import ocr_fallback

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


def missing_shell(flavor, processes):
    """The shell processes of the flavor that are not in the process list."""
    return [name for name in SHELL_PROCESSES.get(flavor, ()) if name not in processes]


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
    "for i in /usr/lib/modules/*/initramfs.img /boot/initramfs-* /boot/initrd.img-*; do "
    "[ -f \"$i\" ] || continue; echo \"$i\"; "
    "(lsinitrd \"$i\" 2>/dev/null || lsinitramfs \"$i\" 2>/dev/null) | grep -i -E 'vconsole|keymaps|/kbd' | head -20; done; "
    "echo '--- localectl'; localectl status 2>&1; "
    "echo '--- app environment'; "
    "for p in $(pgrep -f '^(/[^ ]*/)?(gnome-setup|gnome-initial-setup|io\\.elementary\\.initial-setup)( |$)'); do "
    "ps -o pid=,user=,args= -p $p | cut -c1-120; "
    "tr '\\0' '\\n' </proc/$p/environ 2>/dev/null | grep -E '^(LANG|LANGUAGE|LC_[A-Z]+)='; done; "
    "echo '--- session manager'; systemctl --user show-environment 2>&1 | grep -E '^(LANG|LC_[A-Z]+)='; true"
)


# The stamp of a sandboxed frontend is not in $XDG_RUNTIME_DIR of the host:
# flatpak binds $XDG_RUNTIME_DIR of the sandbox to .flatpak/APP/xdg-run, and an
# older one to app/APP (installer-smoke.yml and e2e-installer-gui-checks.sh
# read the same three places). bonito:kde run 45601458778 failed stage 1 for it.
STAMP_LOOKUP = (
    "sh -c 'cat $XDG_RUNTIME_DIR/tuna-installer-ready "
    "$XDG_RUNTIME_DIR/.flatpak/*/xdg-run/tuna-installer-ready "
    "$XDG_RUNTIME_DIR/app/*/tuna-installer-ready 2>/dev/null | grep .'"
)


# Qt and libcosmic build the accessibility tree only when the session says an
# assistive client runs.
ENABLE_A11Y = (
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


def capture_emergency_shell(qmp, shot):
    """Open the dracut emergency shell and print the failing unit's story to serial.

    Blind keystrokes: harmless on any other screen. Never raises."""
    try:
        qmp.send_keys("ret")
        time.sleep(4)
        for line in EMERGENCY_COMMANDS:
            qmp.type_line(line)
            time.sleep(2)
        time.sleep(10)
    except (DriverError, OSError) as exc:
        print(f"emergency capture: {exc}", file=sys.stderr)
    shot("5-emergency-shell")


# A desktop has gradients and anti-aliased text: hundreds of colors. A kernel
# console is text in one or two colors on black. Fewer colors than this is no desktop.
DESKTOP_MIN_COLORS = 16


# A screen where this share of the pixels is one color has nothing on it but a line or two.
BLANK_SHARE = 0.995


# What the guest says about its display when the picture is blank: the
# DRM devices, the seat of each session, the kernel DRM lines, then what the
# compositor and the shell of the user session logged. Unit start and stop
# lines are left out: in albacore:kde run 46087879404 they filled the record
# and pushed the kwin_wayland lines out of it.
DESKTOP_DIAG = (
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
    "run() { runuser -u \"$u\" -- env XDG_RUNTIME_DIR=/run/user/$id "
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


DAEMON_SECTIONS = (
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
        f"sudo journalctl -b --no-pager -n 40 -o short-monotonic | grep -v {QT_ATSPI_NOISE}",
        4000,
    ),
    ("disks", "lsblk -o NAME,SIZE,TYPE,FSTYPE,PARTLABEL,MOUNTPOINTS", 1500),
    (
        # The frontend: does it run, did it crash, what did it say.
        "frontend",
        (
            "pgrep -af 'tuna-installer|gnome-setup' | cut -c1-200; "
            "coredumpctl --no-pager list 2>&1 | tail -5; "
            "journalctl --user -b --no-pager 2>&1 | "
            "grep -iE 'niri|medium-live|tuna-installer|org.tunaos|gnome-setup|panic|wgpu|vulkan|EGL' "
            f"| grep -v '#[0-9]' | grep -v {QT_ATSPI_NOISE} | tail -40"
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
        "fishermand",
        (
            "sudo journalctl -b --no-pager -u fishermand -u polkit -t medium-fishermand 2>&1 "
            f"| grep -v {QT_ATSPI_NOISE} | tail -60; systemctl is-active fishermand.service"
        ),
        9000,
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


# The live user's clipboard, read on the compositor's own socket (wl-paste
# uses the data-control protocol, so no window needs the focus).
def clipboard_read(wl_paste):
    """The guest command that prints the clipboard with `wl_paste`."""
    return (
        "export XDG_RUNTIME_DIR=/run/user/$(id -u); "
        "WAYLAND_DISPLAY=$(basename \"$(ls -d $XDG_RUNTIME_DIR/wayland-[0-9] 2>/dev/null | head -1)\"); "
        f"export WAYLAND_DISPLAY; timeout 10 {shlex.quote(wl_paste)} --no-newline 2>/dev/null"
    )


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


def finish(evidence, boot, stage_results, code, a11y=None):
    """Write per-boot evidence JSON (chunked path mirrors iso-builder CI).

    Publishing needs a zero exit, so a run with a stage that nobody verified
    is not a success.
    """
    # A run that stops before stage 6 never tried the key without the TPM.
    unlock = next((r for r in stage_results if r.get("id") == "unlock"), None)
    if unlock is not None and "recovery-key-opens-the-disk" not in unlock:
        unlock_verdict(stage_results, None, None)
    if code == 0 and any(s.get("status") != "pass" for s in stage_results):
        code = 3
    path = Path(evidence) / f"{boot}-stages.json"
    record = {"boot": boot, "stages": stage_results, "code": code}
    # What the medium carries, so a record says which code it proves.
    if os.environ.get("E2E_FISHERMAN_REF"):
        record["fisherman_ref"] = os.environ["E2E_FISHERMAN_REF"]
    if a11y is not None:
        # Its own field: it never changes a stage verdict or the exit code.
        record["a11y"] = a11y
    if boot in DISPLAY_RECORDS:
        # Its own field too: a broken host display is not a frontend failure.
        record["display"] = dict(DISPLAY_RECORDS[boot])
        if code != 0 and "host-display-fault" in record["display"]:
            record["display"]["note"] = (
                "a stage failed after QEMU's GL display broke on the host: "
                "a host display fault, not a frontend failure"
            )
    text = json.dumps(record, indent=2)
    # A failure record holds the names of the page, and one page shows the key.
    path.write_text(RECOVERY_KEY_RE.sub("<recovery key>", text))
    return code
