"""A switch from another desktop must still reach a login screen.

Ohio on an Apple Silicon Mac that came from Aurora kept Aurora's
display-manager.service link and stopped without a login screen. These run the
shipped generator, repair and build-time record over a fake root.
"""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
GENERATOR = ROOT / "system_files/usr/lib/systemd/system-generators/tunaos-login-screen"
REPAIR = ROOT / "system_files/usr/libexec/tunaos/login-screen-repair"
RECORD = ROOT / "build_scripts/record-login-screen.sh"
UNITS = "usr/lib/systemd/system"
LINK = "etc/systemd/system/display-manager.service"


def write(root, path, text=""):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)
    return target


def link(root, path, to):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    os.symlink(to, target)


def image(root, dm="gdm.service"):
    write(root, f"{UNITS}/{dm}")
    write(root, f"{UNITS}/graphical.target")
    write(root, "usr/lib/tunaos/display-manager", dm + "\n")


def run(script, root, *args):
    return subprocess.run([str(script), *args], env={**os.environ, "TUNAOS_ROOT": str(root)},
                          capture_output=True, text=True, check=True)


def generate(root, tmp_path):
    early = tmp_path / "early"
    early.mkdir()
    run(GENERATOR, root, str(tmp_path / "normal"), str(early), str(tmp_path / "late"))
    return {p.name: os.readlink(p) for p in early.iterdir()}


@pytest.mark.parametrize("old", [
    "/usr/lib/systemd/system/plasmalogin.service",  # Aurora, Kinoite
    "/lib/systemd/system/gdm3.service",             # Ubuntu
    "/usr/lib/systemd/system/sddm.service",
])
def test_a_link_to_a_missing_login_screen_starts_the_images_own(tmp_path, old):
    root = tmp_path / "root"
    image(root, "greetd.service")
    link(root, LINK, old)
    assert generate(root, tmp_path) == {"display-manager.service": "/usr/lib/systemd/system/greetd.service"}
    assert os.readlink(root / LINK) == old  # /etc is never written


def test_a_leftover_mask_on_the_images_login_screen_is_overridden(tmp_path):
    root = tmp_path / "root"
    image(root)
    link(root, LINK, "/usr/lib/systemd/system/sddm.service")
    link(root, "etc/systemd/system/gdm.service", "/dev/null")
    assert generate(root, tmp_path)["gdm.service"] == "/usr/lib/systemd/system/gdm.service"


def test_a_dangling_vendor_alias_does_not_count_as_installed(tmp_path):
    root = tmp_path / "root"
    image(root)
    link(root, f"{UNITS}/gdm3.service", "sddm.service")  # names nothing here
    link(root, LINK, "/lib/systemd/system/gdm3.service")
    assert "display-manager.service" in generate(root, tmp_path)


def test_a_working_relative_link_is_left_alone(tmp_path):
    root = tmp_path / "root"
    image(root)
    write(root, f"{UNITS}/sddm.service")
    link(root, LINK, "../../../usr/lib/systemd/system/sddm.service")
    assert generate(root, tmp_path) == {}


@pytest.mark.parametrize("choice", ["working", "alias", "local", "masked", "absent"])
def test_a_persons_choice_is_left_alone(tmp_path, choice):
    root = tmp_path / "root"
    image(root)
    link(root, f"{UNITS}/gdm3.service", "gdm.service")
    if choice == "working":
        write(root, f"{UNITS}/sddm.service")
        link(root, LINK, "/usr/lib/systemd/system/sddm.service")
    elif choice == "alias":
        link(root, LINK, "/lib/systemd/system/gdm3.service")
    elif choice == "local":
        write(root, "etc/systemd/system/ly.service")
        link(root, LINK, "/etc/systemd/system/ly.service")
    elif choice == "masked":
        link(root, LINK, "/dev/null")
        link(root, "etc/systemd/system/gdm.service", "/dev/null")
    assert generate(root, tmp_path) == {}


def test_a_broken_default_target_boots_to_graphical(tmp_path):
    root = tmp_path / "root"
    image(root)
    link(root, "etc/systemd/system/default.target", "/usr/lib/systemd/system/plasma.target")
    assert generate(root, tmp_path) == {"default.target": "/usr/lib/systemd/system/graphical.target"}


def test_an_image_without_a_login_screen_is_left_alone(tmp_path):
    root = tmp_path / "root"
    link(root, LINK, "/usr/lib/systemd/system/sddm.service")
    assert generate(root, tmp_path) == {}


def test_the_repair_replaces_a_default_display_manager_that_is_not_installed(tmp_path):
    root = tmp_path / "root"
    write(root, "usr/bin/sddm").chmod(0o755)
    write(root, "usr/lib/tunaos/default-display-manager", "/usr/bin/sddm\n")
    write(root, "etc/X11/default-display-manager", "/usr/sbin/gdm3\n")
    write(root, "etc/passwd")
    run_repair_without_sysusers(root, tmp_path)
    assert (root / "etc/X11/default-display-manager").read_text() == "/usr/bin/sddm\n"
    assert (root / "etc/X11/default-display-manager.before-switch").read_text() == "/usr/sbin/gdm3\n"


def test_the_repair_keeps_an_installed_default_display_manager(tmp_path):
    root = tmp_path / "root"
    write(root, "usr/sbin/lightdm").chmod(0o755)
    write(root, "usr/lib/tunaos/default-display-manager", "/usr/bin/sddm\n")
    write(root, "etc/X11/default-display-manager", "/usr/sbin/lightdm\n")
    write(root, "etc/passwd")
    run_repair_without_sysusers(root, tmp_path)
    assert (root / "etc/X11/default-display-manager").read_text() == "/usr/sbin/lightdm\n"


def test_the_repair_matches_a_repaired_unit_in_default_display_manager(tmp_path):
    root = tmp_path / "root"
    write(root, "usr/sbin/lightdm").chmod(0o755)
    write(root, "usr/lib/tunaos/default-display-manager", "/usr/sbin/gdm3\n")
    write(root, "etc/X11/default-display-manager", "/usr/sbin/lightdm\n")
    write(root, "etc/passwd")
    # The generator had to start the image's own login screen on this boot.
    link(root, "run/systemd/generator.early/display-manager.service", "/usr/lib/systemd/system/gdm.service")
    run_repair_without_sysusers(root, tmp_path)
    assert (root / "etc/X11/default-display-manager").read_text() == "/usr/sbin/gdm3\n"


@pytest.mark.parametrize("declared, owner_matches, changed", [
    (True, False, True),   # stale state is given back
    (True, True, False),   # correct state is not touched
    (False, False, False),  # an account this image does not declare
])
def test_the_repair_gives_greeter_state_back_only_when_it_should(tmp_path, declared, owner_matches, changed):
    root = tmp_path / "root"
    write(root, "var/lib/gdm/state")
    uid = os.getuid() if owner_matches else os.getuid() + 1
    write(root, "etc/passwd", f"gdm:x:{uid}:{uid}::/var/lib/gdm:/usr/sbin/nologin\n")
    if declared:
        write(root, "usr/lib/sysusers.d/gdm.conf", "u gdm - - /var/lib/gdm\n")
    else:
        write(root, "usr/lib/sysusers.d/gdm.conf", "g gdm -\n")
    calls = run_repair_without_sysusers(root, tmp_path)
    assert bool(calls) is changed


def test_stale_files_in_a_correct_greeter_home_are_given_back(tmp_path):
    root = tmp_path / "root"
    stale = write(root, "var/lib/lightdm/old")
    if os.geteuid() == 0:
        os.chown(stale, 4242, 4242)  # otherwise it is the test user's, not root's
    write(root, "etc/passwd", "lightdm:x:4243:4243::/var/lib/lightdm:/bin/false\n")
    write(root, "usr/lib/sysusers.d/lightdm.conf", "u lightdm - - /var/lib/lightdm\n")
    # The directory itself already has the right owner, as after tmpfiles.
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    write(stubs, "stat", "#!/bin/sh\necho 4243\n").chmod(0o755)
    assert run_repair_without_sysusers(root, tmp_path)


def run_repair_without_sysusers(root, tmp_path):
    # The test host's systemd-sysusers would read the fake root; a stub keeps
    # these cases to the script's own steps.
    stubs = tmp_path / "stubs"
    stubs.mkdir(exist_ok=True)
    write(stubs, "systemd-sysusers", "#!/bin/sh\n").chmod(0o755)
    calls = tmp_path / "chown-calls"
    write(stubs, "chown", f'#!/bin/sh\necho "$@" >>"{calls}"\n').chmod(0o755)
    subprocess.run([str(REPAIR)], check=True, capture_output=True, env={
        **os.environ, "TUNAOS_ROOT": str(root), "PATH": f"{stubs}:{os.environ['PATH']}"})
    return calls.read_text().splitlines() if calls.exists() else []


def test_the_build_records_the_login_screen_and_undeclared_accounts(tmp_path):
    root = tmp_path / "root"
    write(root, f"{UNITS}/gdm.service")
    link(root, f"{UNITS}/gdm3.service", "gdm.service")
    link(root, LINK, "/lib/systemd/system/gdm3.service")
    write(root, "etc/X11/default-display-manager", "/usr/sbin/gdm3\n")
    write(root, "etc/passwd", "lightdm:x:103:106:Light Display Manager:/var/lib/lightdm:/bin/false\n"
                              "gdm:x:42:42::/var/lib/gdm:/usr/sbin/nologin\n")
    write(root, "etc/group", "video:x:44:lightdm\n")
    write(root, "usr/lib/sysusers.d/gdm.conf", 'u gdm 42 "GNOME Display Manager" /var/lib/gdm\n')
    run(RECORD, root)
    assert (root / "usr/lib/tunaos/display-manager").read_text() == "gdm.service\n"
    assert (root / "usr/lib/tunaos/default-display-manager").read_text() == "/usr/sbin/gdm3\n"
    declared = (root / "usr/lib/sysusers.d/zz-tunaos-login-screen.conf").read_text()
    assert declared == ('u lightdm 103 "Light Display Manager" /var/lib/lightdm /bin/false\n'
                        "m lightdm video\n")
    if shutil.which("systemd-sysusers"):
        subprocess.run(["systemd-sysusers", "--dry-run", f"--root={root}"], check=True,
                       capture_output=True)


def test_every_desktop_build_path_records_the_login_screen():
    for path in ("build_scripts/desktop/install-desktop.sh",
                 "build_scripts/desktop/configure-desktop-runtime.sh"):
        assert "build_scripts/record-login-screen.sh" in (ROOT / path).read_text(), path


def test_the_repair_unit_is_enabled_from_usr():
    wants = ROOT / "system_files/usr/lib/systemd/system/graphical.target.wants"
    # /etc is what a switch carries over, so enablement must not live there.
    assert os.readlink(wants / "tunaos-login-screen.service") == "../tunaos-login-screen.service"
    assert os.access(GENERATOR, os.X_OK) and os.access(REPAIR, os.X_OK)
