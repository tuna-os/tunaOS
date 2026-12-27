"""tunaOS#6060: no NVIDIA image could build while negativo17.org was down.

Only nvidia-driver-selinux has no other source. tunaOS' signed copy now
supplies it when the site does not answer: the el10 copy for the EL10 images,
the fc44 copy for a Fedora base (Bonito). An EL10 HWE image takes the Fedora
akmods bundle but has no Fedora repos; nothing measures that the fc44 policy
installs there, so it still stops.

Falsification: behavioural. The tests run the install part of 20-nvidia.sh with
fake `curl`, `dnf`, `rpm`, `rpmkeys` and `semodule` commands. Remove the
fallback, its signature check, the complete-driver check or the module check,
and a test fails.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "build_scripts/overlay/overrides/nvidia/20-nvidia.sh"
DRIVER = (
    "nvidia-kmod-common nvidia-modprobe nvidia-driver nvidia-driver-libs nvidia-driver-common "
    "nvidia-driver-cuda nvidia-driver-cuda-libs libnvidia-fbc nvidia-settings nvidia-persistenced"
).split()
POLICY = "nvidia-driver-selinux-0.1-3.el10.noarch.rpm"
POLICY_FC44 = POLICY.replace("el10", "fc44")
SIGNED = "digests signatures OK"


def between(start: str, end: str) -> str:
    text = SCRIPT.read_text()
    first = text.index(start)
    return text[first:text.index(end, first)]


def build(tmp_path: Path, *, up: bool, dist: str = "el10", driver: str = "615.1", copies=None,
          signature: str = SIGNED, modules: str = "nvidia-driver", semodule_rc: int = 0,
          os_id: str | None = None, version_id: str | None = None):
    """Run the install and the module check; return the process, repo files and calls."""
    if copies is None:
        copies = (POLICY.replace("el10", dist),)
    akmods, copy, repos = (tmp_path / d for d in ("akmods", "copy", "etc/yum.repos.d"))
    for folder in (akmods / "kmods", akmods / "ublue-os", akmods / "nvidia", copy, repos):
        folder.mkdir(parents=True)
    os_release = tmp_path / "os-release"
    os_release.write_text(
        f"ID={os_id or ('fedora' if dist.startswith('fc') else 'centos')}\n"
        f"VERSION_ID={version_id or dist.lstrip('elfc')}\n"
    )
    (akmods / f"kmods/kmod-nvidia-6.12-615.1-1.{dist}.x86_64.rpm").touch()
    (akmods / f"ublue-os/ublue-os-nvidia-addons-1.{dist}.noarch.rpm").touch()
    for name in DRIVER:
        (akmods / f"nvidia/{name}-{driver}-1.{dist}.noarch.rpm").touch()
    for name in copies:
        (copy / name).touch()
    body = between("AKMODS_EL_VERSION=", "# The nvidia-container-toolkit repo file ships") + between(
        "# The copy can be older than", "\n# Suspend/resume/hibernate"
    )
    for old, new in {
        "/tmp/akmods-nvidia-open-rpms": akmods, "/run/nvidia-driver-selinux": copy,
        "/etc/yum.repos.d": repos, "/etc/os-release": os_release, "/run/context": ROOT,
    }.items():
        body = body.replace(old, str(new))
    fetched = "printf 'baseurl=https://negativo17.org/$releasever/\\nenabled=1\\ngpgcheck=1\\n' >\"${@: -1}\""
    prelude = f"""
set -euo pipefail
KERNEL_VRA=6.12
curl() {{ {fetched if up else 'return 7'}; }}
dnf() {{ printf '%s\\n' "$@" >>{tmp_path}/dnf; }}
rpm() {{ [[ $1 == -q ]] && echo -n 615.1 || {{ local f="${{@: -1}}"; [[ $f == */kmods/* ]] && echo -n 615.1 || echo -n {driver}; }}; }}
rpmkeys() {{ echo "$*" >>{tmp_path}/rpmkeys; [[ "$*" != *--checksig* ]] || echo "${{@: -1}}: {signature}"; }}
semodule() {{ echo "$*" >>{tmp_path}/semodule; [[ "$*" == -l ]] && echo "{modules}" || return {semodule_rc}; }}
"""
    result = subprocess.run(["bash", "-c", prelude + body], capture_output=True, text=True)
    calls = {
        tool: (tmp_path / tool).read_text() if (tmp_path / tool).exists() else ""
        for tool in ("dnf", "rpmkeys", "semodule")
    }
    return result, {path.name: path.read_text() for path in repos.iterdir()}, calls


@pytest.mark.parametrize("dist,repo", [("el10", "epel-nvidia"), ("fc44", "fedora-nvidia")])
def test_negativo17_stays_the_first_source(tmp_path, dist, repo):
    result, files, calls = build(tmp_path, up=True, dist=dist)
    assert result.returncode == 0, result.stderr
    assert "enabled=0" in files[f"{repo}.repo"] and "$releasever" not in files[f"{repo}.repo"]
    assert f"--enablerepo={repo}" in calls["dnf"].splitlines()
    assert POLICY not in calls["dnf"]
    assert "::warning" not in result.stdout


def test_the_signed_copy_supplies_the_policy_when_the_site_is_down(tmp_path):
    result, files, calls = build(tmp_path, up=False)
    assert result.returncode == 0, result.stderr
    assert files == {}
    arguments = calls["dnf"].splitlines()
    # One transaction with kmod, driver and policy, and nothing that relaxes it.
    assert arguments.count("install") == 1
    installed = {Path(a).name for a in arguments if a.endswith(".rpm")}
    assert POLICY in installed
    assert {f"{name}-615.1-1.el10.noarch.rpm" for name in DRIVER} <= installed
    assert not any(a.startswith(("--skip", "--nobest", "--no-best", "--nogpg", "--enablerepo=epel-nvidia"))
                   for a in arguments)
    assert "RPM-GPG-KEY-negativo17" in calls["rpmkeys"]
    assert "::warning" in result.stdout


@pytest.mark.parametrize("signature", ["digests OK", "DIGESTS SIGNATURES NOT OK", ""])
def test_an_unsigned_or_changed_copy_stops_the_build(tmp_path, signature):
    result, _, calls = build(tmp_path, up=False, signature=signature)
    assert result.returncode != 0
    assert not calls["dnf"]


@pytest.mark.parametrize("copies", [(), (POLICY.replace("el10", "el9"),), (POLICY, POLICY.replace("-3", "-4"))])
def test_the_copy_must_hold_one_policy_for_this_release(tmp_path, copies):
    result, _, calls = build(tmp_path, up=False, copies=copies)
    assert result.returncode != 0
    assert not calls["dnf"]


def test_a_bundle_without_the_matching_driver_stops_the_build(tmp_path):
    result, _, calls = build(tmp_path, up=False, driver="620.2")
    assert result.returncode != 0
    assert not calls["dnf"]


def test_a_policy_that_does_not_load_stops_the_build(tmp_path):
    result, _, _ = build(tmp_path, up=False, modules="other", semodule_rc=1)
    assert result.returncode != 0


def test_the_fc44_copy_supplies_the_policy_for_fedora_bundles(tmp_path):
    result, files, calls = build(tmp_path, up=False, dist="fc44")
    assert result.returncode == 0, result.stderr
    assert files == {}
    arguments = calls["dnf"].splitlines()
    # Fedora has no `epel` repo, and fedora-nvidia is the site that is down.
    assert not any(a.startswith(("--enablerepo=epel", "--enablerepo=fedora-nvidia")) for a in arguments)
    assert not any(a.startswith(("--skip", "--nobest", "--no-best", "--nogpg")) for a in arguments)
    assert arguments.count("install") == 1
    installed = {Path(a).name for a in arguments if a.endswith(".rpm")}
    assert POLICY_FC44 in installed
    assert {f"{name}-615.1-1.fc44.noarch.rpm" for name in DRIVER} <= installed
    assert "RPM-GPG-KEY-negativo17" in calls["rpmkeys"]
    assert "NVIDIA SELinux policy from the tunaOS copy" in result.stdout


@pytest.mark.parametrize("os_id", ["centos", "rhel", "almalinux"])
def test_an_el10_base_with_the_fedora_bundle_still_stops(tmp_path, os_id):
    """EL10 HWE: fc44 bundle, no Fedora repos. The fc44 policy is not measured
    there, so the build stops instead of installing it without the EGL repo."""
    result, files, calls = build(tmp_path, up=False, dist="fc44", os_id=os_id)
    assert result.returncode != 0
    assert files == {}
    assert not calls["dnf"]
    assert "NVIDIA SELinux policy from the tunaOS copy" not in result.stdout
    assert "no second source" in result.stderr


@pytest.mark.parametrize("version_id", ["45", "46", "43", "rawhide", "440"])
def test_a_fedora_base_of_another_release_still_stops(tmp_path, version_id):
    """bonito-rawhide gets the fc44 bundle on ID=fedora, VERSION_ID above 44. The
    fc44 policy and the EGL libraries are measured for Fedora 44 only."""
    result, files, calls = build(tmp_path, up=False, dist="fc44", version_id=version_id)
    assert result.returncode != 0
    assert files == {}
    assert not calls["dnf"]
    assert "NVIDIA SELinux policy from the tunaOS copy" not in result.stdout
    assert "no second source" in result.stderr


def test_a_quoted_version_id_is_the_same_release(tmp_path):
    result, _, _ = build(tmp_path, up=False, dist="fc44", version_id='"44"')
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("signature", ["digests OK", "DIGESTS SIGNATURES NOT OK", ""])
def test_an_unsigned_fc44_copy_stops_the_build(tmp_path, signature):
    result, _, calls = build(tmp_path, up=False, dist="fc44", signature=signature)
    assert result.returncode != 0
    assert not calls["dnf"]


@pytest.mark.parametrize(
    "copies", [(), (POLICY,), (POLICY_FC44, POLICY_FC44.replace("-3", "-4"))]
)
def test_the_fc44_copy_must_hold_one_policy_for_this_release(tmp_path, copies):
    result, _, calls = build(tmp_path, up=False, dist="fc44", copies=copies)
    assert result.returncode != 0
    assert not calls["dnf"]


def test_a_fedora_bundle_without_the_matching_driver_stops_the_build(tmp_path):
    result, _, calls = build(tmp_path, up=False, dist="fc44", driver="620.2")
    assert result.returncode != 0
    assert not calls["dnf"]


def test_the_toolkit_transaction_keeps_its_own_repo_when_no_driver_repo_is_enabled(tmp_path):
    """With NVIDIA_REPO_ARGS=() (fc44 copy) dnf must still get the toolkit repo."""
    body = between("# The nvidia-container-toolkit repo file ships", "# Leave the toolkit repo disabled")
    prelude = f"""
set -euo pipefail
NVIDIA_REPO_ARGS=()
NVIDIA_REPO_USERSPACE=()
dnf() {{ printf '%s\\n' "$@" >{tmp_path}/dnf; }}
"""
    result = subprocess.run(["bash", "-c", prelude + body], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    arguments = (tmp_path / "dnf").read_text().splitlines()
    assert "--enablerepo=nvidia-container-toolkit" in arguments
    assert "nvidia-container-toolkit" in arguments
