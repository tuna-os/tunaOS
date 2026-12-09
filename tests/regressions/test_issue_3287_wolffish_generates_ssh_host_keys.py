"""tunaOS#3287 on wolffish:tuna: the boot gate reached no sshd (run 47467915372).

Wolfi's openssh-server ships no systemd unit, and since #5462 the image ships no
host keys (tunaOS#3287). The tuna Gate enables `sshd.service` in its test layer
(scripts/corral-boot-gate.sh); on wolffish there was no such unit, the guest
console said "ssh: no sshd/ssh unit enabled or active", and the host saw
"kex_exchange_identification: read: Connection reset by peer".

The image now ships sshd.service and sshd-keygen.service under
system_files_overrides/wolffish (delivered by 92-variant-customizations.sh).
sshd-keygen runs `ssh-keygen -A` before sshd whenever a key is missing, as
Fedora's sshd-keygen@ and Arch's sshdgenkeys do, and the build-time "no baked
keys" check stays. sshd stays off by default.

Falsification: delete sshd.service and test_the_image_ships_an_sshd_unit fails;
drop the keygen ordering or its missing-key conditions and
test_keys_are_generated_before_sshd_whenever_one_is_missing fails; drop the
preset line and test_sshd_stays_off_by_default fails; drop the build-time
check and test_the_no_baked_keys_check_stays fails; drop openssh-server from the
base install and test_the_base_stage_installs_openssh_itself fails.
"""

from __future__ import annotations

import configparser
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OVERRIDES = ROOT / "system_files_overrides/wolffish"
UNITS = OVERRIDES / "usr/lib/systemd/system"
PRESET = OVERRIDES / "usr/lib/systemd/system-preset/50-tunaos-wolffish.preset"


def unit(name: str) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(strict=False, interpolation=None)
    parser.optionxform = str
    parser.read_string((UNITS / name).read_text(encoding="utf-8"))
    return parser


def words(value: str) -> set[str]:
    return set(value.split())


def test_the_image_ships_an_sshd_unit():
    sshd = unit("sshd.service")
    assert sshd["Service"]["ExecStart"].split()[0] == "/usr/bin/sshd"
    assert "-D" in sshd["Service"]["ExecStart"].split()
    assert sshd["Install"]["WantedBy"] == "multi-user.target"


def test_keys_are_generated_before_sshd_whenever_one_is_missing():
    sshd = unit("sshd.service")
    assert "sshd-keygen.service" in words(sshd["Unit"]["Wants"])
    assert "sshd-keygen.service" in words(sshd["Unit"]["After"])
    text = (UNITS / "sshd-keygen.service").read_text(encoding="utf-8")
    keygen = unit("sshd-keygen.service")
    assert keygen["Service"]["Type"] == "oneshot"
    assert keygen["Service"]["ExecStart"] == "/usr/bin/ssh-keygen -A"
    assert "sshd.service" in words(keygen["Unit"]["Before"])
    # Triggering conditions (`|!`): any one missing key runs it, on any boot.
    missing = set(re.findall(r"^ConditionPathExists=\|!(\S+)$", text, flags=re.M))
    assert {"/etc/ssh/ssh_host_ed25519_key", "/etc/ssh/ssh_host_ecdsa_key",
            "/etc/ssh/ssh_host_rsa_key"} <= missing
    assert "ConditionFirstBoot" not in text


def test_sshd_stays_off_by_default():
    rows = [line.split() for line in PRESET.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith("#")]
    assert ["disable", "sshd.service"] in rows
    assert ["enable", "sshd.service"] not in rows


def test_the_base_stage_installs_openssh_itself():
    # 40-services.sh's ensure_openssh_installed skips the install when an
    # sshd.service exists, and this image ships its own unit. A first build of
    # this fix had the units and no sshd binary.
    text = (ROOT / "Containerfile.wolfi").read_text(encoding="utf-8")
    base = text[text.index("AS base\n"):text.index("AS system\n")]
    install = re.sub(r"\\\n", " ", base)
    assert re.search(r"apk add [^\n]*\bopenssh-server\b", install)


def test_the_no_baked_keys_check_stays():
    text = (ROOT / "Containerfile.wolfi").read_text(encoding="utf-8")
    assert "RUN rm -f /etc/ssh/ssh_host_*" in text
    assert "for key in /etc/ssh/ssh_host_*" in text
