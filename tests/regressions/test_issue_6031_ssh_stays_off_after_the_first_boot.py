"""tunaOS#6031: SSH is off by default on every base, also after the first boot.

EL, Fedora and Hummingbird ship `enable sshd.service` in 90-default.preset.
When a first boot applies the presets, that line wins over the build's
`systemctl disable sshd.service`. The dnf bases ship an empty machine-id today,
so systemd skips the presets there; nothing else kept SSH off.

The preset lines and unit names below come from the published images
(yellowfin, bonito, hummingbird, guppy, sailfin, marlin, wolffish, grouper,
flounder; December 2026).

Falsification: behavioural. The tests run checks/sshd-default.sh on a scratch
root and apply the presets with the real `systemctl preset-all`. Remove the
`disable` lines from the preset, rename it to sort after 90-default.preset, or
drop the preset modes from the check, and a test fails. Remove the RUN from
Containerfile.final and the wiring test fails.
"""

from __future__ import annotations

import base64
import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CHECK = ROOT / "build_scripts/checks/sshd-default.sh"
FINAL = ROOT / "Containerfile.final"
LIVE = ROOT / "live-iso/common/src/customize-live.sh"
ENGINE = ROOT / "scripts/build-image-inner.sh"

RPM = (("90-default.preset", "enable sshd.service\n"), ("99-default-disable.preset", "disable *\n"))
CATCH_ALL = (("99-default.preset", "disable *\n"),)
SSHD = {"sshd.service": "multi-user.target", "sshd.socket": "sockets.target"}
BASES = {
    "el10-fedora-hummingbird": (SSHD, RPM),
    "opensuse-gentoo": (SSHD, CATCH_ALL),
    "arch": ({"sshd.service": "multi-user.target"}, CATCH_ALL),
    "wolfi": ({"sshd.service": "multi-user.target"}, (("50-tunaos-wolffish.preset", "disable sshd.service\n"),)),
    "debian-ubuntu": ({"ssh.service": "multi-user.target", "ssh.socket": "sockets.target"}, ()),
}


def image_root(tmp_path: Path, base: str) -> Path:
    units, presets = BASES[base]
    root = tmp_path / "root"
    system = root / "usr/lib/systemd/system"
    preset_dir = root / "usr/lib/systemd/system-preset"
    for directory in (system, preset_dir, root / "etc/systemd/system"):
        directory.mkdir(parents=True)
    for unit, target in units.items():
        (system / unit).write_text(f"[Unit]\nDescription=x\n[Install]\nWantedBy={target}\n")
    for name, text in presets:
        (preset_dir / name).write_text(text)
    return root


def enable(root: Path, unit: str) -> None:
    subprocess.run(["systemctl", f"--root={root}", "enable", unit], check=True, capture_output=True)


def run_check(root: Path, sshd: str = "0") -> subprocess.CompletedProcess:
    env = os.environ | {"SSHD_ROOT": str(root), "ENABLE_SSHD": sshd}
    return subprocess.run(["bash", str(CHECK)], env=env, capture_output=True, text=True)


def first_boot(root: Path, mode: str) -> set[str]:
    """Apply the presets as a first boot does; return the SSH units that start."""
    subprocess.run(
        ["systemctl", f"--root={root}", f"--preset-mode={mode}", "preset-all"], check=True, capture_output=True
    )
    return {link.name for link in (root / "etc/systemd/system").glob("*.target.wants/ssh*")}


def test_without_the_policy_the_presets_start_ssh(tmp_path):
    root = image_root(tmp_path, "el10-fedora-hummingbird")
    assert first_boot(root, "full") == {"sshd.service"}


@pytest.mark.parametrize("mode", ["full", "enable-only"])
@pytest.mark.parametrize("base", BASES)
def test_ssh_stays_off_after_the_first_boot(tmp_path, base, mode):
    root = image_root(tmp_path, base)
    result = run_check(root)
    assert result.returncode == 0, result.stderr
    assert first_boot(root, mode) == set()


@pytest.mark.parametrize("mode", ["full", "enable-only"])
@pytest.mark.parametrize("base", BASES)
def test_a_development_image_keeps_ssh_after_the_first_boot(tmp_path, base, mode):
    root = image_root(tmp_path, base)
    service = "ssh.service" if base == "debian-ubuntu" else "sshd.service"
    enable(root, service)
    result = run_check(root, "1")
    assert result.returncode == 0, result.stderr
    assert first_boot(root, mode) == {service}


def test_a_development_overlay_on_a_parent_with_ssh_off_still_builds(tmp_path):
    root = image_root(tmp_path, "el10-fedora-hummingbird")
    assert run_check(root).returncode == 0
    assert run_check(root, "1").returncode == 0


def test_an_image_that_enables_ssh_stops_the_build(tmp_path):
    root = image_root(tmp_path, "debian-ubuntu")
    enable(root, "ssh.service")
    assert run_check(root).returncode != 0


@pytest.mark.parametrize("sshd,line", [("0", "enable sshd.service"), ("1", "disable sshd.service")])
def test_a_preset_that_overrides_the_policy_stops_the_build(tmp_path, sshd, line):
    root = image_root(tmp_path, "arch")
    if sshd == "1":
        enable(root, "sshd.service")
    (root / "usr/lib/systemd/system-preset/10-other.preset").write_text(f"{line}\n")
    assert run_check(root, sshd).returncode != 0


def test_the_check_changes_no_enablement_and_masks_nothing(tmp_path):
    root = image_root(tmp_path, "el10-fedora-hummingbird")
    assert run_check(root).returncode == 0
    assert list((root / "etc/systemd/system").iterdir()) == []


@pytest.mark.parametrize("mode", ["full", "enable-only"])
def test_a_dev_iso_from_a_published_image_keeps_ssh(tmp_path, mode):
    """customize-live.sh enables SSH on top of an image that has it off."""
    root = image_root(tmp_path, "el10-fedora-hummingbird")
    assert run_check(root).returncode == 0
    enable(root, "sshd.service")
    text = LIVE.read_text()
    start = text.index("mkdir -p /usr/lib/systemd/system-preset\n")
    end = text.index("00-tunaos-live-e2e.preset\n", start) + len("00-tunaos-live-e2e.preset\n")
    assert text.index("/.enable-sshd") < start
    script = text[start:end].replace("/usr/lib/systemd", f"{root}/usr/lib/systemd")
    subprocess.run(["bash", "-euc", script], check=True, env=os.environ | {"SSH_UNIT": "sshd.service"})
    assert first_boot(root, mode) == {"sshd.service"}


def test_every_variant_runs_it_in_the_final_layer():
    text = FINAL.read_text()
    run = re.search(
        r"^RUN --mount=type=bind,source=build_scripts/checks/sshd-default\.sh,target=(\S+) .*\n(.*)$", text, re.M
    )
    assert run, "Containerfile.final does not run the check"
    assert run.group(2).split()[-1] == run.group(1)
    assert 'ENABLE_SSHD="${ENABLE_SSHD}"' in run.group(2)
    # An undeclared build argument is dropped, and a dev image would lose SSH.
    stage = text[text.rindex("\nFROM ") : run.start()]
    assert re.search(r"^ARG ENABLE_SSHD\b", stage, re.M)
    assert '"ENABLE_SSHD=${ENABLE_SSHD}"' in ENGINE.read_text()


def test_the_lifecycle_pilot_starts_sshd_itself():
    """It boots published images, where SSH is off."""
    path = ROOT / "scripts/installed-lifecycle-pilot.py"
    spec = importlib.util.spec_from_file_location("pilot_6031", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    flag, value = module.start_sshd_args()
    assert flag == "-smbios"
    name, _, encoded = value.partition("io.systemd.credential.binary:")[2].partition("=")
    assert name == "systemd.unit-dropin.multi-user.target"
    assert "Wants=sshd.service" in base64.b64decode(encoded).decode().splitlines()
    assert "*start_sshd_args()," in path.read_text()
