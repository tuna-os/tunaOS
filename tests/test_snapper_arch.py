"""Snapper multi-arch (amd64 and arm64) build and gate contract (#5428).

Validates that Snapper's in-house session snap recipes, Containerfile, rootfs
helpers, and snapper/ci.sh support both amd64 and arm64, while failing closed
on unsupported architectures and on KDE/arm64 (upstream kf6-core26 and
plasma-core-desktop dropped arm64).
"""
from __future__ import annotations

import base64
import os
import re
import subprocess
import tomllib
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
SNAPPER = ROOT / "snapper"
CI = SNAPPER / "ci.sh"
CONTAINERFILE = SNAPPER / "Containerfile"
ORAS_INSTALL = ROOT / ".github/scripts/install-oras.sh"

INHOUSE_SNAPS = sorted(p.parent.parent.name for p in (SNAPPER / "snaps").glob("*/snap/snapcraft.yaml"))
ARM64_GNOME_BASED = ("gnome", "xfce", "cosmic", "niri", "tuna", "pantheon")


def run_ci(args: str, *, desktop: str = "gnome", arch: str, tmp_path: Path) -> subprocess.CompletedProcess:
    env = {
        **os.environ,
        "DESKTOP": desktop,
        "ARCH": arch,
        "WORK": str(tmp_path / "work"),
        "EVIDENCE": str(tmp_path / "ev"),
    }
    return subprocess.run(
        ["bash", "-c", f'source "{CI}" {args}'],
        check=False,
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )


def test_inhouse_snap_recipes_declare_amd64_and_arm64_platforms():
    assert INHOUSE_SNAPS, "expected in-house snap recipes under snapper/snaps/"
    for name in INHOUSE_SNAPS:
        data = yaml.safe_load((SNAPPER / "snaps" / name / "snap/snapcraft.yaml").read_text())
        platforms = data.get("platforms") or {}
        for arch in ("amd64", "arm64"):
            assert arch in platforms, f"{name}: missing {arch} in platforms"
            assert platforms[arch]["build-on"] == [arch]
            assert platforms[arch]["build-for"] == [arch]


def test_containerfile_uses_targetarch_and_pinned_oras_checksums():
    text = CONTAINERFILE.read_text()
    assert "ARG TARGETARCH=amd64" in text
    assert 'oras_${ORAS_VERSION}_linux_${TARGETARCH}.tar.gz' in text
    assert 'bootc-toolchain-sid:${BOOTC_VERSION}-${TARGETARCH}' in text
    assert "bootc-toolchain-sid:${BOOTC_VERSION}-amd64" not in text

    oras_script = ORAS_INSTALL.read_text()
    for arch, key in (("amd64", "ORAS_SHA256_AMD64"), ("arm64", "ORAS_SHA256_ARM64")):
        match = re.search(rf'1\.2\.0_{arch}\)\s+sha256="([0-9a-f]{{64}})"', oras_script)
        assert match, f"missing ORAS 1.2.0 checksum for {arch} in install-oras.sh"
        assert f"ARG {key}={match.group(1)}" in text


@pytest.mark.parametrize(
    "relative_path",
    ["snapper/payload.sh", "snapper/medium-payload.sh", "snapper/bootcify.sh"],
)
def test_build_helpers_do_not_hardcode_x86_64_triplet(relative_path):
    text = (ROOT / relative_path).read_text()
    assert "/usr/lib/x86_64-linux-gnu" not in text
    assert "aarch64-linux-gnu" in text


def test_snapper_report_selects_tty_by_architecture():
    text = (SNAPPER / "rootfs/usr/libexec/snapper-report").read_text()
    assert "/dev/ttyAMA0" in text
    assert "/dev/ttyS0" in text


def test_snapper_report_states_pipewire_and_gate_reads_it():
    report = (SNAPPER / "rootfs/usr/libexec/snapper-report").read_text()
    assert "SNAPPER-PIPEWIRE gate pipewire=" in report
    assert "snap.pipewire.wireplumber-bin.service" in report
    assert "SNAPPER-PIPEWIRE" in CI.read_text()


def test_ci_rejects_unsupported_arch(tmp_path):
    proc = subprocess.run(
        ["bash", str(CI), "true"],
        check=False,
        cwd=ROOT,
        env={
            **os.environ,
            "DESKTOP": "gnome",
            "ARCH": "riscv64",
            "WORK": str(tmp_path / "work"),
            "EVIDENCE": str(tmp_path / "ev"),
        },
        capture_output=True,
        text=True,
    )
    assert proc.returncode != 0
    assert "ARCH must be amd64 or arm64" in proc.stderr


@pytest.mark.parametrize("desktop", ARM64_GNOME_BASED)
def test_ci_desktop_specs_configures_arm64_model_and_arch(desktop, tmp_path):
    proc = run_ci(
        'true && desktop_specs && printf "%s\\n" "${ARGS[@]}"',
        desktop=desktop,
        arch="arm64",
        tmp_path=tmp_path,
    )
    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.splitlines()
    assert "--arch" in lines and lines[lines.index("--arch") + 1] == "arm64"
    assert "ci/ubuntu-core-desktop-26-arm64-amd64-dangerous.model" in lines


def test_ci_desktop_specs_rejects_kde_on_arm64(tmp_path):
    proc = run_ci("true && desktop_specs", desktop="kde", arch="arm64", tmp_path=tmp_path)
    assert proc.returncode != 0
    assert "amd64-only" in proc.stderr


def test_ci_desktop_specs_accepts_kde_on_amd64(tmp_path):
    proc = run_ci(
        'true && desktop_specs && printf "%s\\n" "${ARGS[@]}"',
        desktop="kde",
        arch="amd64",
        tmp_path=tmp_path,
    )
    assert proc.returncode == 0, proc.stderr
    assert "ci/ubuntu-core-desktop-kde-26-amd64-dangerous.model" in proc.stdout.splitlines()


def test_firstboot_probe_writes_to_the_arm64_serial_console():
    text = CI.read_text()
    function = re.search(r"^probe_credentials\(\) \{.*?^\}$", text, re.MULTILINE | re.DOTALL)[0]
    script = f'CONSOLE=ttyAMA0,115200\n{function}\nprobe_credentials\nprintf "%s\\n" "${{smbios[1]}}"'
    done = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True, timeout=30)
    probe = base64.b64decode(done.stdout.split("binary:snapper.probe=", 1)[1]).decode()
    assert "} >/dev/ttyAMA0" in probe
    assert "ttyS0" not in probe


@pytest.mark.parametrize(("arch", "needs_usb_keyboard"), [("arm64", True), ("amd64", False)])
def test_qemu_machine_has_a_keyboard_for_the_firstboot_keys(arch, needs_usb_keyboard):
    # q35 has a PS/2 keyboard; the arm64 `virt` machine has no input device, so
    # QMP send-key reaches nothing without one.
    machine = "virt" if arch == "arm64" else "q35"
    # The array holds "${accel[@]}" and "${fw[@]}", and no ")".
    qemu_args = re.search(rf"QEMU_ARGS=\([^)]*-machine {machine} [^)]*\)", CI.read_text())
    joined = " ".join(qemu_args[0].split())
    assert ("-device qemu-xhci -device usb-kbd" in joined) is needs_usb_keyboard


@pytest.mark.parametrize(("machine", "serial"), [("x86_64", "ttyS0"), ("aarch64", "ttyAMA0")])
def test_image_kargs_name_the_serial_console_of_each_architecture(machine, serial):
    # bootc applies a kargs.d file when match-architectures is absent or names
    # the machine.
    kargs: list[str] = []
    for path in sorted((SNAPPER / "rootfs/usr/lib/bootc/kargs.d").glob("*.toml")):
        data = tomllib.loads(path.read_text())
        if machine in data.get("match-architectures", [machine]):
            kargs += data["kargs"]
    # The last console= is /dev/console.
    assert kargs == ["console=tty0", f"console={serial},115200"]


@pytest.mark.parametrize("desktop", ["xfce", "tuna", "pantheon"])
def test_local_snaps_are_refused_on_a_host_that_is_not_26_04(desktop, tmp_path):
    # In LXD the loopback package shim is out of reach and snapcraft logs move
    # to $HOME: the in-house snaps pack on a 26.04 host only.
    os_release = tmp_path / "os-release"
    os_release.write_text('VERSION_ID="24.04"\n')
    proc = run_ci(
        f'true && OS_RELEASE="{os_release}" && sudo() {{ echo "sudo $*"; }} && '
        "snapcraft() { :; } && snaps",
        desktop=desktop,
        arch="arm64",
        tmp_path=tmp_path,
    )
    assert proc.returncode != 0
    assert "Ubuntu 26.04 host" in proc.stderr
    assert "sudo" not in proc.stdout
