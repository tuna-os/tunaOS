"""tunaOS#5324: the hardware overlay gate pulls the platform the overlay builds.

Build Bonito failed in "bonito / gnome-t2 / Hardware overlay gate" (scheduled
run 46746003010, dispatch run 46854204620, job 143421415512) on an amd64
runner:

    Error: unable to copy from source docker://ghcr.io/tuna-os/bonito:gnome-t2-candidate:
    choosing an image from manifest list ...: no image found in image index
    for architecture "arm64", variant "", OS "linux"

scripts/verify-hardware-overlay.sh had `PLATFORM="${PLATFORM:-linux/arm64}"`,
written for the first profile (x13s, aarch64). The workflow does not set
PLATFORM, so every profile was pulled as arm64, and the x86_64-only t2
overlay could never pass. The platform now comes from the profile's
architectures; a PLATFORM outside them, or a smoke host outside them, stops
with exit 2 before any pull or disk work.

Falsification: behavioural. Restore the fixed linux/arm64 default and the t2
case pulls linux/arm64 and fails; drop the membership check and the mismatch
cases do not exit 2; drop the smoke's host check and it does not refuse.
"""

from __future__ import annotations

import json
import os
import platform
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
VERIFY = ROOT / "scripts/verify-hardware-overlay.sh"
SMOKE = ROOT / "scripts/hardware-overlay-install-smoke.sh"
PROFILES = json.loads((ROOT / "build_scripts/lib/hardware-profiles.json").read_text())["profiles"]
OCI = {"x86_64": "amd64", "aarch64": "arm64"}


def run_verify(tmp_path: Path, profile: str, env: dict[str, str] | None = None):
    """Stub podman that records every --platform it is given and fails the pull."""
    log = tmp_path / "platforms.log"
    podman = tmp_path / "podman"
    podman.write_text(
        "#!/usr/bin/env bash\n"
        'prev=""; for a in "$@"; do [[ "$prev" == --platform ]] && echo "$1 $a" >>"' + str(log) + '"; prev="$a"; done\n'
        "exit 125\n")
    podman.chmod(0o755)
    proc = subprocess.run(
        ["bash", str(VERIFY), f"ghcr.io/tuna-os/bonito:gnome-{profile}-candidate", profile],
        env={k: v for k, v in os.environ.items() if k != "PLATFORM"} | {"PODMAN": str(podman), "SKOPEO": "false"}
        | (env or {}),
        text=True, capture_output=True, check=False)
    return proc, (log.read_text().split() if log.exists() else [])


@pytest.mark.parametrize("profile", sorted(p for p, v in PROFILES.items() if len(v["architectures"]) == 1))
def test_a_single_arch_profile_is_pulled_for_its_own_architecture(tmp_path, profile):
    proc, pulled = run_verify(tmp_path, profile)
    want = f"linux/{OCI[PROFILES[profile]['architectures'][0]]}"
    assert pulled[:2] == ["pull", want], proc.stdout + proc.stderr


def test_the_t2_overlay_is_pulled_as_amd64(tmp_path):
    proc, pulled = run_verify(tmp_path, "t2")
    assert pulled[:2] == ["pull", "linux/amd64"], proc.stdout + proc.stderr


@pytest.mark.parametrize("profile", sorted(PROFILES))
def test_a_platform_the_profile_does_not_build_is_refused_before_the_pull(tmp_path, profile):
    others = {"linux/amd64", "linux/arm64"} - {f"linux/{OCI[a]}" for a in PROFILES[profile]["architectures"]}
    for other in others:
        proc, pulled = run_verify(tmp_path, profile, {"PLATFORM": other})
        assert proc.returncode == 2, proc.stdout + proc.stderr
        assert pulled == []


def test_the_smoke_refuses_a_host_outside_the_profile(tmp_path):
    host = platform.machine()
    foreign = [p for p, v in PROFILES.items() if host not in v["architectures"]]
    # x13s (aarch64) and t2 (x86_64) leave one foreign profile on either host.
    assert foreign, f"every profile builds for {host}"
    proc = subprocess.run(["bash", str(SMOKE), "ghcr.io/tuna-os/x:y", foreign[0], str(tmp_path / "w")],
                          text=True, capture_output=True, check=False)
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert not (tmp_path / "w").exists()
