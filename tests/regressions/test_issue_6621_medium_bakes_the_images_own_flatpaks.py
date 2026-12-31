"""#6621: the ohio:tuna medium bakes the apps the Ohio image declares.

bake-flatpaks.sh read only [flatpak_preinstall] in tunaos.toml. Ohio declares a
larger set in its own preinstall.d (Blueshell, its only terminal, among them),
so an offline install from the medium lacked those apps, and the check passed
because it compared the store with the same smaller table.

Falsification: behavioural. image-set.py, install-apps.sh and
check-flatpak-medium.py run in the order bake-flatpaks.sh runs them, against a
fixture root and a stub flatpak with a file as its store. An app that the image
declares and the bake leaves out fails the check. The wiring tests fail when
ohio:tuna goes back to the table, or when another cell leaves it.
"""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FLATPAK = ROOT / "installer-medium/flatpak"
CHECK = ROOT / "scripts/check-flatpak-medium.py"

STUB = """#!/usr/bin/env bash
echo "$*" >> "$STUB/calls"
case "$1" in
remote-ls) cat "$STUB/remote-${!#}" ;;
remote-info) grep -qx "${4/\\/\\// }" "$STUB/remote-$3" ;;
install) ref="${*: -1}"; remote="${*: -2:1}"
  grep -qx "${ref/\\/\\// }" "$STUB/remote-$remote" || exit 1
  echo "${ref/\\/\\// }" >> "$STUB/store/refs" ;;
list) grep -v '^org.gtk.' "$STUB/store/refs" ;;
esac
"""


def entry(name, branch="stable", extra=""):
    return f"[Flatpak Preinstall {name}]\nBranch={branch}\n{extra}\n"


@pytest.fixture
def medium(tmp_path):
    (tmp_path / "flatpak").write_text(STUB)
    (tmp_path / "flatpak").chmod(0o755)
    (tmp_path / "store").mkdir()
    (tmp_path / "remote-flathub").write_text(
        "org.gnome.TextEditor stable\norg.gtk.Gtk3theme.adw-gtk3 3.22\n"
    )
    (tmp_path / "remote-flatpark").write_text("org.tunaos.blueshell stable\n")
    usr = tmp_path / "root/usr/share/flatpak/preinstall.d"
    usr.mkdir(parents=True)
    (usr / "a.preinstall").write_text(
        entry("org.gnome.TextEditor") + entry("org.tunaos.blueshell", extra="IsRuntime=false\n")
    )
    (usr / "b.preinstall").write_text(entry("org.gtk.Gtk3theme.adw-gtk3", "3.22", "IsRuntime=true\n"))
    return tmp_path


def run(medium, *command, **kwargs):
    env = {"PATH": f"{medium}:/usr/bin:/bin", "STUB": str(medium)}
    return subprocess.run(command, env=env, capture_output=True, text=True, **kwargs)


def image_set(medium, arch="x86_64"):
    return run(
        medium, "python3", str(FLATPAK / "image-set.py"), str(medium / "root"), "--arch", arch,
        "--remote", "flathub=flathub", "--remote", "flatpark=flatpark", "--apps-out", str(medium / "apps"),
    )


def bake(medium, lines, arch="x86_64"):
    script = f"""set -euo pipefail
source {FLATPAK}/install-apps.sh
REMOTE=flathub
session=()
bake_install_apps {arch}
bake_absent_args
python3 {CHECK} --desktop tuna --store $STUB/store --declared $STUB/apps "${{absent[@]}}"
"""
    return run(medium, "bash", "-c", script, input=lines)


def test_the_declared_apps_and_runtimes_are_baked_from_the_remote_that_has_them(medium):
    declared = image_set(medium)
    assert declared.returncode == 0, declared.stderr
    assert declared.stdout.splitlines() == [
        "org.gnome.TextEditor stable flathub",
        "org.tunaos.blueshell stable flatpark",
        "org.gtk.Gtk3theme.adw-gtk3 3.22 flathub",
    ]
    baked = bake(medium, declared.stdout)
    assert baked.returncode == 0, baked.stderr
    assert "org.gtk.Gtk3theme.adw-gtk3 3.22" in (medium / "store/refs").read_text()


def test_the_check_names_a_declared_app_that_was_not_baked(medium):
    lines = image_set(medium).stdout.splitlines(keepends=True)
    result = bake(medium, "".join(line for line in lines if "blueshell" not in line))
    assert result.returncode != 0
    assert "missing from the medium: org.tunaos.blueshell" in result.stderr


def test_an_unpublished_app_fails_x86_64_and_is_skipped_by_name_elsewhere(medium):
    (medium / "remote-flatpark").write_text("")
    failed = image_set(medium)
    assert failed.returncode == 1
    assert "org.tunaos.blueshell//stable" in failed.stderr
    declared = image_set(medium, "aarch64")
    assert declared.returncode == 0, declared.stderr
    baked = bake(medium, declared.stdout, "aarch64")
    assert baked.returncode == 0, baked.stderr
    assert "org.tunaos.blueshell" in baked.stdout
    assert "blueshell" not in (medium / "store/refs").read_text()


def test_a_remote_that_cannot_be_listed_fails_on_every_architecture(medium):
    (medium / "remote-flatpark").unlink()
    result = image_set(medium, "aarch64")
    assert result.returncode == 1
    assert "flatpark" in result.stderr


def test_etc_overrides_usr_and_a_masked_file_declares_nothing(medium):
    etc = medium / "root/etc/flatpak/preinstall.d"
    etc.mkdir(parents=True)
    (etc / "z.preinstall").write_text("[Flatpak Preinstall org.gnome.TextEditor]\nInstall=false\n")
    (etc / "y.preinstall").symlink_to("/dev/null")
    assert "TextEditor" not in image_set(medium).stdout


@pytest.mark.parametrize("content", [None, "", "not a key file\n", entry("a.b.c", extra="IsRuntime=true\n")])
def test_an_empty_or_unreadable_declaration_fails(medium, content):
    for path in (medium / "root/usr/share/flatpak/preinstall.d").iterdir():
        path.unlink()
    if content is not None:
        (medium / "root/usr/share/flatpak/preinstall.d/a.preinstall").write_text(content)
    result = image_set(medium)
    assert result.returncode == 1
    assert not result.stdout


def _policy():
    spec = importlib.util.spec_from_file_location("tunaos_config", ROOT / "scripts/lib/tunaos_config.py")
    config = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(config)
    return config.installer_medium_policy(), config.load(ROOT / "tunaos.toml")


def test_only_ohio_takes_its_set_from_the_image():
    policy, primary = _policy()
    assert [row["cell"] for row in policy.resolve(primary) if row["flatpak_set"]] == ["ohio:tuna"]


def test_an_unknown_set_source_is_refused():
    policy, primary = _policy()
    next(c for c in primary["installer_medium"]["cells"] if c["cell"] == "ohio:tuna")["flatpak_set"] = "table"
    with pytest.raises(policy.MediumError, match="flatpak_set"):
        policy.resolve(primary)


@pytest.mark.parametrize("cell, from_image", [("ohio:tuna", True), ("tromso:kde", False)])
def test_the_bake_and_the_disk_size_follow_the_cell(cell, from_image):
    command = [str(FLATPAK / "bake-flatpaks.sh"), cell, "/tmp/root", "--dry-run"]
    output = subprocess.run(command, capture_output=True, text=True, check=True).stdout
    assert ("image-set.py" in output) is from_image
    assert ("org.mozilla.firefox" in output) is not from_image
    size = [str(ROOT / "installer-medium/build-to-disk.sh"), cell, "/tmp/out.raw", "--dry-run"]
    trace = subprocess.run(["bash", "-x", *size], capture_output=True, text=True, check=True).stderr
    assert ("MEDIUM_FLATPAK_RESERVE_MB=10240" in trace) is from_image
