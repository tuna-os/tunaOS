"""The XFCE installer test-bundle override (tunaOS#6612).

The override builds a test ISO with an unpublished installer Flatpak. It is off
by default, and every failure with it on is fatal, on a dev ISO too: a silent
fallback would let a run of the shipped frontend pass as proof of the new one.
These tests run the shell blocks of the real scripts with stand-in commands.
"""

import hashlib
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CUSTOMIZE = ROOT / "live-iso/common/src/customize-live.sh"
BUILD = ROOT / "scripts/build-iso-tacklebox.sh"
WORKFLOW = ROOT / ".github/workflows/installer-rune-xfce.yml"
APP = "org.tunaos.InstallerXfce"


def _block(path, name):
    source = path.read_text()
    start = source.index(f"# BEGIN {name}\n")
    return source[start : source.index(f"# END {name}\n", start)]


def _fake(directory, name, body):
    path = directory / name
    path.write_text("#!/usr/bin/env bash\n" + body)
    path.chmod(0o755)


def _import(tmp_path, *, marker, bundle=None, app=APP, fail="", fisherman=True):
    """Run the installer import block of customize-live.sh."""
    src, bin_dir, root = tmp_path / "src", tmp_path / "bin", tmp_path / "flatpak"
    for directory in (src, bin_dir, root):
        directory.mkdir()
    log = tmp_path / "calls"
    (src / ".enable-sshd").touch()  # dev ISO: the default path only warns
    (src / "image-versions.yaml").write_text((ROOT / "image-versions.yaml").read_text())
    real_fetch = ROOT / "live-iso/common/src/fetch-installer-image.sh"
    (src / "fetch-installer-image.sh").write_text(real_fetch.read_text())
    (src / "fetch-installer-image.sh").chmod(0o755)
    if marker:
        (src / ".installer-test-bundle").touch()
    if bundle is not None:
        (src / "installer-test.flatpak").write_bytes(bundle)
    record = f'echo "${{0##*/}} $*" >>"{log}"\n'
    failing = f'[[ -n "{fail}" && "$*" == *"{fail}"* ]] && exit 1\n'
    deployed = root / "app" / APP / "x86_64/master/abc/files/bin"
    deploy = (
        f'[[ "$1" == install ]] && mkdir -p "{deployed}" && touch "{deployed}/fisherman"\n'
        if fisherman
        else ""
    )
    _fake(bin_dir, "flatpak", record + failing + deploy + "exit 0\n")
    _fake(bin_dir, "ostree", "exit 0\n")
    _fake(bin_dir, "dnf", record + failing + "exit 0\n")
    # A token, then a failure at the first registry object: the URL is recorded.
    _fake(bin_dir, "curl", record + 'case "$*" in */token?*) echo \'{"token":"t"}\' ;; *) exit 22 ;; esac\n')
    env = os.environ | {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "SCRIPT_DIR": str(src),
        "INSTALLER_APP": app,
        "INSTALLER_ARCH": "x86_64",
        "INSTALLER_LOCAL_REPO": str(tmp_path / "repo"),
        "INSTALLER_OCI_DIR": str(tmp_path / "oci"),
        "TUNA_FLATPAK_ROOT": str(root),
    }
    script = _block(CUSTOMIZE, "installer-import") + 'echo "SHA=${INSTALLER_BUNDLE_SHA256:-unknown}"\n'
    result = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", script],
        check=False, env=env, text=True, capture_output=True, timeout=120,
    )
    return result, log.read_text() if log.exists() else ""


def test_without_the_override_the_pinned_digest_is_fetched(tmp_path):
    result, calls = _import(tmp_path, marker=False)
    pins = yaml.safe_load((ROOT / "image-versions.yaml").read_text())
    digest = pins["downloads"]["installer_image_digest"]["xfce"]["x86_64"]
    assert f"/manifests/{digest}" in calls, result.stderr
    assert "build-import-bundle" not in calls


@pytest.mark.parametrize(
    "case",
    [
        {"bundle": None},
        {"bundle": b""},
        {"bundle": b"bad", "fail": "build-import-bundle"},
        {"bundle": b"ok", "fail": "install --system"},
        {"bundle": b"ok", "fail": "python3-gobject"},
        {"bundle": b"ok", "fisherman": False},
        {"bundle": b"ok", "app": "org.tunaos.InstallerKde"},
    ],
    ids=["missing", "empty", "bad-bundle", "install-fails", "no-a11y-tools", "no-fisherman", "not-xfce"],
)
def test_with_the_override_every_failure_is_fatal(tmp_path, case):
    result, calls = _import(tmp_path, marker=True, **case)
    assert result.returncode != 0, result.stdout
    assert "curl" not in calls, "the override must never fall back to the pinned image"


def test_with_the_override_the_bundle_is_installed_and_recorded(tmp_path):
    result, calls = _import(tmp_path, marker=True, bundle=b"rune")
    assert result.returncode == 0, result.stderr
    assert f"SHA={hashlib.sha256(b'rune').hexdigest()}" in result.stdout
    assert f"installer-local {APP}" in calls
    assert "curl" not in calls


def _stage(tmp_path, bundle, flavor="xfce"):
    customize = tmp_path / "customize"
    customize.mkdir()
    env = os.environ | {"CUSTOMIZE_DIR": str(customize), "FLAVOR": flavor}
    env.pop("TUNAOS_INSTALLER_TEST_BUNDLE", None)
    if bundle is not None:
        env["TUNAOS_INSTALLER_TEST_BUNDLE"] = str(bundle)
    result = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", _block(BUILD, "installer-test-bundle")],
        check=False, env=env, text=True, capture_output=True,
    )
    return result, sorted(path.name for path in customize.iterdir())


def test_iso_build_stages_nothing_by_default(tmp_path):
    result, staged = _stage(tmp_path, None)
    assert result.returncode == 0 and staged == []


def test_iso_build_stages_the_bundle(tmp_path):
    bundle = tmp_path / "x.flatpak"
    bundle.write_bytes(b"rune")
    result, staged = _stage(tmp_path, bundle)
    assert result.returncode == 0, result.stderr
    assert staged == [".installer-test-bundle", "installer-test.flatpak"]


@pytest.mark.parametrize("flavor, exists", [("xfce", False), ("kde", True)])
def test_iso_build_refuses_a_missing_bundle_or_another_desktop(tmp_path, flavor, exists):
    bundle = tmp_path / "x.flatpak"
    if exists:
        bundle.write_bytes(b"rune")
    result, staged = _stage(tmp_path, bundle, flavor)
    assert result.returncode != 0 and staged == []


def test_the_lane_is_dispatch_only_publishes_nothing_and_pins_the_installer():
    workflow = yaml.safe_load(WORKFLOW.read_text())
    assert list(workflow[True]) == ["workflow_dispatch"]
    assert set(workflow["permissions"].values()) == {"read"}
    assert not any("permissions" in job for job in workflow["jobs"].values())
    assert re.fullmatch(r"[0-9a-f]{40}", workflow["env"]["INSTALLER_SHA"])
    text = WORKFLOW.read_text()
    assert "podman push" not in text and "gh release" not in text


def test_the_lane_names_the_cell_to_every_harness_run():
    """Without VARIANT and FLAVOR the harness guesses them from the file name."""
    jobs = yaml.safe_load(WORKFLOW.read_text())["jobs"]
    runs = [step for job in jobs.values() for step in job["steps"] if "iso-e2e.sh" in step.get("run", "")]
    assert len(runs) == 2
    for step in runs:
        assert step["env"] == {"VARIANT": "${{ inputs.variant }}", "FLAVOR": "xfce"}
        # Plain sudo drops both.
        assert 'sudo "$(tunaos_sudo_preserve_env)" ./scripts/iso-e2e.sh' in step["run"]
