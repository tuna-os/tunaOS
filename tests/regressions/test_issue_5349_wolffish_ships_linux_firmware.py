"""tunaOS#5349: wolffish images install linux-firmware from Chainguard extras.

The kernel recipe shipped without firmware, so a wolffish image had drivers for
Wi-Fi, GPU and network devices and no files for them to load. Until tunaOS has
its own recipe (tunaos-packages#1588), the packages come from Chainguard's
public `extras` repository, for that one install only.

Falsification: drop the install, the checksum check or the key removal from
Containerfile.wolfi, or move the install after dracut, and a test fails.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPO = "https://packages.cgr.dev/extras"
KEY_SHA = "b4880c0478da88ba3fafc9dafe61145bd6c06353bfe9eff93047dcb8dec64132"
KEY_PATH = "/etc/apk/keys/chainguard-extras.rsa.pub"
PACKAGES = (
    "linux-firmware",
    "linux-firmware-amd-ucode",
    "linux-firmware-amdgpu",
    "linux-firmware-brcm",
    "linux-firmware-intel-bluetooth",
    "linux-firmware-intel-graphics",
    "linux-firmware-iwlwifi",
    "linux-firmware-mediatek",
    "linux-firmware-rtl-nic",
)


def _code():
    """Containerfile.wolfi without comment lines."""
    text = (ROOT / "Containerfile.wolfi").read_text(encoding="utf-8")
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


def _firmware_run():
    runs = re.split(r"^(?=RUN |FROM |ARG |ENV |COPY |LABEL )", _code(), flags=re.MULTILINE)
    found = [run for run in runs if "linux-firmware" in run]
    assert len(found) == 1, found
    return found[0]


def test_every_firmware_package_is_installed_from_extras():
    run = _firmware_run()
    words = run.replace(";", " ").split()
    assert not [p for p in PACKAGES if p not in words]
    assert re.search(rf"apk add [^;]*--repository {re.escape(REPO)}\b", run), run


def test_the_firmware_is_installed_before_the_initramfs_is_built():
    code = _code()
    assert code.index("linux-firmware") < code.index("dracut --force")


def test_the_key_is_verified_before_it_is_trusted():
    run = _firmware_run()
    assert KEY_SHA in run
    assert run.index("sha256sum -c") < run.index(KEY_PATH) < run.index("apk add")


def test_neither_the_repository_nor_the_key_stays_in_the_image():
    run = _firmware_run()
    assert re.search(rf"rm -f [^;]*{re.escape(KEY_PATH)}", run[run.index("apk add") :]), run
    assert "/etc/apk/repositories" not in run
    assert len(re.findall(re.escape(REPO) + r"(?![/\w.-])", _code())) == 1


def test_the_build_checks_that_the_firmware_arrived():
    run = _firmware_run()
    after = run[run.index("apk add") :]
    assert "/usr/lib/firmware/amdgpu" in after
    assert "iwlwifi-*" in after
