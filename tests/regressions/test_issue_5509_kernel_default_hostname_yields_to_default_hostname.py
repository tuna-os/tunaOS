"""tunaOS#5509: an unconfigured marlin is named "marlin", not "archlinux".

Arch's kernel is built with CONFIG_DEFAULT_HOSTNAME="archlinux". PID 1 applies
os-release DEFAULT_HOSTNAME only when the kernel has no hostname yet, so it
kept "archlinux". That happened even though the published marlin:pantheon
initramfs (sha256:992f5960…) has DEFAULT_HOSTNAME="marlin" in its
initrd-release, which its os-release links point to. The strict guest check
failed `hostname` in both install modes (iso-builder run 47568465089).

90-image-info.sh, which every base runs, now installs
tunaos-default-hostname.service. The unit is enabled by a static wants link
under /usr. It applies DEFAULT_HOSTNAME only when nothing configured a
hostname.

Falsification: behavioural. The tests run the helper that 90-image-info.sh
installs against a fake root. Remove the write to /proc/sys/kernel/hostname
and the archlinux case fails. Drop any one guard (/etc/hostname,
systemd.hostname=, the system.hostname credential) and its case fails.
"""

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "build_scripts" / "90-image-info.sh"


def _heredoc(target: str) -> str:
    text = SCRIPT.read_text(encoding="utf-8")
    m = re.search(
        r"install -Dm0\d{3} /dev/stdin " + re.escape(target) + r" <<'EOF'\n(.*?)\nEOF\n",
        text,
        re.S,
    )
    assert m, f"90-image-info.sh does not install {target}"
    return m.group(1)


def _run(tmp_path: Path, *, kernel: str, default: str = "marlin",
         etc_hostname: str | None = None, cmdline: str = "quiet",
         credential: bool = False) -> str:
    fake = tmp_path / "root"
    (fake / "etc").mkdir(parents=True)
    (fake / "usr/lib").mkdir(parents=True)
    (fake / "proc/sys/kernel").mkdir(parents=True)
    (fake / "usr/lib/os-release").write_text(f'NAME="Marlin"\nDEFAULT_HOSTNAME="{default}"\n')
    (fake / "etc/os-release").symlink_to("../usr/lib/os-release")
    (fake / "proc/sys/kernel/hostname").write_text(kernel)
    (fake / "proc/cmdline").write_text(cmdline + "\n")
    if etc_hostname is not None:
        (fake / "etc/hostname").write_text(etc_hostname)
    if credential:
        (fake / "run/credentials/@system").mkdir(parents=True)
        (fake / "run/credentials/@system/system.hostname").write_text("cred")
    helper = _heredoc("/usr/libexec/tunaos-default-hostname")
    for prefix in ("/etc/", "/usr/lib/", "/proc/", "/run/"):
        helper = helper.replace(prefix, f"{fake}{prefix}")
    script = tmp_path / "helper.sh"
    script.write_text(helper)
    subprocess.run(["sh", str(script)], check=True, capture_output=True)
    return (fake / "proc/sys/kernel/hostname").read_text()


def test_arch_kernel_default_is_replaced(tmp_path: Path) -> None:
    assert _run(tmp_path, kernel="archlinux") == "marlin"


def test_installer_hostname_wins(tmp_path: Path) -> None:
    assert _run(tmp_path, kernel="archlinux", etc_hostname="# set by installer\nmybox\n") == "archlinux"


def test_empty_etc_hostname_counts_as_unset(tmp_path: Path) -> None:
    assert _run(tmp_path, kernel="archlinux", etc_hostname="# only a comment\n\n") == "marlin"


def test_kernel_cmdline_hostname_wins(tmp_path: Path) -> None:
    assert _run(tmp_path, kernel="fromcmdline", cmdline="quiet systemd.hostname=fromcmdline") == "fromcmdline"


def test_credential_hostname_wins(tmp_path: Path) -> None:
    assert _run(tmp_path, kernel="fromcred", credential=True) == "fromcred"


@pytest.mark.parametrize("kernel", ["marlin"])
def test_already_default_is_left_alone(tmp_path: Path, kernel: str) -> None:
    assert _run(tmp_path, kernel=kernel) == "marlin"


def test_unit_is_statically_enabled_and_skips_the_initrd() -> None:
    unit = _heredoc("/usr/lib/systemd/system/tunaos-default-hostname.service")
    assert "ExecStart=/usr/libexec/tunaos-default-hostname" in unit
    assert "Before=sysinit.target systemd-hostnamed.service network-pre.target" in unit
    assert "ConditionPathExists=!/etc/initrd-release" in unit
    text = SCRIPT.read_text(encoding="utf-8")
    assert (
        "ln -sf ../tunaos-default-hostname.service \\\n"
        "\t/usr/lib/systemd/system/sysinit.target.wants/tunaos-default-hostname.service"
    ) in text
