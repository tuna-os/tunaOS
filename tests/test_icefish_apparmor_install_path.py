"""Icefish's AppArmor profiles (tunaOS#5487), checked without Nix.

The profiles enforce, so a missing rule breaks an install. The needs below come
from the pinned fishermand source and the medium's launch wrapper. The gnome
install-boot VM test measures the same profiles on a kernel.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = (ROOT / "icefish/modules/medium-live.nix").read_text()
INSTALL_BOOT = (ROOT / "icefish/tests/install-boot.nix").read_text()
WRAPPER = (ROOT / "installer-medium/live/usr/libexec/medium-fishermand").read_text()


def policies():
    """{policy key: (state, profile text without comments)}"""
    found = re.findall(
        r"([\w-]+) = \{\s*state = \"(\w+)\";\s*profile = ''\n(.*?)\n\s*'';", MODULE, re.S
    )
    return {key: (state, re.sub(r"(?m)#.*$", "", text)) for key, state, text in found}


def profile_name(text):
    """The kernel's name: the declared one, or else the attachment path."""
    head = text.split("{\n", 1)[0].split()
    return head[1] if head[0] == "profile" else head[0]


def granted(text, path):
    """Union of the permissions that the file rules grant on path."""
    perms = set()
    for glob, mode in re.findall(r"(?m)^\s*(/\S+)\s+([a-z]+),", text):
        pattern = re.escape(glob).replace(r"\*\*", ".+").replace(r"\*", "[^/]+")
        if re.fullmatch(pattern, path):
            perms |= set(mode)
    return perms


def test_both_profiles_enforce():
    assert {k: state for k, (state, _) in policies().items()} == {
        "fishermand": "enforce",
        "gnome-setup": "enforce",
    }


def test_the_gate_enters_a_profile_that_exists():
    names = {profile_name(text) for _, text in policies().values()}
    entered = re.findall(r"aa-exec -p (\S+)", INSTALL_BOOT)
    assert entered, "the gate runs no disk operation under a profile"
    assert set(entered) <= names, f"aa-exec names {entered}, the kernel loads {names}"
    labels = re.findall(r'test "\$label" = "(\S+) \(enforce\)"', INSTALL_BOOT)
    assert labels == entered


def test_fishermand_may_run_the_pinned_systemd_tools():
    # medium-fishermand puts this mount on PATH and LD_LIBRARY_PATH.
    mount = re.search(r"MEDIUM_SYSEXT_MOUNT:-([^}]+)\}", WRAPPER).group(1)
    _, text = policies()["fishermand"]
    assert {"r", "i", "x"} <= granted(text, f"{mount}/usr/libexec/medium-sysinstall/systemd-repart")
    assert {"r", "m"} <= granted(text, f"{mount}/usr/lib64/medium-sysinstall/libsystemd-shared.so")


def test_fishermand_may_do_what_an_install_does():
    _, text = policies()["fishermand"]
    # systemd-repart locks the target disk; efibootmgr writes the boot entry;
    # the target is mounted below the daemon's work directory.
    assert {"r", "w", "k"} <= granted(text, "/dev/vdb")
    assert {"r", "w"} <= granted(text, "/sys/firmware/efi/efivars/Boot0001-guid")
    assert "w" not in granted(text, "/sys/kernel/uevent_helper")
    assert {"r", "w", "k", "l"} <= granted(text, "/run/fishermand/install-1/mnt/root/etc/passwd")
    capabilities = set(re.findall(r"capability (\w+),", text))
    assert {"sys_admin", "ipc_lock", "linux_immutable"} <= capabilities
    assert re.search(r"network alg,", text), "cryptsetup uses AF_ALG for keyslots"
    assert re.search(r"(?m)^\s*dbus,", text), "pkcheck and systemctl use the system bus"
