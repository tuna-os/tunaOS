"""GDM starts the session of the cell's desktop on the live medium (tunaOS#4905).

Falsification: the Brussels ISO asked GDM for `xfwl4`; the image's session is
`xfce-wayland`, and GDM fell back to GNOME. The helper must take the name
from the image and must refuse an image where it finds none.
"""

import importlib.machinery
import importlib.util
import shlex
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "installer-medium/live/usr/libexec/medium-live-gdm-session"
loader = importlib.machinery.SourceFileLoader("medium_live_gdm_session", str(SCRIPT))
spec = importlib.util.spec_from_loader(loader.name, loader)
helper = importlib.util.module_from_spec(spec)
loader.exec_module(helper)


def image(tmp_path, desktop, wayland=(), x11=()):
    (tmp_path / "usr/lib/medium-live").mkdir(parents=True)
    (tmp_path / "usr/lib/medium-live/desktop").write_text(desktop + "\n")
    for directory, names in (("wayland-sessions", wayland), ("xsessions", x11)):
        (tmp_path / "usr/share" / directory).mkdir(parents=True)
        for name in names:
            (tmp_path / "usr/share" / directory / f"{name}.desktop").write_text("[Desktop Entry]\n")
    return tmp_path


def record(root):
    return (root / "var/lib/AccountsService/users/liveuser").read_text()


def test_brussels_gets_its_xfce_session_not_gnome(tmp_path):
    root = image(tmp_path, "xfce", wayland=("gnome", "xfce-wayland"), x11=("xfce",))
    assert helper.main(["liveuser", "--root", str(root)]) == 0
    assert "Session=xfce-wayland\n" in record(root)


def test_brussels_xfwl4_session_when_the_image_drops_xfce_wayland(tmp_path):
    # ghcr.io/tuna-os/brussels a2668a1c: xfce4-session.bst removes
    # xfce-wayland.desktop; the session is xfwl4.desktop next to GNOME's
    # (brussels:xfce run 45905755933 booted GNOME).
    root = image(tmp_path, "xfce", wayland=("gnome", "gnome-classic", "xfwl4"))
    assert helper.main(["liveuser", "--root", str(root)]) == 0
    assert "Session=xfwl4\n" in record(root)


def test_gnome_takes_the_plain_session_before_classic(tmp_path):
    root = image(tmp_path, "gnome", wayland=("gnome-classic", "gnome"), x11=("gnome-xorg",))
    assert helper.main(["liveuser", "--root", str(root)]) == 0
    assert "Session=gnome\n" in record(root)


def test_one_session_needs_no_record(tmp_path):
    root = image(tmp_path, "tuna", wayland=("shell",))
    assert helper.main(["liveuser", "--root", str(root)]) == 0
    assert not (root / "var/lib/AccountsService").exists()


def test_no_session_for_the_desktop_is_an_error_not_a_default(tmp_path):
    root = image(tmp_path, "xfce", wayland=("gnome", "plasma"))
    with pytest.raises(SystemExit, match="no session for desktop 'xfce'"):
        helper.main(["liveuser", "--root", str(root)])


def test_an_unknown_desktop_is_an_error(tmp_path):
    root = image(tmp_path, "mate", wayland=("mate",))
    with pytest.raises(SystemExit, match="unknown desktop"):
        helper.main(["liveuser", "--root", str(root)])


def test_the_live_setup_calls_the_helper_and_the_image_ships_it():
    setup = (ROOT / "installer-medium/live/usr/libexec/medium-live-setup").read_text()
    assert '/usr/libexec/medium-live-gdm-session "${user}"' in setup
    # Reached, not only invoked: the call comes before the hook loop and no
    # `exit` comes before it.
    head = setup[: setup.index("medium-live-gdm-session")]
    assert "\nexit" not in head
    assert "/usr/libexec/medium-live-gdm-session" in (ROOT / "installer-medium/Containerfile.live").read_text()


def test_the_live_image_rebuilds_the_initramfs_after_it_copies_the_dracut_files():
    """The initrd units did nothing: no step built the initramfs again
    (runs 45563432848 and 45568622066 booted with no live root overlay)."""
    text = (ROOT / "installer-medium/Containerfile.live").read_text()
    copy = text.index("COPY live/usr/ /usr/")
    rebuild = text.index("dracut --force --no-hostonly")
    assert copy < rebuild, "the initramfs build must come after the dracut files are in the image"
    # The build proves the effect, not only the call.
    assert "grep -q 'medium-live-root.service' /tmp/medium-initrd.list" in text[rebuild:]
    # No pipe into grep -q: with pipefail a match ends lsinitrd with SIGPIPE
    # and fails the build (measured on albacore:gnome, exit 141).
    assert "lsinitrd \"${img}\" |" not in text
    conf = (ROOT / "installer-medium/live/usr/lib/dracut/dracut.conf.d/60-medium-live.conf").read_text()
    assert "medium-live-root.service" in conf and "systemd-volatile-root" in conf


def test_the_live_root_overlay_reports_the_room_of_its_upper_layer():
    """A tmpfs that fills right after switch-root left albacore:kde (run 45938957311) with no
    sshd and nothing but ENOSPC on the console: the sizes go to the console first."""
    unit = (ROOT / "installer-medium/live/usr/lib/systemd/system/medium-live-root.service").read_text()
    reports = [l for l in unit.splitlines() if l.startswith("ExecStartPost=-") and "stat -f" in l]
    assert len(reports) == 1
    assert unit.index("ExecStart=/usr/lib/systemd/systemd-volatile-root") < unit.index(reports[0])
    assert "/sysroot" in reports[0] and "MemTotal" in reports[0]
    # systemd expands %S, %b, %f, %c and %d in an Exec line (run 45986427250 printed
    # /var/lib and a boot id for them): a statfs format needs %%.
    assert "%%S" in reports[0] and "%S" not in reports[0].replace("%%S", "")


def test_the_live_root_overlay_leaves_no_volatile_root_link_for_bootc():
    """sailfin:tuna run 46226800942 (tunaOS#5178): systemd-volatile-root makes
    /run/systemd/volatile-root, and bootc 1.15.2 (openSUSE) fails its GPT workaround on an
    existing link: `initramfs-setup: Error: GPT workaround ... File exists (os error 17)`,
    then the emergency shell. The overlay unit removes it, after the overlay is made."""
    unit = (ROOT / "installer-medium/live/usr/lib/systemd/system/medium-live-root.service").read_text()
    drops = [l for l in unit.splitlines() if l == "ExecStartPost=-/bin/rm -f /run/systemd/volatile-root"]
    assert len(drops) == 1
    assert unit.index("ExecStart=/usr/lib/systemd/systemd-volatile-root") < unit.index(drops[0])


def test_the_live_root_is_searchable_by_everyone():
    """sailfin:tuna run 46235468348 (tunaOS#5178): `stat /` read 700 on the live root, so every
    non-root service failed. The scope unit that runs after the root setup chmods /sysroot 0755."""
    unit = (ROOT / "installer-medium/live/usr/lib/systemd/system/medium-live-relabel-scope.service").read_text()
    assert "ExecStart=-/bin/chmod 0755 /sysroot" in unit.splitlines()


def test_pid_1_relabels_the_root_without_walking_into_usr_and_var():
    """albacore:kde, runs 45999648789 and 46012410055: relabel_tree("/") stays on one mount, and
    /usr and /var were none yet, so 32050 unlabelled Flatpak files (2.69 GB, under /var) were
    copied up into the 2 GiB tmpfs: 100% full, ENOSPC for everything, no sshd. /usr and /var
    are bound on themselves before PID 1 relabels."""
    root = ROOT / "installer-medium/live/usr/lib"
    unit = (root / "systemd/system/medium-live-relabel-scope.service").read_text()
    assert "ExecStart=-/bin/mount --bind /sysroot/usr /sysroot/usr" in unit
    assert "/bin/mount --bind /sysroot/var /sysroot/var" in unit
    assert "After=ostree-prepare-root.service bootc-root-setup.service" in unit
    assert "Before=initrd-root-fs.target" in unit
    assert "ConditionKernelCommandLine=tunaos.live" in unit and "ConditionPathExists=/etc/initrd-release" in unit
    for drop in ("ostree-prepare-root", "bootc-root-setup"):
        conf = (root / f"systemd/system/{drop}.service.d/10-medium-live.conf").read_text()
        assert "medium-live-relabel-scope.service" in conf
    assert "medium-live-relabel-scope.service" in (root / "dracut/dracut.conf.d/60-medium-live.conf").read_text()
    # The relabel list the walk starts from is the reason: "/" and "/etc".
    assert 'printf "/\\n/etc\\n"' in (root / "systemd/system/medium-live-root.service").read_text()


@pytest.mark.parametrize("seed", [False, True])
def test_a_btrfs_seed_boot_keeps_var_free_for_the_stateroot(tmp_path, seed):
    """bonito:gnome run 51502784899 (tunaOS#4908): /sysroot/var was bound on itself, so /var was a
    mount before ostree's var.mount started, and the live session wrote to
    /ostree/deploy/default/deploy/<checksum>.0/var. The migrated disk mounts
    /ostree/deploy/default/var, and the files written live were not there."""
    unit = (ROOT / "installer-medium/live/usr/lib/systemd/system/medium-live-relabel-scope.service").read_text()
    sprout = tmp_path / "medium-seed-zram"
    if seed:
        sprout.write_text("1\n")
    (tmp_path / "mount").write_text(f'#!/bin/sh\necho "$*" >>{tmp_path}/calls\n')
    (tmp_path / "mount").chmod(0o755)
    for line in unit.splitlines():
        if line.startswith("ExecStart=-") and "mount" in line:
            line = line.replace("/run/medium-seed-zram", str(sprout)).replace("/bin/mount", str(tmp_path / "mount"))
            subprocess.run(shlex.split(line.removeprefix("ExecStart=-")), check=False)
    calls = (tmp_path / "calls").read_text().splitlines()
    assert "--bind /sysroot/usr /sysroot/usr" in calls
    # On every other medium PID 1 relabels "/", and must not walk into /var.
    assert ("--bind /sysroot/var /sysroot/var" in calls) is not seed
    # The seed boot writes no relabel list: the unit that does is skipped.
    root_unit = (ROOT / "installer-medium/live/usr/lib/systemd/system/medium-live-root.service").read_text()
    assert "ConditionPathExists=!/run/medium-seed-zram" in root_unit


def run_autologin_block(root):
    """Run the Python block of medium-live-setup on a fixture root."""
    import os
    import re
    import subprocess
    import sys

    setup = (ROOT / "installer-medium/live/usr/libexec/medium-live-setup").read_text()
    block = re.search(r"python3 - <<'PY'\n(.*?)\nPY\n", setup, flags=re.S).group(1)
    return subprocess.run(
        [sys.executable, "-c", block],
        env={**os.environ, "MEDIUM_LIVE_ROOT": str(root)},
        capture_output=True,
        text=True,
        check=False,
    )


def test_plasma_login_manager_gets_autologin_with_the_session_of_the_image(tmp_path):
    """bonito:kde starts plasmalogin, not SDDM: its first live boot stopped
    at the greeter (run 45594868276). Layout as measured on that image."""
    (tmp_path / "etc/plasmalogin.conf.d").mkdir(parents=True)
    (tmp_path / "etc/plasmalogin.conf").write_text("[Autologin]\n")
    (tmp_path / "etc/sddm.conf.d").mkdir(parents=True)
    (tmp_path / "usr/share/wayland-sessions").mkdir(parents=True)
    (tmp_path / "usr/share/wayland-sessions/plasma.desktop").write_text("[Desktop Entry]\n")
    done = run_autologin_block(tmp_path)
    assert done.returncode == 0, done.stderr
    want = "[Autologin]\nUser=liveuser\nSession=plasma\n"
    assert (tmp_path / "etc/plasmalogin.conf.d/medium-live.conf").read_text() == want
    assert (tmp_path / "etc/sddm.conf.d/medium-live.conf").read_text() == want
    assert not (tmp_path / "etc/gdm").exists()
    # No lock screen over the installer (run 45601458778 showed one).
    assert (tmp_path / "etc/xdg/kscreenlockerrc").read_text().count("Autolock=false") == 1
    assert "AutoSuspendAction=0" in (tmp_path / "etc/xdg/powerdevilrc").read_text()


def test_the_installer_keeps_the_keyboard_on_plasma(tmp_path):
    """Passwords typed in bonito:kde went nowhere (run 53042133933)."""
    import configparser

    (tmp_path / "etc/plasmalogin.conf.d").mkdir(parents=True)
    (tmp_path / "usr/share/wayland-sessions").mkdir(parents=True)
    (tmp_path / "usr/share/wayland-sessions/plasma.desktop").write_text("[Desktop Entry]\n")
    assert run_autologin_block(tmp_path).returncode == 0

    def read(name):
        config = configparser.ConfigParser()
        config.read(tmp_path / "etc/xdg" / name)
        return config

    # Above 1 (Low), KWin asks before a new window takes the focus.
    assert read("kwinrc").getint("Windows", "FocusStealingPreventionLevel") > 1
    rules = read("kwinrulesrc")
    rule = rules[rules["General"]["rules"]]
    install = (ROOT / "installer-medium/frontends/kde/install.sh").read_text()
    assert f"fe_install_rune kde {rule['wmclass']}\n" in install
    assert (rule["fsplevel"], rule["fsplevelrule"]) == ("0", "2")
    assert read("plasma-welcomerc")["General"]["LastSeenVersion"]


def test_a_plasma_display_manager_with_no_plasma_session_is_an_error(tmp_path):
    (tmp_path / "etc/plasmalogin.conf.d").mkdir(parents=True)
    done = run_autologin_block(tmp_path)
    assert done.returncode != 0
    assert "no plasma session file" in done.stderr


def test_gdm_autologin_is_written_only_where_gdm_is(tmp_path):
    (tmp_path / "etc/gdm").mkdir(parents=True)
    assert run_autologin_block(tmp_path).returncode == 0
    assert "AutomaticLogin = liveuser" in (tmp_path / "etc/gdm/custom.conf").read_text()
    assert not (tmp_path / "etc/plasmalogin.conf.d").exists()


@pytest.mark.parametrize(("groups", "want"), [(("wheel",), "wheel"), (("sudo",), "sudo")])
def test_the_live_account_joins_the_admin_group_the_base_has(tmp_path, groups, want):
    """Ubuntu and Debian have no wheel group: `useradd --groups wheel` stopped
    medium-live-setup, and gurnard:pantheon booted with no live account
    (run 45819002208)."""
    import subprocess

    setup = (ROOT / "installer-medium/live/usr/libexec/medium-live-setup").read_text()
    head = setup[: setup.index("passwd --delete")]
    stubs = tmp_path / "bin"
    stubs.mkdir()
    log = tmp_path / "useradd.args"
    for name, body in (
        ("id", "exit 1"),
        ("getent", 'case " ' + " ".join(groups) + ' " in *" $2 "*) exit 0 ;; esac; exit 2'),
        ("useradd", f'printf "%s\\n" "$@" >"{log}"'),
    ):
        stub = stubs / name
        stub.write_text(f"#!/bin/bash\n{body}\n")
        stub.chmod(0o755)
    subprocess.run(["bash", "-c", head], check=True, env={"PATH": f"{stubs}:/usr/bin:/bin"})
    args = log.read_text().split("\n")
    assert args[args.index("--groups") + 1] == want


def test_sshd_starts_on_systemd_255_only_with_the_harness_credential():
    """systemd 255 (Ubuntu 24.04) ignores systemd.unit-dropin.* credentials,
    so the harness credential started no sshd on gurnard (run 45819002208)."""
    unit = (ROOT / "installer-medium/live/usr/lib/systemd/system/medium-e2e-ssh.service").read_text()
    assert "ConditionCredential=ssh.ephemeral-authorized_keys-all" in unit
    assert "start sshd.service" in unit and "start ssh.service" in unit
    assert "WantedBy=multi-user.target" in unit
    containerfile = (ROOT / "installer-medium/Containerfile.live").read_text()
    assert "medium-e2e-ssh.service" in containerfile[containerfile.index("systemctl enable"):]
    harness = (ROOT / "scripts/installer-e2e/run_e2e.py").read_text()
    assert '("ssh.ephemeral-authorized_keys-all", key' in harness


def test_the_target_disk_is_no_volume_of_the_live_desktop(tmp_path):
    """XFCE put a "luks-root" icon on the desktop (run 45681331980,
    usb-4-unlock.png): the LUKS partition that systemd-repart had just made.
    Falsification: without the block there is no rule at all."""
    assert run_autologin_block(tmp_path).returncode == 0
    rules = (tmp_path / "run/udev/rules.d/99-medium-live-target.rules").read_text().splitlines()
    assert len(rules) == 2
    assert all(r.startswith('SUBSYSTEM=="block", ') and r.endswith('ENV{UDISKS_IGNORE}="1"') for r in rules)
    # repart's label prefix, and fishermand's mapper names.
    assert 'ENV{ID_FS_LABEL}=="luks-*"' in rules[0] and 'ENV{ID_FS_TYPE}=="crypto_LUKS"' in rules[0]
    assert 'ENV{DM_NAME}=="fishermand-*"' in rules[1]
    # Any other LUKS disk of the person stays in view: no rule without a match
    # on what the installer makes.
    setup = (ROOT / "installer-medium/live/usr/libexec/medium-live-setup").read_text()
    assert setup.index("99-medium-live-target.rules") < setup.index("udevadm control --reload")


@pytest.mark.parametrize(
    ("cmdline", "existing", "want"),
    [
        ("BOOT_IMAGE=/x ro tunaos.live locale.LANG=en_US.UTF-8 quiet", None, "LANG=en_US.UTF-8\n"),
        ("ro tunaos.live locale.LANG=de_DE.UTF-8", "LANG=fr_FR.UTF-8\n", "LANG=fr_FR.UTF-8\n"),
        ("ro tunaos.live quiet", None, None),
        # The image's fallback file (run 45994792936): its C.UTF-8 line gives way.
        (
            "ro tunaos.live locale.LANG=en_US.UTF-8",
            '# This is the fallback locale configuration provided by systemd.\n\nLANG="C.UTF-8"\n',
            "# This is the fallback locale configuration provided by systemd.\n\nLANG=en_US.UTF-8\n",
        ),
        ("ro tunaos.live locale.LANG=en_US.UTF-8", "LANG=C\nLC_TIME=de_DE.UTF-8\n", "LC_TIME=de_DE.UTF-8\nLANG=en_US.UTF-8\n"),
        ("ro tunaos.live quiet", 'LANG="C.UTF-8"\n', 'LANG="C.UTF-8"\n'),
    ],
)
def test_the_live_language_is_in_locale_conf(tmp_path, cmdline, existing, want):
    run_locale_block(tmp_path, cmdline, existing, want)


@pytest.mark.parametrize(
    ("locale_dir", "existing", "want"),
    [
        # A composefs medium (Ubuntu, Debian) has no kernel argument, the
        # image has the locale (grouper:tuna run 46218273140, tunaOS#5177).
        ("dir", "LANG=C.UTF-8\n", "LANG=en_US.UTF-8\n"),
        ("dir", None, "LANG=en_US.UTF-8\n"),
        ("archive", "LANG=C.UTF-8\n", "LANG=en_US.UTF-8\n"),
        # No such locale in the image: the file stays.
        (None, "LANG=C.UTF-8\n", "LANG=C.UTF-8\n"),
        # A language the file already has stays.
        ("dir", "LANG=fr_FR.UTF-8\n", "LANG=fr_FR.UTF-8\n"),
    ],
)
def test_the_live_language_falls_back_to_the_image_locale(tmp_path, locale_dir, existing, want):
    """add-live-entry.sh cannot see /usr of a composefs image, so no
    locale.LANG argument is set; the live root has the locale itself."""
    locales = tmp_path / "locale"
    locales.mkdir()
    if locale_dir == "dir":
        (locales / "en_US.utf8").mkdir()
    elif locale_dir == "archive":
        (locales / "locale-archive").write_bytes(b"\0en_US.utf8\0")
    run_locale_block(tmp_path, "ro tunaos.live quiet", existing, want, {"MEDIUM_LIVE_LOCALE_DIR": str(locales)})


def run_locale_block(tmp_path, cmdline, existing, want, extra_env=None):
    """localed writes no file when the chosen language equals its environment
    (the locale.LANG kernel argument), so systemd-firstboot --copy-locale had
    nothing to carry (albacore:gnome run 45897637330, tunaOS#5064)."""
    import subprocess

    setup = (ROOT / "installer-medium/live/usr/libexec/medium-live-setup").read_text()
    start = setup.index("locale_conf=")
    block = setup[start : setup.index("\nfi\n", start) + 4]
    (tmp_path / "etc").mkdir()
    conf = tmp_path / "etc/locale.conf"
    if existing is not None:
        conf.write_text(existing)
    (tmp_path / "cmdline").write_text(cmdline + "\n")
    env = {
        "MEDIUM_LIVE_ROOT": str(tmp_path),
        "MEDIUM_LIVE_CMDLINE": str(tmp_path / "cmdline"),
        "PATH": "/usr/bin:/bin",
        # The host's locales must not decide a test: an empty directory by default.
        "MEDIUM_LIVE_LOCALE_DIR": str(tmp_path / "no-locales"),
        **(extra_env or {}),
    }
    subprocess.run(["bash", "-euo", "pipefail", "-c", block], check=True, env=env)
    assert (conf.read_text() if conf.exists() else None) == want


def test_accounts_daemon_is_restarted_so_it_reads_the_record_on_a_real_boot(tmp_path, monkeypatch):
    # Brussels, run 45915937930: the record was written after accounts-daemon
    # had cached the live user, and GDM started GNOME.
    calls = []
    monkeypatch.setattr(helper.subprocess, "run", lambda cmd, check: calls.append((cmd, check)))
    root = image(tmp_path, "xfce", wayland=("gnome", "xfwl4"))
    assert helper.main(["liveuser", "--root", str(root)]) == 0
    assert calls == [], "a test root must never restart the host's accounts-daemon"
    helper.refresh_accounts_daemon(Path("/"))
    assert calls == [(["systemctl", "try-restart", "accounts-daemon.service"], False)]


@pytest.mark.parametrize(
    ("env_lang", "conf", "want"),
    [
        # The session has no language: the live one from /etc/locale.conf.
        (None, "LANG=en_US.UTF-8\n", "en_US.UTF-8"),
        ("C.UTF-8", 'LANG="de_DE.UTF-8"\n', "de_DE.UTF-8"),
        ("", "FOO=1\nLANG=fr_FR.UTF-8\n", "fr_FR.UTF-8"),
        # A language the session already has stays.
        ("es_ES.UTF-8", "LANG=en_US.UTF-8\n", "es_ES.UTF-8"),
        # Nothing real to hand over: nothing is set.
        (None, "LANG=C.UTF-8\n", ""),
        (None, None, ""),
    ],
)
def test_gnome_setup_starts_with_the_live_language(tmp_path, env_lang, conf, want):
    """gnome-setup selects its language row and orders the keyboard list from
    LANG. Without it the language page showed no row selected and the keyboard
    page selected and sent the first of all layouts, "af" (albacore:gnome run
    45986432736, tunaOS#5064)."""
    import subprocess

    script = ROOT / "installer-medium/frontends/gnome/medium-live-gnome-setup"
    assert script.stat().st_mode & 0o111
    (tmp_path / "etc").mkdir()
    if conf is not None:
        (tmp_path / "etc/locale.conf").write_text(conf)
    fake = tmp_path / "gnome-setup"
    fake.write_text('#!/usr/bin/bash\nprintf "%s|%s" "${LANG-unset}" "$*"\n')
    fake.chmod(0o755)
    env = {"MEDIUM_LIVE_ROOT": str(tmp_path), "MEDIUM_GNOME_SETUP": str(fake), "PATH": "/usr/bin:/bin"}
    if env_lang is not None:
        env["LANG"] = env_lang
    out = subprocess.run(["bash", str(script), "--flag"], check=True, env=env, capture_output=True, text=True).stdout
    got, args = out.split("|")
    assert args == "--flag"
    assert got == (want or env_lang or "unset")


def test_the_live_layer_skips_fsck_so_a_read_only_esp_does_not_fail_boot_mount():
    dropin = ROOT / "installer-medium/live/usr/lib/systemd/system/systemd-fsck@.service.d/50-medium-live.conf"
    lines = [l for l in dropin.read_text().splitlines() if l and not l.startswith("#")]
    assert lines == ["[Unit]", "ConditionKernelCommandLine=!tunaos.live"]


@pytest.mark.parametrize("name", ["sysinstall", "cryptenroll"])
def test_the_live_layer_masks_the_native_systemd_socket_that_fishermand_replaces(name):
    """Arch ships and enables systemd-sysinstall.socket and systemd-cryptenroll.socket on the
    paths fishermand serves; the native one answered ListCandidateDevices (marlin:tuna run
    46207260422)."""
    live = ROOT / "installer-medium/live/usr/lib/systemd/system"
    dropin = live / f"systemd-{name}.socket.d/50-medium-live.conf"
    lines = [l for l in dropin.read_text().splitlines() if l and not l.startswith("#")]
    assert lines == ["[Unit]", "ConditionKernelCommandLine=!tunaos.live"]
    ours = (live / f"fishermand-{name}.socket").read_text()
    assert f"ListenStream=/run/systemd/io.systemd.{'SysInstall' if name == 'sysinstall' else 'CryptEnroll'}" in ours


FOCUS = ROOT / "installer-medium/live/usr/libexec/medium-live-session-focus"


def run_focus(tmp_path, sessions, active):
    """Run medium-live-session-focus against a fake loginctl; return what it activated.

    `sessions` maps an id to (class, name, seat); `active` is the seat's active session."""
    import os
    import stat
    import subprocess

    state = tmp_path / "sessions"
    state.mkdir()
    for sid, (cls, name, seat) in sessions.items():
        (state / sid).write_text(f"Class={cls}\nName={name}\nSeat={seat}\n")
    (state / "ACTIVE").write_text(active)
    log = tmp_path / "activated"
    log.write_text("")
    fake = tmp_path / "bin"
    fake.mkdir()
    loginctl = fake / "loginctl"
    loginctl.write_text(
        f"""#!/usr/bin/bash
S={state}
case "$1" in
list-sessions) for f in $(ls $S | grep -v ACTIVE); do echo "$f 1000 x seat0"; done ;;
show-seat) cat $S/ACTIVE; echo ;;
show-session) cat $S/$2 ;;
activate) echo "$2" >>{log} ;;
esac
"""
    )
    loginctl.chmod(loginctl.stat().st_mode | stat.S_IXUSR)
    env = {
        **os.environ,
        "PATH": f"{fake}:{os.environ['PATH']}",
        "MEDIUM_LIVE_FOCUS_TIMEOUT": "1",
        "MEDIUM_LIVE_FOCUS_INTERVAL": "1",
    }
    subprocess.run([str(FOCUS), "liveuser"], env=env, check=True, capture_output=True, timeout=30)
    return log.read_text().split()


def test_a_greeter_in_front_of_the_live_session_is_switched_away_from(tmp_path):
    """brussels:xfce pod run 45937699961: session 1 Active=no, greeter c4 Active=yes."""
    sessions = {
        "1": ("user", "liveuser", "seat0"),
        "2": ("manager", "liveuser", ""),
        "c4": ("greeter", "gdm-greeter", "seat0"),
    }
    assert run_focus(tmp_path, sessions, "c4") == ["1"]


def test_the_session_in_front_is_left_alone_when_it_is_not_a_greeter_or_already_the_live_one(tmp_path):
    sessions = {
        "1": ("user", "liveuser", "seat0"),
        "c4": ("greeter", "gdm-greeter", "seat0"),
        "5": ("user", "someone", "seat0"),
    }
    for n, active in enumerate(("1", "5")):
        (tmp_path / str(n)).mkdir()
        assert run_focus(tmp_path / str(n), sessions, active) == []


def test_a_greeter_with_no_live_session_behind_it_is_not_switched_away_from(tmp_path):
    sessions = {
        "2": ("manager", "liveuser", ""),
        "c4": ("greeter", "gdm-greeter", "seat0"),
        "9": ("user", "liveuser", "seat1"),
    }
    assert run_focus(tmp_path, sessions, "c4") == []


def test_the_focus_service_runs_on_live_boots_and_the_image_enables_it():
    unit = (ROOT / "installer-medium/live/usr/lib/systemd/system/medium-live-session-focus.service").read_text()
    assert "ConditionKernelCommandLine=tunaos.live" in unit
    assert "ExecStart=/usr/libexec/medium-live-session-focus liveuser" in unit
    containerfile = (ROOT / "installer-medium/Containerfile.live").read_text()
    assert "/usr/libexec/medium-live-session-focus" in containerfile
    assert "medium-live-session-focus.service" in containerfile[containerfile.index("systemctl enable"):]


KMSCON_START = "# No kmscon on the VTs of the live session."


def run_kmscon_block(tmp_path, has_unit):
    """Run the kmscon block of medium-live-setup with a recording systemctl."""
    import subprocess

    text = (ROOT / "installer-medium/live/usr/libexec/medium-live-setup").read_text()
    start = text.index(KMSCON_START)
    block = text[start:text.index("\nfi\n", start) + 4]
    stubs = tmp_path / "bin"
    stubs.mkdir()
    calls = tmp_path / "calls"
    (stubs / "systemctl").write_text(
        "#!/bin/sh\n"
        f'echo "$*" >>"{calls}"\n'
        f'[ "$1" != cat ] || exit {0 if has_unit else 1}\n'
    )
    (stubs / "systemctl").chmod(0o755)
    subprocess.run(["bash", "-euo", "pipefail", "-c", block], check=True,
                   env={"PATH": f"{stubs}:/usr/bin:/bin"})
    return calls.read_text().splitlines()


def test_the_live_boot_masks_kmscon_for_this_boot_only(tmp_path):
    calls = run_kmscon_block(tmp_path, has_unit=True)
    assert "mask --runtime kmsconvt@.service" in calls


def test_an_image_without_kmscon_masks_nothing(tmp_path):
    calls = run_kmscon_block(tmp_path, has_unit=False)
    assert not [c for c in calls if c.startswith("mask")]
