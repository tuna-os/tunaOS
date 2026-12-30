"""ADR 0020 trial: the opt-in Aurora Silicon stack beside the default Asahi one.

The build scripts write to absolute system paths, so each test runs a copy whose
system paths point into a scratch root. Only the package manager, `uname` and
the network are stubs; gpg, tar and the scripts themselves are real.
"""

from __future__ import annotations

import configparser
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/aurora-trial.yml"
BONITO_APPLE_DESKTOPS = ("gnome", "cosmic", "kde", "niri", "xfce")
VERIFIER = ROOT / "scripts/verify-asahi-image.sh"
CONTAINERFILE = ROOT / "build_scripts/asahi/Containerfile.aurora-trial"
PLUGINS = ("05-rpmostree.install", "50-dracut.install")
KVER = "7.3.0-94.fc45.aurora.aarch64"
SYSTEM_PATH = re.compile(r"(?<![\w$}./!-])/(?=(?:usr|etc|boot|tmp|var)[/\s\"'])")


def stub(bindir: Path, name: str, body: str) -> None:
    path = bindir / name
    path.write_text(f"#!/bin/bash\n{body}\n")
    path.chmod(0o755)


class Overlay:
    """A copy of the overlay scripts that can only touch `self.root`."""

    def __init__(self, tmp: Path, os_id: str, version: str):
        self.root = tmp / "root"
        self.scripts = tmp / "build_scripts"
        self.bin = tmp / "bin"
        self.log = tmp / "calls.log"
        self.log.write_text("")
        self.bin.mkdir()
        for sub in ("overlay", "asahi"):
            (self.scripts / sub).mkdir(parents=True)
        for directory in ("etc/yum.repos.d", "usr/lib/modules", "usr/lib/dracut/dracut.conf.d", "boot", "tmp"):
            (self.root / directory).mkdir(parents=True)
        (self.root / "etc/os-release").write_text(f'ID={os_id}\nVERSION_ID="{version}"\n')
        self.copy("overlay/asahi.sh")
        self.copy("asahi/install-aurora-stack.sh")
        self.script("asahi/install-bootbin-sync.sh", f'echo bootbin-sync >>"{self.log}"')
        self.script("asahi/use-systemd-boot.sh", f'echo use-systemd-boot >>"{self.log}"')
        stub(self.bin, "lsinitrd", "echo usr/lib/systemd/system/bootc-root-setup.service")
        # Its own tests are in aurora_updater/bootbin.py.
        self.script("asahi/install-aurora-bootbin.sh", f'echo aurora-bootbin >>"{self.log}"')
        stub(self.bin, "uname", "echo aarch64")
        stub(self.bin, "dracut", f'echo "dracut $*" >>"{self.log}"')
        # Nothing in these tests may reach the network or the host's rpmdb.
        for name in ("curl", "rpm", "dnf"):
            stub(self.bin, name, f'echo "{name} $*" >>"{self.log}"')

    def copy(self, name: str) -> None:
        text = (ROOT / "build_scripts" / name).read_text()
        text = SYSTEM_PATH.sub(f"{self.root}/", text)
        self.script(name, text.split("\n", 1)[1])

    def script(self, name: str, body: str) -> None:
        path = self.scripts / name
        path.write_text(f"#!/bin/bash\n{body}\n")
        path.chmod(0o755)

    def run(self, name: str = "overlay/asahi.sh", **env: str) -> subprocess.CompletedProcess[str]:
        base = {k: v for k, v in os.environ.items() if k != "ASAHI_STACK"}
        base["PATH"] = f"{self.bin}:{base['PATH']}"
        base["TMPDIR"] = str(self.root / "tmp")
        return subprocess.run(["bash", str(self.scripts / name)], env={**base, **env},
                              capture_output=True, text=True, check=False, timeout=60)

    @property
    def calls(self) -> list[str]:
        return self.log.read_text().splitlines()

    def kernel_stub(self, kver: str, dracut_module: str, dracut_conf: str) -> str:
        lib = self.root / "usr/lib"
        return (f'mkdir -p "{lib}/modules/{kver}/dtb/apple" "{lib}/dracut/modules.d/{dracut_module}"\n'
                f'touch "{lib}/modules/{kver}/vmlinuz"\n'
                f"echo 'add_dracutmodules+=\" {dracut_conf} \"' >\"{lib}/dracut/dracut.conf.d/10-vendor.conf\"")


# ── The switch ──────────────────────────────────────────────────────────────

ASAHI_DNF = [
    "dnf -y copr enable @asahi/fedora-remix-branding",
    "dnf -y install asahi-repos",
    "dnf -y remove --noautoremove kernel kernel-core kernel-modules kernel-modules-core kernel-modules-extra",
    "dnf -y install --allowerasing kernel-16k kernel-16k-modules-extra asahi-platform-metapackage "
    "alsa-ucm-asahi tiny-dfr uboot-images-armv8 asahi-fwupdate dracut-asahi "
    "update-m1n1 asahi-scripts",
]


@pytest.mark.parametrize("env", [{}, {"ASAHI_STACK": ""}, {"ASAHI_STACK": "asahi"}])
@pytest.mark.parametrize("version", ["44", "45"])
def test_the_default_stack_runs_the_same_asahi_commands(tmp_path, env, version):
    overlay = Overlay(tmp_path, "fedora", version)
    kernel = overlay.kernel_stub("7.3.9-400.asahi.fc44.aarch64+16k", "99asahi-firmware", "asahi-firmware")
    stub(overlay.bin, "dnf", f'echo "dnf $*" >>"{overlay.log}"\n'
                             f'case "$*" in *--allowerasing*) {kernel.replace(chr(10), "; ")} ;; esac')
    overlay.script("asahi/install-aurora-stack.sh", f'echo aurora >>"{overlay.log}"')
    result = overlay.run(**env)
    assert result.returncode == 0, result.stderr
    assert overlay.calls[:4] == ASAHI_DNF
    assert overlay.calls[4] == "bootbin-sync"
    assert "aurora" not in overlay.calls


@pytest.mark.parametrize("has_unit", [True, False])
def test_fedora_moves_to_systemd_boot_before_the_initramfs_is_built(tmp_path, has_unit):
    overlay = Overlay(tmp_path, "fedora", "44")
    kernel = overlay.kernel_stub("7.3.9-400.asahi.fc44.aarch64+16k", "99asahi-firmware", "asahi-firmware")
    stub(overlay.bin, "dnf", f'case "$*" in *--allowerasing*) {kernel.replace(chr(10), "; ")} ;; esac')
    if not has_unit:
        stub(overlay.bin, "lsinitrd", "echo usr/lib/systemd/system/other.service")
    result = overlay.run()
    steps = [call.split()[0] for call in overlay.calls if call.startswith(("use-systemd", "dracut"))]
    assert steps == ["use-systemd-boot", "dracut"]
    assert (result.returncode == 0) is has_unit, result.stderr
    if not has_unit:
        assert "bootc-root-setup.service" in result.stderr


def test_systemd_boot_replaces_the_grub_payload_and_turns_composefs_on(tmp_path):
    overlay = Overlay(tmp_path, "fedora", "45")
    overlay.copy("asahi/use-systemd-boot.sh")
    usr = overlay.root / "usr/lib"
    for name in ("bootupd/updates/EFI.json", "efi/grub2/1/EFI/fedora/grubaa64.efi",
                 "efi/shim/1/EFI/fedora/shimaa64.efi", "ostree/prepare-root.conf",
                 "systemd/boot/efi/systemd-bootaa64.efi"):
        (usr / name).parent.mkdir(parents=True, exist_ok=True)
        (usr / name).write_text("[composefs]\nenabled = no\n")
    (usr / "modules/1.0/kernel").mkdir(parents=True)
    (usr / "modules/1.0/kernel/overlay.ko.xz").write_text("")
    # The script takes the kernel release, which run() does not pass.
    overlay.script("call.sh", f'"{overlay.scripts}/asahi/use-systemd-boot.sh" 1.0')
    result = overlay.run("call.sh")
    assert result.returncode == 0, result.stderr
    assert overlay.calls == ["dnf -y install systemd-boot-unsigned"]
    assert not (usr / "bootupd/updates").exists()
    assert not (usr / "efi/grub2").exists()
    assert not (usr / "efi/shim").exists()
    assert "enabled = yes" in (usr / "ostree/prepare-root.conf").read_text()
    conf = (usr / "dracut/dracut.conf.d/30-apple-composefs.conf").read_text()
    assert conf == 'add_dracutmodules+=" bootc "\nadd_drivers+=" overlay "\n'


@pytest.mark.parametrize(("os_id", "version", "stack"), [
    ("fedora", "45", "auroras"),
    ("fedora", "45", "Aurora"),
    ("fedora", "44", "aurora"),
    ("fedora", "43", "aurora"),
    ("ubuntu", "24.04", "aurora"),
    ("centos", "10", "aurora"),
    ("almalinux", "45", "aurora"),
    ("debian", "45", "aurora"),
    ("centos", "10", "unknown"),
])
def test_an_unsupported_stack_stops_before_any_package_command(tmp_path, os_id, version, stack):
    overlay = Overlay(tmp_path, os_id, version)
    result = overlay.run(ASAHI_STACK=stack)
    assert result.returncode != 0
    assert "ASAHI_STACK" in result.stderr
    assert overlay.calls == []


@pytest.mark.parametrize(("os_id", "version", "installer_script"), [
    ("fedora", "46", "install-aurora-stack.sh"),
    ("eln", "11", "install-aurora-stack.sh"),
    ("archarm", "", "install-aurora-arch.sh"),
])
def test_each_supported_base_runs_its_own_aurora_installer(tmp_path, os_id, version, installer_script):
    overlay = Overlay(tmp_path, os_id, version)
    # As on Arch, the packages leave no 99asahi-firmware stub.
    overlay.script(f"asahi/{installer_script}",
                   f'echo {installer_script} >>"{overlay.log}"\n'
                   + overlay.kernel_stub("7.3.0-1-100-ARCH", "99aurora-firmware", "aurora-firmware"))
    stub(overlay.bin, "pacman", f'echo "pacman $*" >>"{overlay.log}"')
    result = overlay.run(ASAHI_STACK="aurora")
    assert result.returncode == 0, result.stderr
    assert installer_script in overlay.calls
    # Nothing of the Asahi stack: no package command of the overlay itself, no
    # second boot.bin owner and no vendored Asahi dracut module.
    assert not [call for call in overlay.calls
                if call.startswith(("pacman -S", "pacman -R", "dnf -y", "curl ")) or call == "bootbin-sync"]


# A bare sid has no VERSION_ID; a TunaOS parent has "1" (90-image-info.sh).
@pytest.mark.parametrize("version", ["", "1"])
def test_debian_sid_is_supported_with_and_without_a_version_id(tmp_path, version):
    overlay = Overlay(tmp_path, "debian", version)
    (overlay.root / "etc/debian_version").write_text("forky/sid\n")
    (overlay.root / "var/lib/apt/lists").mkdir(parents=True)
    overlay.script("asahi/install-aurora-debian.sh",
                   f'echo aurora-debian >>"{overlay.log}"\n'
                   + overlay.kernel_stub("7.3.0-12-aurora", "99aurora-firmware", "aurora-firmware"))
    stub(overlay.bin, "apt-get", "exit 0")
    result = overlay.run(ASAHI_STACK="aurora")
    assert result.returncode == 0, result.stderr
    assert "aurora-debian" in overlay.calls


def test_the_arch_repositories_of_the_trial_can_install_but_not_upgrade(tmp_path):
    """A `pacman -Syu` must not take Aurora's gnome-shell through `replaces=`."""
    overlay = Overlay(tmp_path, "archarm", "1")
    overlay.copy("asahi/install-aurora-arch.sh")
    fingerprint = re.search(r"^KEY_FINGERPRINT=(\w+)$",
                            (ROOT / "build_scripts/asahi/install-aurora-arch.sh").read_text(), re.M)[1]
    base = "[options]\n[core]\nInclude = x\n"
    (overlay.root / "etc/pacman.conf").write_text(base)
    seen = tmp_path / "pacman.conf.seen"
    stub(overlay.bin, "gpg", f'printf "pub:\\nfpr:::::::::{fingerprint}:\\n"')
    stub(overlay.bin, "curl", 'while (($#)); do [ "$1" = -o ] && : >"$2"; shift; done')
    stub(overlay.bin, "sha256sum", "cat >/dev/null")  # unread input is a SIGPIPE under pipefail
    stub(overlay.bin, "pacman-key", "exit 0")
    stub(overlay.bin, "pacman-conf", f'echo "{overlay.root}/var/lib/pacman"')
    # Stop at the first sync, with the configuration that pacman would read.
    stub(overlay.bin, "pacman", f'cp "{overlay.root}/etc/pacman.conf" "{seen}"; exit 1')
    assert overlay.run("asahi/install-aurora-arch.sh").returncode != 0
    conf = configparser.ConfigParser(allow_no_value=True)
    conf.read_string(seen.read_text())
    added = [name for name in conf.sections() if name not in ("options", "core")]
    assert "aurora" in added
    for name in added:
        usage = set(conf[name]["usage"].split())
        assert "Install" in usage and not usage & {"Upgrade", "All"}, name
    assert (overlay.root / "etc/pacman.conf").read_text() == base


@pytest.mark.parametrize(("missing", "passes"), [("", True), ("mutter-common", False)])
def test_the_gnome_check_fails_when_a_debian_package_is_missing(tmp_path, missing, passes):
    workflow = yaml.safe_load((ROOT / ".github/workflows/aurora-trial-families.yml").read_text())
    run = next(s["run"] for s in workflow["jobs"]["recipe"]["steps"]
               if s["name"] == "Check that GNOME is still installed")
    script = run.split("sh -ec '", 1)[1].rsplit("'", 1)[0]
    # Like dpkg-query: it prints the packages that it has, and fails for the rest.
    stub(tmp_path, "dpkg-query", f"""
status=0
for p in "${{@:4}}"; do
    if [ "$p" = "{missing}" ]; then status=1; else echo "install ok installed $p 1"; fi
done
exit $status""")
    for tool in ("sh", "awk"):
        (tmp_path / tool).symlink_to(shutil.which(tool))
    # Only these on PATH, so the script takes its dpkg branch.
    result = subprocess.run([str(tmp_path / "sh"), "-ec", script], env={"PATH": str(tmp_path)},
                            capture_output=True, text=True, check=False)
    assert (result.returncode == 0) is passes, result.stdout + result.stderr


def test_the_aurora_stack_skips_only_the_asahi_owned_common_steps(tmp_path):
    overlay = Overlay(tmp_path, "fedora", "45")
    overlay.script("asahi/install-aurora-stack.sh",
                   overlay.kernel_stub(KVER, "99asahi-firmware", "aurora-firmware kernel-modules-aurora"))
    result = overlay.run(ASAHI_STACK="aurora")
    assert result.returncode == 0, result.stderr
    assert "bootbin-sync" not in overlay.calls
    # The Asahi conf names kernel-modules-asahi, a dracut module Aurora lacks.
    assert not (overlay.root / "usr/lib/dracut/dracut.conf.d/10-asahi.conf").exists()
    dracut = [call for call in overlay.calls if call.startswith("dracut ")]
    assert len(dracut) == 1 and f"--kver {KVER}" in dracut[0]
    assert not any("copr" in call for call in overlay.calls)


# ── The Aurora installer ────────────────────────────────────────────────────

def gpg(home: str, *args: str) -> str:
    return subprocess.run(["gpg", "--homedir", home, "--batch", "--pinentry-mode", "loopback",
                           "--passphrase", "", *args], check=True, capture_output=True, text=True).stdout


@pytest.fixture(scope="module")
def release(tmp_path_factory):
    """A release signed with a throwaway key, laid out like Aurora's."""
    assert shutil.which("gpg"), "the installer tests need gpg"
    work = tmp_path_factory.mktemp("release")
    # gpg-agent sockets have a path limit that pytest's directories exceed.
    home = tempfile.mkdtemp(prefix="g", dir="/tmp")
    try:
        gpg(home, "--quick-gen-key", "trial@example.invalid", "ed25519", "sign", "never")
        fingerprint = re.search(r"^fpr:+([0-9A-F]{40}):", gpg(home, "--with-colons", "--list-keys"), re.M).group(1)
        (work / "key").write_text(gpg(home, "--armor", "--export"))
        for name, layout in (("good", "45/testing/aarch64/repodata"), ("moved", "45/other")):
            tree = work / name
            (tree / layout).mkdir(parents=True)
            (tree / layout / "repomd.xml").write_text("<repomd/>")
            subprocess.run(["tar", "-C", str(tree), "-czf", str(work / f"{name}.tar.gz"), "45"], check=True)
            gpg(home, "--armor", "--detach-sign", "-o", str(work / f"{name}.asc"), str(work / f"{name}.tar.gz"))
    finally:
        subprocess.run(["gpgconf", "--homedir", home, "--kill", "all"], check=False)
        shutil.rmtree(home, ignore_errors=True)
    return work, fingerprint


def installer(tmp_path, release, *, archive="good", signature="good", pin_key=True, pin_sum=True, removes="",
              install_status=0, plugins=(), installed=(), os_id="fedora", version=None):
    work, fingerprint = release
    overlay = Overlay(tmp_path, os_id, version or ("45" if os_id == "fedora" else "11"))
    path = overlay.scripts / "asahi/install-aurora-stack.sh"
    text = path.read_text()
    pins = {}
    if pin_key:
        pins["KEY_FINGERPRINT"] = fingerprint
    if pin_sum:
        pins["ARCHIVE_SHA256"] = hashlib.sha256((work / f"{archive}.tar.gz").read_bytes()).hexdigest()
    for name, value in pins.items():
        text, count = re.subn(rf"^{name}=\S+$", f"{name}={value}", text, flags=re.M)
        assert count == 1, f"{name} is not a single pin"
    path.write_text(text)
    plugin_dir = overlay.root / "etc/kernel/install.d"
    for name in plugins:
        plugin_dir.mkdir(parents=True, exist_ok=True)
        (plugin_dir / name).write_text("the image's own\n")
    stub(overlay.bin, "curl", f"""
while (($#)); do case "$1" in -o) out="$2"; shift ;; http*) url="$1" ;; esac; shift; done
case "$url" in
    *.asc) cp "{work}/{signature}.asc" "$out" ;;
    *.tar.gz) cp "{work}/{archive}.tar.gz" "$out" ;;
    *RPM-GPG-KEY*) cp "{work}/key" "$out" ;;
    *) exit 22 ;;
esac""")
    kernel = overlay.root / "usr/lib/modules" / KVER
    (overlay.root / "installed").write_text("gnome-shell\nkernel-core\nmesa-dri-drivers\n")
    stub(overlay.bin, "rpm", f"""
case "$1 $2" in
    "-q kernel-core") [ ! -e "{overlay.root}/removed" ] ;;
    "-q pipewire-plugin-libcamera") ;;
    "-ql kernel-aurora-core") echo "/usr/lib/modules/{KVER}"; echo "/usr/lib/modules/{KVER}/vmlinuz" ;;
    "-qa --qf") if [ "$#" = 4 ]; then printf '%s\\n' {" ".join(installed)}; else cat "{overlay.root}/installed"; fi ;;
    *) exit 1 ;;
esac""")
    stub(overlay.bin, "dnf", f"""
echo "dnf $*" >>"{overlay.log}"
case "$*" in
    *remove*) touch "{overlay.root}/removed" ;;
    *install*)
        for plugin in "{overlay.root}"/etc/kernel/install.d/*; do
            echo "${{plugin##*/}} $(readlink "$plugin")"
        done >"{tmp_path}/plugins"
        [ {install_status} = 0 ] || exit {install_status}
        [ ! -e "{overlay.root}/boot/dtb" ] || {{ echo "/boot/dtb is not a symlink" >&2; exit 1; }}
        cat "{overlay.root}"/etc/yum.repos.d/*.repo >"{tmp_path}/used.repo"
        source <(sed -n 's/^baseurl=file:/repo=/p' "{tmp_path}/used.repo")
        [ -f "$repo/repodata/repomd.xml" ] || exit 1
        mkdir -p "{kernel}"; touch -d 2000-01-01 "{kernel}"
        mkdir -p "{overlay.root}/var/lib/update-aura"; touch "{overlay.root}/var/lib/update-aura/repair-pending"
        for gone in kernel-core mesa-dri-drivers {removes}; do sed -i "/^$gone\$/d" "{overlay.root}/installed"; done ;;
esac""")
    return overlay, overlay.run("asahi/install-aurora-stack.sh"), tmp_path / "used.repo"


def test_the_installer_uses_one_signed_local_snapshot_and_leaves_no_repository(tmp_path, release):
    overlay, result, used = installer(tmp_path, release)
    assert result.returncode == 0, result.stderr
    repo = dict(line.split("=", 1) for line in used.read_text().splitlines() if "=" in line)
    assert repo["baseurl"].startswith("file://")
    assert repo["gpgcheck"] == "1" and repo["repo_gpgcheck"] == "1"
    allowed = set(repo["includepkgs"].split(","))
    for fork in ("mutter", "gnome-shell", "NetworkManager", "bluez", "aurora-repos", "aurora-release"):
        assert fork not in allowed
    assert not any("*" in name for name in allowed)
    installs = [call for call in overlay.calls if " install " in call]
    assert len(installs) == 1 and "--allowerasing" in installs[0]
    # After the packages, so that update-aura is there to be pointed at ostree.
    assert overlay.calls.index("aurora-bootbin") > overlay.calls.index(installs[0])
    requested = set(installs[0].split())
    assert {"kernel-aurora", "mesa-aurora-dri-drivers", "mesa-aurora-vulkan-drivers",
            "aura", "uboot-aurora", "update-aura"} <= requested
    assert list((overlay.root / "etc/yum.repos.d").iterdir()) == []
    assert list((overlay.root / "tmp").iterdir()) == []
    # A fresh install must not run update-aura's repair on an ostree system.
    assert not (overlay.root / "var/lib/update-aura/repair-pending").exists()
    # asahi.sh takes the newest module directory; rpm restores the build date.
    assert (overlay.root / "usr/lib/modules" / KVER).stat().st_mtime > 1_500_000_000


@pytest.mark.parametrize(("os_id", "version", "removed"),
                         [("eln", "11", True), ("fedora", "46", True), ("fedora", "45", False)])
def test_libcamera_plugin_that_aurora_cannot_replace_is_removed_openly(tmp_path, release, os_id, version, removed):
    """Aurora's plugin links Fedora 45's libcamera, which ELN and rawhide do not have."""
    overlay, result, _ = installer(tmp_path, release, os_id=os_id, version=version)
    assert result.returncode == 0, result.stderr
    removal = "dnf -y remove --noautoremove pipewire-plugin-libcamera"
    assert (removal in overlay.calls) is removed
    if removed:
        install = next(call for call in overlay.calls if " install " in call)
        assert overlay.calls.index(removal) < overlay.calls.index(install)
        assert "libcamera camera support" in result.stderr


def test_installed_pipewire_subpackages_may_follow_pipewire_libs(tmp_path, release):
    """A desktop's subpackages require pipewire-libs at their exact version-release."""
    installed = ("pipewire-pulseaudio", "pipewire-gstreamer")
    _, result, used = installer(tmp_path, release, installed=installed)
    assert result.returncode == 0, result.stderr
    repo = dict(line.split("=", 1) for line in used.read_text().splitlines() if "=" in line)
    allowed = set(repo["includepkgs"].split(","))
    assert set(installed) <= allowed
    assert "pipewire-alsa" not in allowed and "" not in allowed


@pytest.mark.parametrize(("change", "message"), [
    ({"pin_key": False}, "fingerprint"),
    ({"pin_sum": False}, "sha256"),
    ({"signature": "moved"}, "signature"),
    ({"archive": "moved", "signature": "moved"}, "repomd.xml"),
])
def test_an_unverified_or_reshaped_snapshot_is_rejected(tmp_path, release, change, message):
    overlay, result, _ = installer(tmp_path, release, **change)
    assert result.returncode != 0
    errors = [line for line in result.stderr.splitlines() if line.startswith("ERROR:")]
    assert errors and message in errors[0]
    assert overlay.calls == []


def test_the_installer_fails_when_the_swap_removes_a_desktop_package(tmp_path, release):
    _, result, _ = installer(tmp_path, release, removes="gnome-shell")
    assert result.returncode != 0
    errors = [line for line in result.stderr.splitlines() if line.startswith("ERROR:")]
    assert errors == ["ERROR: the Aurora transaction removed: gnome-shell"]


@pytest.mark.parametrize("install_status", [0, 1])
def test_the_initramfs_plugins_are_masked_for_the_install_only(tmp_path, release, install_status):
    """rpm-ostree's plugin runs dracut in %posttrans, which fails on a tmpfs /boot."""
    overlay, result, _ = installer(tmp_path, release, install_status=install_status)
    assert (result.returncode == 0) is (install_status == 0), result.stderr
    during = (tmp_path / "plugins").read_text().splitlines()
    assert during == [f"{plugin} /dev/null" for plugin in PLUGINS]
    assert list((overlay.root / "etc/kernel/install.d").iterdir()) == []


def test_a_kernel_install_entry_of_the_image_stays(tmp_path, release):
    overlay, result, _ = installer(tmp_path, release, plugins=PLUGINS[:1])
    assert result.returncode == 0, result.stderr
    left = list((overlay.root / "etc/kernel/install.d").iterdir())
    assert [path.name for path in left] == [PLUGINS[0]]
    assert left[0].read_text() == "the image's own\n"


# ── The trial image ─────────────────────────────────────────────────────────

def packages_before_the_overlay(tmp_path, stack: str | None) -> set[str]:
    """Run the Containerfile's plain RUN steps with a stub dnf."""
    log = tmp_path / "dnf.log"
    stub(tmp_path, "dnf", f'printf "%s\\n" "$@" >>"{log}"')
    env = {k: v for k, v in os.environ.items() if k != "ASAHI_STACK"}
    env["PATH"] = f"{tmp_path}:{env['PATH']}"
    if stack is not None:
        env["ASAHI_STACK"] = stack
    lines = CONTAINERFILE.read_text().replace("\\\n", " ").splitlines()
    for line in lines:
        if line.startswith("RUN "):
            if "overlay/asahi.sh" in line:
                break
            subprocess.run(["sh", "-c", line.removeprefix("RUN ")], env=env, check=True, timeout=60)
    else:
        pytest.fail("the trial image does not run the overlay")
    return set(log.read_text().split())


@pytest.mark.parametrize("stack", [None, "", "asahi"])
def test_the_asahi_trial_image_has_what_the_metapackage_conditions_on(tmp_path, stack):
    """asahi-platform-metapackage pulls audio `if pipewire`, Mesa `if mesa-dri-drivers`."""
    assert {"pipewire", "mesa-dri-drivers"} <= packages_before_the_overlay(tmp_path, stack)


def test_the_aurora_trial_image_preinstalls_no_package_that_aurora_replaces(tmp_path):
    packages = packages_before_the_overlay(tmp_path, "aurora")
    assert not [name for name in packages if name.startswith(("pipewire", "mesa"))]


# ── The verifier profile ────────────────────────────────────────────────────

MODULES = """aurora appledrm nvme-apple hci_bcm4377 brcmfmac apple-isp spi-hid-apple
apple-admac apple-soc-cpufreq dockchannel-hid""".split()
FILES = """usr/lib/aurora-boot/aura.bin usr/lib/aurora-boot/u-boot-nodtb.bin usr/bin/update-aura
usr/lib/kernel/install.d/15-update-aura.install usr/lib/systemd/system/aurora-stage2-commit.service
usr/lib64/dri/aurora_dri.so usr/lib64/libvulkan_aurora.so usr/share/vulkan/icd.d/aurora_icd.aarch64.json
usr/libexec/speakerguardd-v2/speakerguardd usr/lib/systemd/system/speakerguardd-v2.service
usr/bin/tiny-dfr usr/lib/systemd/system/tiny-dfr.service
usr/libexec/tunaos/aurora-bootbin/aurora_bootbin.py usr/libexec/tunaos/aurora-bootbin/refresh
usr/lib/systemd/system/aurora-stage2-commit.service.d/50-tunaos-bootbin.conf
etc/sysconfig/update-aura""".split()
INITRAMFS_FIRMWARE = ("usr/share/aurora-vendor-firmware/functions.sh",
                      "var/lib/dracut/hooks/pre-udev/10-load-aurora-firmware.sh")
WANTS = "etc/systemd/system/multi-user.target.wants/aurora-stage2-commit.service"


class Image:
    def __init__(self, tmp: Path):
        self.mount = tmp / "image"
        self.kernel = f"usr/lib/modules/{KVER}"
        self.write("etc/os-release", 'ID=fedora\nVERSION_ID="45"\n')
        self.write(f"{self.kernel}/vmlinuz")
        self.write(f"{self.kernel}/initramfs.img")
        self.write(f"{self.kernel}/config", "CONFIG_ARM64_16K_PAGES=y\n")
        self.write(f"{self.kernel}/modules.dep", "".join(f"kernel/{m}.ko:\n" for m in MODULES))
        self.write(f"{self.kernel}/modules.builtin", "kernel/a/apple-dart.ko\nkernel/a/macsmc.ko\n")
        for name in ["t8103-j313", *(f"m{i}" for i in range(50))]:
            self.write(f"{self.kernel}/dtb/apple/{name}.dtb")
        for name in FILES:
            self.write(name)
        self.write("etc/sysconfig/update-aura", "PATH=/usr/libexec/tunaos/aurora-bootbin:$PATH\n")
        self.write(WANTS)
        for name in ("99aurora-firmware", "91kernel-modules-aurora"):
            (self.mount / "usr/lib/dracut/modules.d" / name).mkdir(parents=True)
        (self.mount / "usr/share/alsa/ucm2/conf.d/macaudio").mkdir(parents=True)
        self.write("usr/lib/dracut/dracut.conf.d/a.conf", 'add_dracutmodules+=" aurora-firmware "\n')
        for i in range(5):
            self.write(f"usr/share/asahi-audio/p{i}")
        self.bin = tmp / "bin"
        self.bin.mkdir()
        stub(self.bin, "podman", f"""
case "$1" in
    create) echo fixture ;;
    unshare) shift; exec "$@" ;;
    mount) echo "{self.mount}" ;;
    umount|rm) ;;
    pull) echo pulled >"{tmp}/pulled" ;;
    *) exit 99 ;;
esac""")
        self.initramfs(*INITRAMFS_FIRMWARE)

    def initramfs(self, *files: str) -> None:
        """Stub lsinitrd: its header and the module paths carry the kernel version."""
        listing = [f"Image: {self.mount}/{self.kernel}/initramfs.img: 30M", *(f"-rw-r--r--   1 root     root            0 Jan  1  1970 {name}"
                    for name in (f"{self.kernel}/modules.dep", *files))]
        stub(self.bin, "lsinitrd", "".join(f"echo '{line}'\n" for line in listing))

    def write(self, name: str, text: str = "") -> None:
        path = self.mount / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def verify(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["bash", str(VERIFIER), "fixture", *args], capture_output=True, text=True,
                              env={**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}"},
                              check=False, timeout=60)


def failures(result: subprocess.CompletedProcess[str]) -> list[str]:
    return [line for line in result.stdout.splitlines() if line.startswith("  FAIL")]


def test_the_aurora_profile_accepts_the_packaged_layout_and_warns_on_unmapped_checks(tmp_path):
    result = Image(tmp_path).verify("--no-pull", "--profile", "aurora")
    assert result.returncode == 0, result.stdout + result.stderr
    warnings = [line for line in result.stdout.splitlines() if line.startswith("  warn")]
    for unmapped in ("asahi-fwextract", "asahi-fwupdate", "asahi-diagnose"):
        assert any(unmapped in line for line in warnings), unmapped


@pytest.mark.parametrize("missing", [
    *FILES, WANTS, f"usr/lib/modules/{KVER}/config", f"usr/lib/modules/{KVER}/modules.builtin",
    f"usr/lib/modules/{KVER}/dtb/apple/t8103-j313.dtb",
])
def test_the_aurora_profile_fails_when_a_required_file_is_missing(tmp_path, missing):
    image = Image(tmp_path)
    (image.mount / missing).unlink()
    result = image.verify("--no-pull", "--profile=aurora")
    assert result.returncode != 0
    assert failures(result)


@pytest.mark.parametrize("present", [(), INITRAMFS_FIRMWARE[:1], INITRAMFS_FIRMWARE[1:]])
def test_the_aurora_profile_needs_the_firmware_loader_in_the_initramfs(tmp_path, present):
    image = Image(tmp_path)
    image.initramfs(*present)
    result = image.verify("--no-pull", "--profile", "aurora")
    assert result.returncode != 0
    assert len(failures(result)) == 1 and "initramfs" in failures(result)[0]


@pytest.mark.parametrize("present", [True, False])
def test_the_aurora_profile_reads_the_initramfs_with_the_images_own_lsinitrd(tmp_path, present):
    """The runner's older lsinitrd cannot list what a newer dracut wrote."""
    image = Image(tmp_path)
    image.initramfs()  # the runner's lsinitrd sees neither firmware file
    listing = "".join(f"echo '-rw-r--r-- 1 root root 0 Jan 1 1970 {name}'\n"
                      for name in (INITRAMFS_FIRMWARE if present else ("usr/bin/true",)))
    stub(image.bin, "image-lsinitrd", listing)
    podman = image.bin / "podman"
    podman.write_text(podman.read_text().replace("    pull)", '    run) image-lsinitrd ;;\n    pull)'))
    result = image.verify("--no-pull", "--profile", "aurora")
    assert (result.returncode == 0) is present, result.stdout + result.stderr


@pytest.mark.parametrize("conf", [
    '# add_dracutmodules+=" aurora-firmware "\n',
    "# see aurora-firmware\n",
    'add_dracutmodules+=" aurora-firmware-refresh "\n',
])
def test_the_aurora_profile_needs_dracut_to_add_the_firmware_module(tmp_path, conf):
    image = Image(tmp_path)
    image.write("usr/lib/dracut/dracut.conf.d/a.conf", conf)
    result = image.verify("--no-pull", "--profile", "aurora")
    assert len(failures(result)) == 1 and "dracut.conf.d" in failures(result)[0]


def test_the_aurora_profile_needs_aurora_ko(tmp_path):
    image = Image(tmp_path)
    image.write(f"{image.kernel}/modules.dep", "".join(f"kernel/{m}.ko:\n" for m in ["asahi", *MODULES[1:]]))
    result = image.verify("--no-pull", "--profile", "aurora")
    assert len(failures(result)) == 1 and "aurora.ko" in failures(result)[0]


def test_the_aurora_profile_rejects_a_second_boot_bin_owner(tmp_path):
    image = Image(tmp_path)
    image.write("usr/lib/systemd/system/asahi-bootbin-sync.service")
    result = image.verify("--no-pull", "--profile", "aurora")
    assert len(failures(result)) == 1 and "boot.bin" in failures(result)[0]


def test_the_aurora_profile_rejects_a_repository_left_in_the_image(tmp_path):
    image = Image(tmp_path)
    image.write("etc/yum.repos.d/x.repo", "[x]\nbaseurl=https://aurorasilicon.org/fedora-aurora/45/\n")
    assert len(failures(image.verify("--no-pull", "--profile", "aurora"))) == 1


def test_the_default_profile_rejects_an_aurora_image(tmp_path):
    image = Image(tmp_path)
    default, explicit = image.verify("--no-pull"), image.verify("--profile", "asahi", "--no-pull")
    assert default.returncode != 0
    assert default.stdout == explicit.stdout
    for name in ("asahi.ko", "apple-dart.ko", "macsmc.ko", "asahi-fwextract", "speakersafetyd"):
        assert any(name in line for line in failures(default)), name


def test_existing_callers_still_pull_unless_told_not_to(tmp_path):
    Image(tmp_path).verify()
    assert (tmp_path / "pulled").exists()


@pytest.mark.parametrize("args", [("--profile", "fedora"), ("--profile=",), ("--profile",), ("--nopull",)])
def test_an_unknown_profile_or_option_is_rejected_before_podman_runs(tmp_path, args):
    result = Image(tmp_path).verify(*args)
    assert result.returncode == 2
    assert result.stdout == ""
    assert not (tmp_path / "pulled").exists()


# ── The recipe build ────────────────────────────────────────────────────────

INNER = ROOT / "scripts/build-image-inner.sh"


def inner_block(start: str) -> str:
    match = re.search(rf"^{re.escape(start)}.*?^fi\n", INNER.read_text(), re.M | re.S)
    assert match, f"build-image-inner.sh has no block starting with {start!r}"
    return match.group(0)


def run_block(block: str, result: str, **env: str) -> str:
    return subprocess.run(["bash", "-euo", "pipefail", "-c", f"{block}{result}"], check=True,
                          env={"PATH": os.environ["PATH"], **env}, capture_output=True, text=True).stdout


def test_the_overlay_containerfile_defaults_to_the_asahi_stack():
    text = (ROOT / "Containerfile.overlay").read_text()
    stage = text.split("FROM ${BASE_IMAGE} AS overlay-base", 1)[1].split("\nFROM ", 1)[0]
    # An ARG of the stage is in the environment of its RUN steps.
    assert stage.index('ARG ASAHI_STACK="asahi"') < stage.index("/build_scripts/overlay/asahi.sh")


@pytest.mark.parametrize(("env", "passed"), [
    ({}, []),
    ({"OVERLAY_TYPE": "asahi"}, []),
    ({"OVERLAY_TYPE": "asahi", "ASAHI_STACK": "aurora"}, ["--build-arg", "ASAHI_STACK=aurora"]),
    ({"OVERLAY_TYPE": "hwe", "ASAHI_STACK": "aurora"}, []),
    ({"ASAHI_STACK": "aurora"}, []),
])
def test_the_build_engine_passes_the_stack_to_the_asahi_overlay_only(env, passed):
    block = inner_block('if [[ "${OVERLAY_TYPE:-}" == "asahi"')
    out = run_block(f"BUILD_ARGS=()\n{block}", 'printf "%s\\n" "${BUILD_ARGS[@]}"', **env)
    assert out.split() == passed


@pytest.mark.parametrize(("is_ci", "base", "flag"), [
    ("1", "localhost/bonito:gnome", "--pull=missing"),
    ("1", "quay.io/fedora/fedora-bootc:45", "--pull-always"),
    ("0", "localhost/bonito:gnome", "--pull=newer"),
])
def test_buildah_does_not_pull_a_local_parent(tmp_path, is_ci, base, flag):
    stub(tmp_path, "buildah", "exit 0")
    block = inner_block('BUILDER="podman"')
    out = run_block(block, 'echo "$PULL_FLAG"', IS_CI=is_ci, BASE_IMAGE=base,
                    PATH=f"{tmp_path}:{os.environ['PATH']}")
    assert out.strip() == flag


def test_the_verifier_runs_as_root_without_podman_unshare(tmp_path):
    """The CI recipe build is rootful, and `podman unshare` refuses root."""
    image = Image(tmp_path)
    stub(image.bin, "id", "echo 0")
    podman = image.bin / "podman"
    podman.write_text(podman.read_text().replace('unshare) shift; exec "$@" ;;', "unshare) exit 125 ;;"))
    result = image.verify("--no-pull", "--profile", "aurora")
    assert result.returncode == 0, result.stdout + result.stderr


# ── The trial workflow ──────────────────────────────────────────────────────

def test_the_trial_workflow_builds_aurora_and_can_publish_nothing():
    text = WORKFLOW.read_text()
    doc = yaml.safe_load(text)
    triggers = doc.get("on", doc.get(True))
    assert set(triggers) == {"workflow_dispatch", "pull_request"}
    for path in triggers["pull_request"]["paths"]:
        assert (ROOT / path).is_file(), path
    assert doc["permissions"] == {"contents": "read"}
    # The recipe job's base and stack come from these two files.
    assert {"Justfile", "tunaos.toml"} <= set(triggers["pull_request"]["paths"])
    assert set(doc["jobs"]) == {"trial", "recipe", "updater"}
    assert "continue-on-error" not in text
    assert all("permissions" not in job for job in doc["jobs"].values())
    assert doc["jobs"]["trial"]["strategy"]["fail-fast"] is False
    assert sorted(doc["jobs"]["trial"]["strategy"]["matrix"]["stack"]) == ["aurora"]
    commands = "\n".join(step.get("run", "") for job in (doc["jobs"]["trial"], doc["jobs"]["recipe"]) for step in job["steps"])
    assert not re.search(r"\b(login|push|skopeo)\b", commands)
    assert "secrets." not in text


def test_a_change_to_any_script_the_trial_runs_starts_the_workflow():
    doc = yaml.safe_load(WORKFLOW.read_text())
    paths = set(doc.get("on", doc.get(True))["pull_request"]["paths"])
    # Follow `$(dirname "$0")/...` calls from the overlay that the image runs.
    queue, seen = [ROOT / "build_scripts/overlay/asahi.sh"], set()
    while queue:
        script = queue.pop()
        seen.add(script.relative_to(ROOT).as_posix())
        for name in re.findall(r'\$\(dirname "\$0"\)/([\w./-]+\.sh)', script.read_text()):
            queue.append((script.parent / name).resolve())
    assert {"build_scripts/asahi/use-systemd-boot.sh",
            "build_scripts/asahi/install-bootbin-sync.sh",
            "build_scripts/asahi/install-aurora-stack.sh"} <= seen
    assert seen <= paths, seen - paths


# ── The bonito recipe ───────────────────────────────────────────────────────


def test_every_arm64_bonito_desktop_has_an_apple_flavor_on_fedora_45():
    config = tomllib.loads((ROOT / "tunaos.toml").read_text())
    own = {(variant_id, flavor["id"]): (flavor["base_image"], flavor["asahi_stack"])
           for variant_id, variant in config["variants"].items()
           for flavor in variant["flavors"] if "asahi_stack" in flavor}
    assert own == {("bonito", f"{desktop}-asahi"): ("quay.io/fedora/fedora-bootc:45", "aurora")
                   for desktop in BONITO_APPLE_DESKTOPS}
    assert config["variants"]["bonito"]["base_image"] == "quay.io/fedora/fedora-bootc:44"
    # A desktop that ships for arm64 and gets no Apple flavor is a gap.
    flavors = {flavor["id"]: flavor for flavor in config["variants"]["bonito"]["flavors"]}
    arm64 = {desktop for desktop in ("gnome", "cosmic", "kde", "niri", "xfce", "pantheon")
             if desktop in flavors
             and "linux/arm64" in flavors[desktop].get("platforms", ["linux/arm64"])}
    assert arm64 == set(BONITO_APPLE_DESKTOPS)


def test_the_trial_workflow_builds_every_bonito_apple_desktop():
    jobs = yaml.safe_load(WORKFLOW.read_text())["jobs"]
    # A step that names one leg's image fails every other leg, which has not built it.
    assert not [step["name"] for step in jobs["recipe"]["steps"]
                if re.search(r"localhost/bonito:\w+-asahi", step.get("run", ""))]
    assert jobs["recipe"]["strategy"]["matrix"]["desktop"] == list(BONITO_APPLE_DESKTOPS)
    assert jobs["recipe"]["strategy"]["fail-fast"] is False


@pytest.mark.parametrize(("ref", "profile"), [
    ("ghcr.io/tuna-os/bonito:gnome-asahi", "aurora"),
    ("ghcr.io/tuna-os/bonito@sha256:0123", "aurora"),
    ("ghcr.io/tuna-os/bonito:kde-asahi", "aurora"),
    ("ghcr.io/tuna-os/fedora:gnome-asahi-candidate", "aurora"),
    ("ghcr.io/tuna-os/grouper:gnome-asahi", "aurora"),
])
def test_the_published_image_is_verified_with_its_stack_profile(ref, profile):
    result = subprocess.run([str(ROOT / "scripts/asahi-profile.sh"), ref],
                            capture_output=True, text=True, check=True)
    assert result.stdout.strip() == profile


@pytest.mark.parametrize(("image", "profile"), [
    ("ghcr.io/tuna-os/bonito:gnome-asahi-candidate", "aurora"),
    ("ghcr.io/tuna-os/bonito@sha256:0123", "aurora"),
    ("ghcr.io/tuna-os/fedora@sha256:0123", "aurora"),
    ("ghcr.io/tuna-os/grouper@sha256:0123", "aurora"),
])
def test_the_verify_workflow_passes_the_stack_profile_for_tags_and_digests(tmp_path, image, profile):
    """The publish gate passes a digest ref, which has no flavor tag to read."""
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    for name in ("asahi-profile.sh", "lib"):
        (scripts / name).symlink_to(ROOT / "scripts" / name)
    seen = tmp_path / "args"
    stub(scripts, "verify-asahi-image.sh", f'echo "$@" >"{seen}"')
    doc = yaml.safe_load((ROOT / ".github/workflows/verify-asahi-one.yml").read_text())
    step = next(s for s in doc["jobs"]["verify"]["steps"] if s.get("id") == "verify")
    result = subprocess.run(["bash", "-eo", "pipefail", "-c", step["run"]], cwd=tmp_path,
                            env={**os.environ, "IMAGE": image,
                                 "GITHUB_STEP_SUMMARY": str(tmp_path / "summary")},
                            capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    assert f"{image} " in seen.read_text() and f"--profile {profile}" in seen.read_text()


def build_recipe(tmp_path: Path, flavor: str, chain: str = "", stack: str = "") -> list[str]:
    """Run the real `just build`, with its nested build and image step recorded."""
    log = tmp_path / "just.log"
    recorder = tmp_path / "just"
    stub(tmp_path, "just", f'printf "%s|" "$@" "SKIP_RECHUNK=${{SKIP_RECHUNK:-}}" '
                           f'"ASAHI_STACK=${{ASAHI_STACK:-}}" >>"{log}"; echo >>"{log}"')
    stub(tmp_path, "podman", "exit 0")
    env = {k: v for k, v in os.environ.items() if k not in ("ASAHI_STACK", "SKIP_RECHUNK")}
    env["PATH"] = f"{tmp_path}:{env['PATH']}"
    if stack:
        env["ASAHI_STACK"] = stack
    result = subprocess.run(
        [shutil.which("just"), "--set", "just", str(recorder), "build", "bonito", flavor,
         "linux/arm64", "1", "latest", chain],
        cwd=ROOT, env=env, capture_output=True, text=True, check=False, timeout=120)
    assert result.returncode == 0, result.stderr
    return log.read_text().splitlines()


def test_just_keeps_a_callers_stack_for_a_flavor_without_one(tmp_path):
    """aurora-trial-families.yml builds marlin and wahoo with ASAHI_STACK=aurora."""
    (image,) = build_recipe(tmp_path, "gnome-asahi", chain="localhost/bonito:gnome", stack="aurora")
    assert "ASAHI_STACK=aurora|" in image
    log = tmp_path / "just.log"
    log.unlink()
    (image,) = build_recipe(tmp_path, "gnome", chain="localhost/bonito:base", stack="aurora")
    assert "ASAHI_STACK=aurora|" in image


@pytest.mark.parametrize("desktop", BONITO_APPLE_DESKTOPS)
def test_just_builds_the_fedora_45_parent_and_chains_the_overlay_on_it(tmp_path, desktop):
    parent, image = build_recipe(tmp_path, f"{desktop}-asahi")
    assert parent.startswith(f"build|bonito|{desktop}|linux/arm64|1|{desktop}-for-{desktop}-asahi|"
                             "quay.io/fedora/fedora-bootc:45|")
    assert "SKIP_RECHUNK=1|ASAHI_STACK=|" in parent
    assert image.startswith(f"_build|bonito:{desktop}-asahi|bonito|Containerfile.overlay|"
                            f"localhost/bonito:{desktop}-for-{desktop}-asahi|")
    assert "ASAHI_STACK=aurora|" in image
