"""ADR 0020: Aurora Silicon on grouper (Ubuntu), the apt path of ENABLE_ASAHI=1.

The installer writes to absolute system paths, so each test runs a copy whose
system paths point into a scratch root. apt-get and curl are stubs; gpg, gpgv,
tar and the installer itself are real.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import tomllib
import sys
import tempfile
from pathlib import Path

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from test_aurora_trial import Image, failures, gpg, stub  # noqa: E402

INSTALLER = ROOT / "build_scripts/asahi/install-aurora-apt.sh"
WORKFLOW = ROOT / ".github/workflows/aurora-grouper.yml"
KVER = "7.3.0-11-aurora"


# ── The installer ───────────────────────────────────────────────────────────

def test_the_installer_is_executable():
    # ubuntu-kernel.sh runs it by path: without the bit the build stops with
    # "Permission denied" (run 51595392775).
    assert os.access(INSTALLER, os.X_OK)


def test_the_vendored_key_is_the_pinned_one():
    text = INSTALLER.read_text()
    pin = re.search(r"^KEY_FINGERPRINT=([0-9A-F]{40})$", text, re.M).group(1)
    listing = subprocess.run(["gpg", "--batch", "--with-colons", "--show-keys",
                              str(INSTALLER.parent / "aurora-apt-archive.asc")],
                             capture_output=True, text=True, check=True).stdout
    keys = re.findall(r"^pub:.*\nfpr:+([0-9A-F]{40}):", listing, re.M)
    assert keys == [pin]


@pytest.fixture(scope="module")
def release(tmp_path_factory):
    """Repository archives signed with a throwaway key, laid out like Aurora's."""
    work = tmp_path_factory.mktemp("apt-release")
    # gpg-agent sockets have a path limit that pytest's directories exceed.
    home = tempfile.mkdtemp(prefix="g", dir="/tmp")
    try:
        gpg(home, "--quick-gen-key", "trial@example.invalid", "ed25519", "sign", "never")
        fingerprint = re.search(r"^fpr:+([0-9A-F]{40}):", gpg(home, "--with-colons", "--list-keys"), re.M).group(1)
        (work / "key.asc").write_text(gpg(home, "--armor", "--export"))
        for name, origin in (("good", "Aurora Silicon"), ("other", "Somebody"), ("forged", "Aurora Silicon")):
            dists = work / name / "dists/aurora"
            dists.mkdir(parents=True)
            (dists / "Release").write_text(f"Origin: {origin}\n")
            gpg(home, "--clearsign", "-o", str(dists / "InRelease"), str(dists / "Release"))
            if name == "forged":
                signed = (dists / "InRelease").read_text()
                (dists / "InRelease").write_text(signed.replace("Origin: Aurora", "Origin:  Aurora"))
            subprocess.run(["tar", "-C", str(work / name), "-cf", str(work / f"{name}.tar"), "."], check=True)
    finally:
        subprocess.run(["gpgconf", "--homedir", home, "--kill", "all"], check=False)
        shutil.rmtree(home, ignore_errors=True)
    return work, fingerprint


def install(tmp_path, release, *, archive="good", pin_key=True, pin_sum=True):
    work, fingerprint = release
    root, bindir, scripts = tmp_path / "root", tmp_path / "bin", tmp_path / "asahi"
    for directory in (root / "etc/apt/sources.list.d", root / "etc/apt/preferences.d", root / "tmp", bindir, scripts):
        directory.mkdir(parents=True)
    log = tmp_path / "calls.log"
    log.write_text("")
    text = INSTALLER.read_text().replace("=/etc/apt/", f"={root}/etc/apt/")
    pins = {}
    if pin_key:
        pins["KEY_FINGERPRINT"] = fingerprint
    if pin_sum:
        pins["ARCHIVE_SHA256"] = hashlib.sha256((work / f"{archive}.tar").read_bytes()).hexdigest()
    for name, value in pins.items():
        text, count = re.subn(rf"^{name}=\S+$", f"{name}={value}", text, flags=re.M)
        assert count == 1, f"{name} is not a single pin"
    (scripts / INSTALLER.name).write_text(text)
    shutil.copy(work / "key.asc", scripts / "aurora-apt-archive.asc")
    stub(scripts, "install-aurora-bootbin.sh", f'echo "install-aurora-bootbin" >>"{log}"')
    stub(bindir, "curl", f'while (($#)); do [ "$1" = -o ] && cp "{work}/{archive}.tar" "$2"; shift; done')
    stub(bindir, "apt-get", f"""
echo "apt-get $*" >>"{log}"
case "$*" in
    *install*)
        cp "{root}/etc/apt/sources.list.d/aurora-snapshot.list" "{tmp_path}/used.list"
        cp "{root}/etc/apt/preferences.d/aurora-snapshot.pref" "{tmp_path}/used.pref"
        echo "$AURORA_DEVICE_TREE_COMPATIBLE" >"{tmp_path}/device-tree" ;;
esac""")
    result = subprocess.run(["bash", str(scripts / INSTALLER.name)], capture_output=True, text=True, check=False,
                            timeout=60, env={**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}",
                                             "TMPDIR": str(root / "tmp")})
    return result, root, log.read_text().splitlines()


def test_the_installer_uses_one_signed_local_snapshot_and_leaves_nothing(tmp_path, release):
    result, root, calls = install(tmp_path, release)
    assert result.returncode == 0, result.stderr
    source = (tmp_path / "used.list").read_text()
    assert "file://" in source and "signed-by=" in source and "trusted=yes" not in source
    blocked, allowed = (tmp_path / "used.pref").read_text().strip().split("\n\n")
    assert "Package: *\n" in blocked and "Pin-Priority: -1" in blocked
    names = set(allowed.splitlines()[0].removeprefix("Package: ").split())
    assert not names & {"mutter", "network-manager", "bluez", "gnome-control-center", "aurora-boot", "*"}
    installs = [call for call in calls if " install " in call]
    assert len(installs) == 1
    # The boot.bin front goes in once, after the package that it wraps.
    assert calls.count("install-aurora-bootbin") == 1
    assert calls.index("install-aurora-bootbin") > calls.index(installs[0])
    assert {"linux-image-aurora", "aura", "uboot-aurora", "update-aura", "mesa-libgallium",
            "mesa-vulkan-drivers", "libgl1-mesa-dri", "cpio"} <= set(installs[0].split())
    # A build on a Mac must not find that Mac's device tree.
    assert not Path((tmp_path / "device-tree").read_text().strip()).exists()
    assert list((root / "etc/apt/sources.list.d").iterdir()) == []
    assert list((root / "etc/apt/preferences.d").iterdir()) == []
    assert list((root / "tmp").iterdir()) == []


@pytest.mark.parametrize(("change", "message"), [
    ({"pin_key": False}, "fingerprint"),
    ({"pin_sum": False}, "sha256"),
    ({"archive": "forged"}, "signature"),
    ({"archive": "other"}, "not from Aurora"),
])
def test_an_unverified_snapshot_is_rejected_before_apt(tmp_path, release, change, message):
    result, root, calls = install(tmp_path, release, **change)
    assert result.returncode != 0
    errors = [line for line in result.stderr.splitlines() if line.startswith("ERROR:")]
    assert errors and message in errors[0]
    assert calls == []
    assert list((root / "etc/apt/sources.list.d").iterdir()) == []


# ── The verifier profile on Ubuntu ──────────────────────────────────────────

APT_FILES = """etc/kernel/postinst.d/zz-aurora-update-aura usr/lib/aarch64-linux-gnu/dri/aurora_dri.so
usr/lib/aarch64-linux-gnu/libvulkan_aurora.so usr/share/vulkan/icd.d/aurora_icd.json""".split()
FEDORA_ONLY = """usr/lib/kernel/install.d/15-update-aura.install usr/lib64/dri/aurora_dri.so
usr/lib64/libvulkan_aurora.so usr/share/vulkan/icd.d/aurora_icd.aarch64.json""".split()


def ubuntu_image(tmp_path) -> Image:
    image = Image(tmp_path)
    image.write("etc/os-release", 'ID=ubuntu\nID_LIKE=debian\nVERSION_ID="26.04"\n')
    for name in FEDORA_ONLY:
        (image.mount / name).unlink()
    for name in APT_FILES:
        image.write(name)
    return image


def test_the_aurora_profile_accepts_the_ubuntu_layout(tmp_path):
    result = ubuntu_image(tmp_path).verify("--no-pull", "--profile", "aurora")
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("missing", APT_FILES)
def test_the_ubuntu_layout_requires_each_of_its_files(tmp_path, missing):
    image = ubuntu_image(tmp_path)
    (image.mount / missing).unlink()
    result = image.verify("--no-pull", "--profile", "aurora")
    assert len(failures(result)) == 1 and missing in failures(result)[0]


@pytest.mark.parametrize(("leftover", "content"), [
    # The source line that install-aurora-apt.sh writes names no Aurora host.
    ("etc/apt/sources.list.d/aurora-snapshot.list",
     "deb [arch=arm64 signed-by=/tmp/x/key.gpg check-valid-until=no] file:///tmp/x/repo aurora main\n"),
    ("etc/apt/preferences.d/aurora-snapshot.pref", "Pin: release o=Aurora Silicon\n"),
])
def test_the_aurora_profile_rejects_an_apt_source_left_in_the_image(tmp_path, leftover, content):
    image = ubuntu_image(tmp_path)
    image.write(leftover, content)
    assert len(failures(image.verify("--no-pull", "--profile", "aurora"))) == 1


# ── The workflows ───────────────────────────────────────────────────────────

def test_every_arm64_ubuntu_desktop_has_an_apple_flavor_that_pr_ci_builds():
    config = tomllib.loads((ROOT / "tunaos.toml").read_text())
    matrix = yaml.safe_load(WORKFLOW.read_text())["jobs"]["build"]["strategy"]["matrix"]
    for variant in ("grouper", "stingray"):
        flavors = {flavor["id"]: flavor for flavor in config["variants"][variant]["flavors"]}
        arm64 = {desktop for desktop in ("gnome", "cosmic", "kde", "niri", "xfce", "pantheon")
                 if desktop in flavors
                 and "linux/arm64" in flavors[desktop].get("platforms", ["linux/arm64"])}
        apple = {flavor_id.removesuffix("-asahi") for flavor_id, flavor in flavors.items()
                 if flavor_id.endswith("-asahi") and flavor["build_image"]}
        assert apple == arm64, variant
        assert variant in matrix["variant"]
        assert set(matrix["desktop"]) == arm64


@pytest.mark.parametrize("variant", ["grouper", "stingray"])
def test_an_ubuntu_apple_flavor_is_a_full_build_with_aurora(variant):
    result = subprocess.run([str(ROOT / "scripts/resolve-flavor.sh"), variant, "kde-asahi"],
                            capture_output=True, text=True, check=True)
    assert 'CONTAINERFILE="Containerfile.ubuntu"' in result.stdout
    assert 'ENABLE_ASAHI="1"' in result.stdout
    assert 'DESKTOP_FLAVOR="kde"' in result.stdout


def test_the_grouper_workflow_builds_the_image_and_can_publish_nothing():
    text = WORKFLOW.read_text()
    doc = yaml.safe_load(text)
    triggers = doc.get("on", doc.get(True))
    assert set(triggers) == {"workflow_dispatch", "pull_request"}
    for path in triggers["pull_request"]["paths"]:
        assert (ROOT / path).is_file(), path
    assert doc["permissions"] == {"contents": "read"}
    (job,) = doc["jobs"].values()
    assert "permissions" not in job and "continue-on-error" not in text
    commands = "\n".join(step.get("run", "") for step in job["steps"])
    assert 'build "$VARIANT" "${DESKTOP}-asahi" linux/arm64' in commands
    assert "--profile aurora" in commands
    assert not re.search(r"\b(login|push|skopeo)\b", commands)
    assert "secrets." not in text


@pytest.mark.parametrize(("image", "profile"), [
    ("ghcr.io/tuna-os/grouper:gnome-asahi", "aurora"),
    ("ghcr.io/tuna-os/grouper@sha256:" + "0" * 64, "aurora"),
    ("ghcr.io/tuna-os/stingray@sha256:" + "0" * 64, "aurora"),
    ("ghcr.io/tuna-os/bonito@sha256:" + "0" * 64, "aurora"),
    ("ghcr.io/tuna-os/fedora@sha256:" + "0" * 64, "aurora"),
    ("ghcr.io/tuna-os/yellowfin@sha256:" + "0" * 64, "asahi"),
    ("ghcr.io/tuna-os/bonito:gnome-asahi", "aurora"),
    ("ghcr.io/tuna-os/ubuntu:kde-asahi", "aurora"),
    ("ghcr.io/tuna-os/stingray:xfce-asahi-candidate", "aurora"),
    ("ghcr.io/tuna-os/yellowfin:gnome-asahi", "asahi"),
])
def test_the_nightly_sweep_grades_each_variant_with_its_stack(tmp_path, image, profile):
    doc = yaml.safe_load((ROOT / ".github/workflows/verify-asahi-one.yml").read_text())
    (job,) = doc["jobs"].values()
    command = next(step["run"] for step in job["steps"] if step.get("id") == "verify")
    (tmp_path / "scripts").mkdir()
    stub(tmp_path / "scripts", "verify-asahi-image.sh", 'echo "$@"')
    for name in ("asahi-profile.sh", "lib"):
        (tmp_path / "scripts" / name).symlink_to(ROOT / "scripts" / name)
    result = subprocess.run(["bash", "-c", command.replace("/tmp/verify.log", str(tmp_path / "log"))],
                            cwd=tmp_path, env={**os.environ, "IMAGE": image},
                            capture_output=True, text=True, check=True, timeout=60)
    assert result.stdout.split()[-3:] == [image, "--profile", profile]
