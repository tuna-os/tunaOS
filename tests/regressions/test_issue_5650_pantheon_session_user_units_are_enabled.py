"""tunaOS#5650: marlin:pantheon started with no polkit agent and no bluetooth daemon.

On the published marlin:pantheon image
(ghcr.io/tuna-os/marlin@sha256:5f45098a3b8d6d2e455bd2d146ae77c5e76ed06c0c273410bac6eba55b5ecfa0)
`systemctl --global is-enabled` reported `disabled` for
io.elementary.desktop.agent-polkit.service and io.elementary.bluetooth.service.

Arch's pantheon-polkit-agent 8.1.0-1 and pantheon-bluetooth-daemon 1.1.0-3
ship both unit files with WantedBy=gnome-session-initialized.target, but
their PKGBUILDs only run `ninja install`/`meson install`, ship no
/etc/xdg/autostart entry, and nothing else in the image starts the binaries.
elementary OS enables them in its Debian packaging: pantheon-agent-polkit's
postinst runs `deb-systemd-helper --user enable
io.elementary.desktop.agent-polkit.service`, and Ubuntu's
io.elementary.bluetooth-daemon starts from
/etc/xdg/autostart/io.elementary.bluetooth.desktop. NixOS's Pantheon module
sets `wantedBy` for the polkit agent explicitly.

The test runs the real pantheon-session-user-units.sh against a fake root
with a fake systemctl on PATH, and runs the real contract function extracted
from verify-desktop-experience.sh the same way. The fake systemctl records
the enable call and keeps per-unit enable state, so the helper's failure
path (a unit that will not enable) is exercised too.

Falsification: structural — remove a unit from the helper's `units` array,
remove its call from pantheon-session-setup.sh, or remove
`require_pantheon_session_user_units` from the pantheon branch of
verify-desktop-experience.sh, and the matching test fails. Behavioural —
make the fake systemctl keep reporting `disabled` for is-enabled: the helper
exits non-zero, and the contract check fails on a tree that has the unit
files but no enablement.
"""

from __future__ import annotations

import re
import subprocess
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HELPER = ROOT / "build_scripts/desktop/pantheon-session-user-units.sh"
SETUP = ROOT / "build_scripts/desktop/pantheon-session-setup.sh"
CHECK = ROOT / "build_scripts/checks/verify-desktop-experience.sh"
UNITS = ("io.elementary.desktop.agent-polkit.service", "io.elementary.bluetooth.service")

FAKE_SYSTEMCTL = """#!/usr/bin/env bash
set -u
root="${FAKE_SYSTEMD_ROOT:?}"
mkdir -p "$root/state"
case " $* " in
  *" --global enable "*)
    for arg in "$@"; do
      case "$arg" in
        --global|enable) ;;
        *) printf '%s\\n' "$arg" >> "$root/enable.args"; touch "$root/state/$arg" ;;
      esac
    done
    exit 0
    ;;
  *" --global is-enabled "*)
    unit="${@: -1}"
    if [[ -f "$root/state/$unit" ]]; then echo enabled; exit 0; fi
    echo disabled
    exit 1
    ;;
esac
echo "fake systemctl: unsupported args: $*" >&2
exit 2
"""


def _fake_root(tmp_path: Path, units: tuple[str, ...] = UNITS) -> Path:
    root = tmp_path / "root"
    user_units = root / "usr/lib/systemd/user"
    user_units.mkdir(parents=True)
    for unit in units:
        (user_units / unit).write_text(
            "[Unit]\nAfter=gnome-session-initialized.target\n\n"
            "[Install]\nWantedBy=gnome-session-initialized.target\n\n"
            f"[Service]\nExecStart=/usr/bin/{unit.removesuffix('.service')}\n"
        )
    return root


def _fake_systemctl(tmp_path: Path) -> Path:
    bindir = tmp_path / "bin"
    bindir.mkdir()
    tool = bindir / "systemctl"
    tool.write_text(FAKE_SYSTEMCTL)
    tool.chmod(0o755)
    return bindir


def _run_helper(root: Path, bindir: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(HELPER), str(root)],
        env={"PATH": f"{bindir}:/usr/bin:/bin", "FAKE_SYSTEMD_ROOT": str(root)},
        capture_output=True,
        text=True,
        check=False,
    )


def _run_contract(root: Path, bindir: Path) -> subprocess.CompletedProcess[str]:
    match = re.search(
        r"^require_pantheon_session_user_units\(\) \{.*?^\}",
        CHECK.read_text(encoding="utf-8"),
        re.M | re.S,
    )
    assert match, "the desktop gate has no Pantheon session user-unit check"
    script = (
        "set -euo pipefail\n"
        + match.group(0)
        + f'\nrequire_pantheon_session_user_units "{root}"'
    )
    return subprocess.run(
        ["/bin/bash", "-c", script],
        env={"PATH": f"{bindir}:/usr/bin:/bin", "FAKE_SYSTEMD_ROOT": str(root)},
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_helper_enables_each_unit_for_every_user(tmp_path):
    root = _fake_root(tmp_path)
    bindir = _fake_systemctl(tmp_path)

    result = _run_helper(root, bindir)
    assert result.returncode == 0, result.stderr

    enabled = (root / "enable.args").read_text().splitlines()
    assert set(enabled) == set(UNITS)
    for unit in UNITS:
        assert (root / "state" / unit).exists(), unit
        assert f"{unit} is enabled" in result.stdout

    # Idempotent: a second run against the same root still passes.
    assert _run_helper(root, bindir).returncode == 0


def test_the_helper_fails_when_a_unit_will_not_stay_enabled(tmp_path):
    root = _fake_root(tmp_path)
    bindir = _fake_systemctl(tmp_path)
    broken = bindir / "systemctl"
    broken.write_text(FAKE_SYSTEMCTL.replace('if [[ -f "$root/state/$unit" ]]; then', 'if false; then'))
    broken.chmod(0o755)

    result = _run_helper(root, bindir)
    assert result.returncode != 0
    assert "is not enabled for every user" in result.stderr


def test_the_contract_passes_when_the_units_are_enabled(tmp_path):
    root = _fake_root(tmp_path)
    bindir = _fake_systemctl(tmp_path)
    assert _run_helper(root, bindir).returncode == 0

    result = _run_contract(root, bindir)
    assert result.returncode == 0, result.stderr


def test_the_contract_fails_an_arch_shaped_tree_with_the_units_disabled(tmp_path):
    root = _fake_root(tmp_path)
    bindir = _fake_systemctl(tmp_path)

    result = _run_contract(root, bindir)
    assert result.returncode != 0
    for unit in UNITS:
        assert unit in result.stderr


def test_the_contract_ignores_units_the_base_does_not_install(tmp_path):
    # gurnard (Ubuntu) ships no io.elementary.bluetooth.service at all: it
    # starts the daemon from /etc/xdg/autostart. A missing unit is not a
    # failure; only a unit that ships without enablement is.
    root = _fake_root(tmp_path, units=("io.elementary.desktop.agent-polkit.service",))
    bindir = _fake_systemctl(tmp_path)
    (root / "state").mkdir()
    (root / "state/io.elementary.desktop.agent-polkit.service").touch()

    result = _run_contract(root, bindir)
    assert result.returncode == 0, result.stderr


def test_the_contract_ignores_units_the_base_does_not_install(tmp_path):
    # gurnard (Ubuntu) ships no io.elementary.bluetooth.service at all: it
    # starts the daemon from /etc/xdg/autostart. A missing unit is not a
    # failure; only a unit that ships without enablement is.
    root = _fake_root(tmp_path, units=("io.elementary.desktop.agent-polkit.service",))
    bindir = _fake_systemctl(tmp_path)
    (root / "state").mkdir()
    (root / "state/io.elementary.desktop.agent-polkit.service").touch()

    result = _run_contract(root, bindir)
    assert result.returncode == 0, result.stderr


def test_the_contract_accepts_the_wants_link_without_a_systemctl(tmp_path):
    # A build container may have no systemctl on PATH. `systemctl --global
    # enable` writes the .wants link; the contract must read that state. PATH
    # carries bash and coreutils but no systemctl.
    root = _fake_root(tmp_path)
    empty_bin = tmp_path / "empty-bin"
    empty_bin.mkdir()
    wants = root / "etc/systemd/user/gnome-session-initialized.target.wants"
    wants.mkdir(parents=True)
    for unit in UNITS:
        (wants / unit).symlink_to(f"/usr/lib/systemd/user/{unit}")

    result = subprocess.run(
        [
            "/usr/bin/bash",
            "-c",
            "set -euo pipefail\n"
            + re.search(
                r"^require_pantheon_session_user_units\(\) \{.*?^\}",
                CHECK.read_text(encoding="utf-8"),
                re.M | re.S,
            ).group(0)
            + f'\nrequire_pantheon_session_user_units "{root}"',
        ],
        env={"PATH": f"{empty_bin}:/usr/bin"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_the_arch_path_runs_the_helper():
    setup = SETUP.read_text(encoding="utf-8")
    assert re.search(r'^bash "\$\{_pss_dir\}/pantheon-session-user-units\.sh"$', setup, re.M)
    check = CHECK.read_text(encoding="utf-8")
    pantheon = check.split("\npantheon)\n", 1)[1].split("\n\t;;", 1)[0]
    assert "require_pantheon_session_user_units" in pantheon


def test_marlin_installs_the_packages_that_ship_the_units():
    config = tomllib.loads((ROOT / "tunaos.toml").read_text(encoding="utf-8"))
    pacman = set(config["desktops"]["pantheon-arch"]["packages"]["pacman"]["required"])
    assert {"pantheon-polkit-agent", "pantheon-bluetooth-daemon"} <= pacman