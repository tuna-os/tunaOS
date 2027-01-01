"""#3368: faults measured on a real ThinkPad X13s stay fixed in its profile.

On 2026-12-30 the laptop waited for a TPM it does not have, reset in sleep,
reset when an app opened the hardware video encoder or (on a kernel without two
fixes) the camera, and had no Bluetooth address. The DSP driver was also in the
initramfs without its firmware.

Falsification: remove the karg, a file under system_files_overrides/hardware-x13s,
or the DSP firmware from [hardware.x13s.initramfs], or put qcom_camss back into
add_drivers, and a test here fails.
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FILES = ROOT / "system_files_overrides/hardware-x13s/usr"
PROFILE = json.loads((ROOT / "build_scripts/lib/hardware-profiles.json").read_text())["profiles"]["x13s"]
VERIFY = ROOT / "scripts/verify-hardware-overlay.sh"
DISK = ROOT / "scripts/x13s-test-disk.sh"


def rules(path):
    return [line for line in path.read_text().splitlines() if line and not line.startswith("#")]


def test_the_boot_does_not_wait_for_a_tpm():
    assert "systemd.tpm2_wait=0" in PROFILE["kargs"]


def test_every_dsp_that_the_early_driver_starts_has_its_firmware():
    initramfs = PROFILE["initramfs"]
    assert "qcom_q6v5_pas" in initramfs["early_drivers"]
    names = {path.rsplit("/", 1)[1] for path in initramfs["firmware"]}
    assert {"qcadsp8280.mbn", "qccdsp8280.mbn", "qcslpi8280.mbn"} <= names
    assert set(initramfs["firmware"]) <= set(PROFILE["require"]["firmware"])


def test_the_camera_driver_loads_nowhere():
    assert rules(FILES / "lib/modprobe.d/x13s-camera.conf") == ["blacklist qcom_camss"]
    assert "qcom_camss" not in PROFILE["initramfs"]["add_drivers"] + PROFILE["initramfs"]["early_drivers"]


def test_udev_rules_keep_the_disk_link_and_close_the_encoder():
    (wake,) = rules(FILES / "lib/udev/rules.d/90-x13s-nvme-wakeup.rules")
    assert 'ATTR{class}=="0x010802"' in wake and 'ATTR{power/wakeup}="enabled"' in wake
    # After 70-uaccess.rules, which grants the device, and before 73-seat-late.rules.
    (encoder,) = rules(FILES / "lib/udev/rules.d/72-x13s-video-encoder.rules")
    assert 'ATTR{name}=="qcom-iris-encoder"' in encoder
    assert 'MODE="0000"' in encoder and 'TAG-="uaccess"' in encoder


def test_bluetooth_gets_a_stable_address_of_its_own():
    script = FILES / "libexec/tunaos/x13s-bt-address"
    loader = importlib.machinery.SourceFileLoader("x13s_bt_address", str(script))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    first, second = module.derive("0" * 32), module.derive("1" * 32)
    assert first == module.derive("0" * 32 + "\n") and first != second and len(first) == 6
    assert first[0] & 0b11 == 0b10  # locally administered, unicast
    unit = (FILES / "lib/systemd/system/x13s-bt-address.service").read_text()
    assert "/usr/libexec/tunaos/x13s-bt-address" in unit
    # systemd ignores a .wants entry that is not a link.
    wants = FILES / "lib/systemd/system/bluetooth.service.wants/x13s-bt-address.service"
    assert wants.is_symlink() and wants.resolve() == (FILES / "lib/systemd/system/x13s-bt-address.service")


# ── the gate compares the published files ────────────────────────────────────

def files_check(tmp_path, change=None):
    """Run the in-image part of verify-hardware-overlay.sh on a fake image."""
    image = tmp_path / "image"
    source = tmp_path / "overrides/hardware-x13s/usr/lib"
    (source / "wants").mkdir(parents=True)
    (source / "a.conf").write_text("a\n")
    (source / "wants/a.conf").symlink_to("../a.conf")
    subprocess.run(["cp", "-a", f"{tmp_path}/overrides/hardware-x13s/.", str(image)], check=True)
    if change:
        change(image / "usr/lib")
    podman = tmp_path / "podman"
    # Answer the in-image script by running its "files" part with the image as /.
    podman.write_text(f"""#!/usr/bin/env bash
case "$1" in pull) exit 0 ;; image) echo none; exit 0 ;; esac
for arg in "$@"; do [[ "$prev" == -e ]] && export "${{arg?}}"; prev="$arg"; last="$arg"; done
[[ "$last" == *WANT_FILES* ]] || exit 0
WANT_FILES="$(sed -E 's# (/usr)# {image}\\1#' <<<"$WANT_FILES")"
bash -c "$(sed -n '/WANT_FILES/,$p' <<<"$last")"
""")
    podman.chmod(0o755)
    proc = subprocess.run(["bash", str(VERIFY), "example/image:tag", "x13s"], text=True, capture_output=True,
                          env=os.environ | {"PODMAN": str(podman), "SKOPEO": "true",
                                            "TUNAOS_HARDWARE_OVERRIDES": str(tmp_path / "overrides")})
    return [line for line in proc.stdout.splitlines() if " files:" in line]


def test_the_gate_accepts_the_files_of_the_profile(tmp_path):
    assert files_check(tmp_path) == ["PASS files: 2 profile files are in the image unchanged"]


@pytest.mark.parametrize("change", [
    lambda lib: (lib / "a.conf").write_text("b\n"),
    lambda lib: (lib / "a.conf").unlink(),
    lambda lib: ((lib / "wants/a.conf").unlink(), (lib / "wants/a.conf").write_text("a\n")),
], ids=["changed", "missing", "link-became-a-file"])
def test_the_gate_rejects_a_file_that_is_not_the_profiles(tmp_path, change):
    (line,) = files_check(tmp_path, change)
    assert line.startswith("FAIL files:") and "a.conf" in line


# ── the test disk script never takes the internal disk ───────────────────────

def make_disk(tmp_path, swapped=False, tran="usb", mounts="", answer="ERASE", size="64000000000", kind="disk"):
    bindir, log = tmp_path / "bin", tmp_path / "podman.log"
    bindir.mkdir()
    for name, body in {
        "uname": "echo aarch64",
        "podman": f'echo "$*" >>{log}',
        # A swapped disk: another serial number once the image has been pulled.
        "lsblk": f'case "$*" in *SERIAL*) [[ {int(swapped)} = 1 && -e {log} ]] && echo other || echo same ;; *TYPE*) echo {kind} ;; *"-dno TRAN"*) echo {tran} ;; '
                 f'*MOUNTPOINTS*) echo "{mounts}" ;; *-bdno*) echo {size} ;; esac',
    }.items():
        (bindir / name).write_text(f"#!/bin/bash\n{body}\n")
        (bindir / name).chmod(0o755)
    disk = tmp_path / "disk"
    disk.touch()
    proc = subprocess.run(["bash", str(DISK), str(disk), "example.test/bonito:gnome-x13s"], input=answer + "\n", text=True, capture_output=True,
                          env=os.environ | {"PATH": f"{bindir}:{os.environ['PATH']}", "X13S_TEST_ALLOW_USER": "1"})
    return proc, log.read_text() if log.exists() else ""


def test_the_test_disk_is_written_without_a_firmware_entry(tmp_path):
    proc, calls = make_disk(tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert "install to-disk --generic-image --wipe" in calls and calls.rstrip().endswith(str(tmp_path / "disk"))


@pytest.mark.parametrize("kwargs", [{"answer": "y"}, {"swapped": True}])
def test_nothing_is_written_without_a_yes_for_this_very_disk(tmp_path, kwargs):
    proc, calls = make_disk(tmp_path, **kwargs)
    assert proc.returncode == 1 and "install" not in calls, proc.stdout


@pytest.mark.parametrize("kwargs", [{"tran": "nvme"}, {"tran": ""}, {"mounts": "/home"},
                                    {"size": "8000000000"}, {"kind": "part"}])
def test_any_other_disk_is_refused_before_podman_runs(tmp_path, kwargs):
    proc, calls = make_disk(tmp_path, **kwargs)
    assert proc.returncode == 1 and calls == "", proc.stdout


# ── the report ───────────────────────────────────────────────────────────────

def report(tmp_path, state="running", camera=False, controllers=""):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "bluetoothctl").write_text(f"#!/bin/bash\necho '{controllers}'\n")
    (bindir / "bluetoothctl").chmod(0o755)
    (tmp_path / "sys/class/bluetooth/hci0").mkdir(parents=True)
    def put(path, text):
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    put("proc/device-tree/compatible", "lenovo,thinkpad-x13s\0qcom,sc8280xp\0")
    put("proc/cmdline", "root=x arm64.nopauth clk_ignore_unused pd_ignore_unused systemd.tpm2_wait=0\n")
    put("sys/class/remoteproc/remoteproc0/state", state + "\n")
    put("sys/class/remoteproc/remoteproc0/firmware", "qcom/qcadsp8280.mbn\n")
    put("sys/bus/pci/devices/0/class", "0x010802\n")
    put("sys/bus/pci/devices/0/power/wakeup", "enabled\n")
    if camera:
        (tmp_path / "sys/module/qcom_camss").mkdir(parents=True)
    out = subprocess.run(["bash", str(FILES / "libexec/tunaos/x13s-report")], text=True, capture_output=True,
                         env=os.environ | {"TUNAOS_SYSROOT": str(tmp_path),
                                           "PATH": f"{bindir}:{os.environ['PATH']}"})
    assert out.returncode == 0, out.stderr
    cells = (line.split(" | ") for line in out.stdout.splitlines() if line.startswith("| "))
    return {row[0].strip("| "): row[1] for row in cells}


def test_the_report_reads_the_laptop(tmp_path):
    rows = report(tmp_path)
    for name in ("Device tree", "Argument systemd.tpm2_wait=0", "Processor qcadsp8280.mbn",
                 "Internal disk link stays on in sleep", "Camera driver off"):
        assert rows[name] == "PASS", name
    assert rows["Wi-Fi"] == "FAIL"


@pytest.mark.parametrize("controllers,result", [("", "FAIL"), ("Controller 02:00:00:00:00:01 x13s [default]", "PASS")])
def test_bluetooth_passes_only_with_a_controller_that_bluez_can_use(tmp_path, controllers, result):
    assert report(tmp_path, controllers=controllers)["Bluetooth"] == result


def test_the_report_shows_a_stopped_dsp_and_a_loaded_camera(tmp_path):
    rows = report(tmp_path, state="offline", camera=True)
    assert rows["Processor qcadsp8280.mbn"] == "FAIL" and rows["Camera driver off"] == "FAIL"
