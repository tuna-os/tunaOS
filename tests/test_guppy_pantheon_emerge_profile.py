"""tuna-os/tunaos#5436: the emerge section of the pantheon profile.

The overlay ebuilds resolve only with the keyword and USE flags that
scripts/probe-gentoo-overlay.sh sets, and no ebuild pulls in the artwork or
the Switchboard plugs.
"""

import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import tunaos_packages  # noqa: E402

CONFIG = tomllib.loads((ROOT / "tunaos.toml").read_text())
PANTHEON = CONFIG["desktops"]["pantheon"]
OVERLAY = ROOT / "gentoo-overlay"


def required():
    return PANTHEON["packages"]["emerge"]["required"]


def overlay_atoms(pattern):
    return {f"{p.parent.parent.name}/{p.parent.name}" for p in OVERLAY.glob(f"{pattern}/*.ebuild")}


def test_the_list_names_what_no_ebuild_depends_on():
    wanted = overlay_atoms("x11-misc/switchboard-plug-*") | {
        "pantheon-base/icons",
        "pantheon-base/stylesheet",
        "pantheon-base/wallpapers",
        "x11-misc/lightdm",
        "app-accessibility/orca",
        "sys-boot/plymouth",
    }
    assert wanted <= set(required()), wanted - set(required())


def test_every_overlay_atom_exists():
    local = ("pantheon-base/", "pantheon-extra/", "x11-wm/gala", "x11-misc/switchboard", "x11-misc/wingpanel")
    named = {a for a in required() if a.startswith(local)}
    assert named
    assert named <= overlay_atoms("*/*"), named - overlay_atoms("*/*")
    assert len(required()) == len(set(required()))


def test_the_overlay_is_keyworded():
    assert PANTHEON["emerge_accept_keywords"] == ["*/*::tunaos"]


def test_the_use_list_is_the_probes():
    script = (ROOT / "scripts/probe-gentoo-overlay.sh").read_text()
    body = re.search(r"^PANTHEON_GENTOO_USE=\(\n(.*?)^\)$", script, re.M | re.S).group(1)
    assert PANTHEON["emerge_package_use"] == re.findall(r'^\s*"([^"]+)"$', body, re.M)


@pytest.mark.parametrize("entry", ["x11-misc/lightdm", "lightdm non-root", "x11-misc/lightdm non-root,vala"])
def test_a_malformed_use_entry_is_rejected(entry):
    document = {k: CONFIG[k] for k in ("package_groups", "desktops")}
    document["desktops"] = {"pantheon": {**PANTHEON, "emerge_package_use": [entry]}}
    with pytest.raises(tunaos_packages.PolicyError, match="emerge_package_use"):
        tunaos_packages.validate(document)


def run_emerge_branch(tmp_path, satisfied_after):
    """Run the production emerge branch. `satisfied_after` is the number of
    emerge calls after which the installed package has the flags."""
    text = (ROOT / "build_scripts/desktop/install-desktop.sh").read_text()
    branch = re.search(r"^# ── Emerge path .*?\n(if .*?^fi)\n", text, re.M | re.S).group(1)
    branch = branch.replace("/etc/portage", str(tmp_path / "portage"))
    log = tmp_path / "calls"
    script = f"""set -euo pipefail
_TD_OS=emerge _TD_DESKTOP=pantheon _TD_MANIFEST=x _TD_CTX={tmp_path}
yq() {{ case "$*" in
  *'| type'*) echo '!!seq' ;;
  *'packages.emerge[]'*) echo pantheon-base/session-settings ;;
  *emerge_package_use*) echo 'x11-misc/lightdm non-root vala' ;;
esac; }}
YQ=yq
emerge() {{ echo "emerge $* [$(cat {tmp_path}/portage/package.use/tunaos-pantheon)]" >>{log}; }}
portageq() {{ echo "portageq $*" >>{log}; (($(grep -c '^emerge ' {log}) >= {satisfied_after})); }}
{branch}
"""
    (tmp_path / "build_scripts/desktop").mkdir(parents=True)
    lock = tmp_path / "build_scripts/desktop/gentoo-binhost-version-lock.sh"
    lock.write_text("#!/bin/sh\n")
    lock.chmod(0o755)
    result = subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=os.environ, check=False)
    return result, log.read_text().splitlines()


def test_the_flags_are_written_before_the_emerge(tmp_path):
    result, calls = run_emerge_branch(tmp_path, satisfied_after=1)
    assert result.returncode == 0, result.stderr
    assert calls == [
        "emerge --verbose --binpkg-respect-use=y pantheon-base/session-settings [x11-misc/lightdm non-root vala]",
        "portageq has_version / x11-misc/lightdm[non-root,vala]",
    ]


def test_a_binary_without_the_flags_is_rebuilt_from_source(tmp_path):
    result, calls = run_emerge_branch(tmp_path, satisfied_after=2)
    assert result.returncode == 0, result.stderr
    assert calls[2].startswith("emerge --oneshot --verbose --usepkg=n --getbinpkg=n x11-misc/lightdm ")


def test_flags_that_never_take_effect_fail_the_build(tmp_path):
    result, _ = run_emerge_branch(tmp_path, satisfied_after=9)
    assert result.returncode != 0
    assert "x11-misc/lightdm[non-root,vala]" in result.stderr


# ── Session setup on the emerge path ──────────────────────────────────────

CHECK = ROOT / "build_scripts/checks/verify-desktop-experience.sh"
DESKTOP = ROOT / "build_scripts/desktop"
SESSION_UNITS = ("io.elementary.desktop.agent-polkit.service", "io.elementary.bluetooth.service")
ESD_UNIT = "io.elementary.settings-daemon.service"

# Upstream gnome-settings-daemon has no media-keys `terminal` key.
GSD_UPSTREAM = """<schemalist>
<schema id="org.gnome.settings-daemon.plugins.media-keys" path="/org/gnome/settings-daemon/plugins/media-keys/">
<key name="custom-keybindings" type="as"><default>[]</default></key>
</schema></schemalist>"""
ESD_SCHEMA = """<schemalist>
<schema path="/io/elementary/settings-daemon/applications/" id="io.elementary.settings-daemon.applications">
<key type="a(isa{sv}as)" name="application-shortcuts"><default>[]</default></key>
</schema></schemalist>"""

FAKE_SYSTEMCTL = """#!/usr/bin/env bash
root="${FAKE_SYSTEMD_ROOT:?}"
mkdir -p "$root/state"
case " $* " in
  *" --global enable "*)
    for arg in "$@"; do
      case "$arg" in --global | enable | --root=*) ;; *) touch "$root/state/$arg" ;; esac
    done ;;
  *" --global is-enabled "*)
    [[ -f "$root/state/${@: -1}" ]] && echo enabled || { echo disabled; exit 1; } ;;
esac
"""


def gentoo_tree(tmp_path):
    root = tmp_path / "root"
    schemas = root / "usr/share/glib-2.0/schemas"
    units = root / "usr/lib/systemd/user"
    for d in (schemas, units, root / "usr/bin"):
        d.mkdir(parents=True)
    (schemas / "org.gnome.settings-daemon.plugins.media-keys.gschema.xml").write_text(GSD_UPSTREAM)
    (schemas / "io.elementary.settings-daemon.gschema.xml").write_text(ESD_SCHEMA)
    for unit in (*SESSION_UNITS, ESD_UNIT):
        (units / unit).write_text("[Install]\nWantedBy=gnome-session-initialized.target\n")
    setup = root / "usr/bin/io.elementary.initial-setup"
    setup.write_text("#!/bin/sh\nexit 0\n")
    setup.chmod(0o755)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "systemctl").write_text(FAKE_SYSTEMCTL)
    (bindir / "systemctl").chmod(0o755)
    return root, bindir


def run_helpers(root, bindir):
    env = {
        **os.environ,
        "PATH": f"{bindir}:{os.environ['PATH']}",
        "FAKE_SYSTEMD_ROOT": str(root),
        "TUNAOS_DM_ROOT": str(root),
    }
    for helper in (
        "pantheon-greeter-refresh.sh",
        "pantheon-lightdm-ordering.sh",
        "pantheon-session-user-units.sh",
        "pantheon-set-branding.sh",
        "pantheon-terminal-shortcut.sh",
    ):
        # greeter-refresh and lightdm-ordering read TUNAOS_DM_ROOT from the environment;
        # the others take $1.
        args = (
            []
            if helper in ("pantheon-greeter-refresh.sh", "pantheon-lightdm-ordering.sh")
            else [str(root)]
        )
        result = subprocess.run(["bash", str(DESKTOP / helper), *args], env=env, capture_output=True, text=True, check=False)
        assert result.returncode == 0, f"{helper}: {result.stderr}"
    return env


def run_contract(root, env):
    source = CHECK.read_text()
    functions = [
        re.search(rf"^{name}\(\) \{{.*?^\}}", source, re.M | re.S).group(0)
        for name in ("pantheon_terminal_shortcut_contract", "require_pantheon_session_user_units")
    ]
    script = "set -euo pipefail\n" + "\n".join(functions) + f'\npantheon_terminal_shortcut_contract\nrequire_pantheon_session_user_units "{root}"\n'
    env = {
        **env,
        "GSETTINGS_SCHEMA_DIR": str(root / "usr/share/glib-2.0/schemas"),
        "XDG_DATA_DIRS": str(root / "nonexistent"),
        "TUNAOS_CONTRACT_ROOT": str(root),
    }
    return subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True, check=False)


def test_the_emerge_profile_runs_the_session_setup_before_flatpak():
    steps = PANTHEON["after_install"]
    assert steps.index("pantheon-session-setup") < steps.index("tuna-flatpak-remote")
    assert steps == CONFIG["desktops"]["pantheon-arch"]["after_install"]


def test_gentoo_has_a_pantheon_target():
    assert re.search(r"^FROM desktop AS pantheon$", (ROOT / "Containerfile.gentoo").read_text(), re.M)


def test_install_desktop_checks_the_pantheon_wallpaper():
    text = (DESKTOP / "install-desktop.sh").read_text()
    branch = re.search(r"^\tcosmic \| xfce \| pantheon\)\n(.*?)^\t\t;;", text, re.M | re.S)
    assert branch, "pantheon is not in the branding branch"
    assert 'verify-desktop-wallpaper.sh" "${_TD_DESKTOP}"' in branch.group(1)


def test_a_gentoo_shaped_tree_passes_the_session_contract(tmp_path):
    # A skip here would hide the only behavioural check, so missing tools fail.
    missing = [t for t in ("glib-compile-schemas", "gsettings") if not shutil.which(t)]
    assert not missing, f"GLib tools missing: {missing}"
    root, bindir = gentoo_tree(tmp_path)
    env = run_helpers(root, bindir)
    result = run_contract(root, env)
    assert result.returncode == 0, result.stderr
    # A second run changes nothing and still passes.
    env = run_helpers(root, bindir)
    assert run_contract(root, env).returncode == 0
    assert "tunaos-initial-setup-wrapper" in (root / "usr/bin/io.elementary.initial-setup").read_text()
    assert (root / "usr/libexec/tunaos/io.elementary.initial-setup").read_text() == "#!/bin/sh\nexit 0\n"
    ordering = root / "usr/lib/systemd/system/lightdm.service.d/50-tunaos-accounts.conf"
    assert ordering.exists()
    assert "After=accounts-daemon.service" in ordering.read_text()


# ── The flavor ────────────────────────────────────────────────────────────


def test_guppy_declares_pantheon_as_an_image_only_cell_held_from_promotion():
    (flavor,) = [f for f in CONFIG["variants"]["guppy"]["flavors"] if f["id"] == "pantheon"]
    assert flavor == {
        "id": "pantheon",
        "stage": 2,
        "platforms": ["linux/amd64"],
        "build_image": True,
        "build_iso": False,
        "build_qcow2": False,
        "luks_e2e": False,
        "promotion_hold": True,
    }


def test_the_hold_reaches_the_build_matrix():
    """build-variant.yml reads the projected config, so the hold must survive it."""
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/config.py"), "show"],
        capture_output=True, text=True, check=False, cwd=ROOT,
    )
    assert result.returncode == 0, result.stderr
    (guppy,) = [v for v in yaml.safe_load(result.stdout)["variants"] if v["id"] == "guppy"]
    (flavor,) = [f for f in guppy["flavors"] if f["id"] == "pantheon"]
    assert flavor["promotion_hold"] is True
