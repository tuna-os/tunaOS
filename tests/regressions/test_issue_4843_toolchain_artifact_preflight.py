"""tunaOS#4843: the apt bootc pin must be published before image builds use it.

PR #4990 moved the apt images to bootc v1.16.11 while their toolchain OCI
artifacts only existed for v1.16.10. The canary and every apt cell then failed
inside `oras pull`, after minutes of build work, with a registry 404 that named
neither the pin nor the workflow that publishes it.

`scripts/check-bootc-toolchain.sh` now resolves the exact tag each apt
Containerfile will pull, using the same bootc_apt pin build-image-inner.sh
passes, and fails before the build with the publishing workflow named.

Falsification: behavioural -- the real script runs against a stub registry.
Deleting the script, dropping its call from build-image-inner.sh, or making it
accept a 404 turns these tests red; a registry that serves the tag turns the
missing-tag test green.
"""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/check-bootc-toolchain.sh"
INNER = ROOT / "scripts/build-image-inner.sh"


def _exe(path: Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)


def run_check(tmp_path, *, containerfile="Containerfile.debian", platform="linux/amd64",
              base_image="docker.io/library/debian:trixie", code=200, version="v1.16.11"):
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    # yq is deliberately stubbed: the test owns the pin value, so it can prove
    # the exact tag is what gets requested without depending on the checkout.
    _exe(bindir / "yq", f"#!/usr/bin/env bash\nprintf '%s\\n' '{version}'\n")
    _exe(bindir / "curl", f"""#!/usr/bin/env bash
url=""
for a in "$@"; do case "$a" in https://*) url="$a" ;; esac; done
printf '%s\\n' "$url" >> "{tmp_path}/urls.txt"
case "$url" in
  *"/token?"*) printf '%s\\n' '{{"token":"faketoken"}}'; exit 0 ;;
esac
for a in "$@"; do
  if [ "$a" = "%{{http_code}}" ]; then printf '%s' '{code}'; exit 0; fi
done
exit 0
""")
    env = dict(os.environ)
    env.update({
        "PATH": f"{bindir}:{env['PATH']}",
        "YQ": str(bindir / "yq"),
        "BASE_IMAGE": base_image,
        "TUNAOS_IMAGE_VERSIONS": str(tmp_path / "image-versions.yaml"),
        "TUNAOS_TOOLCHAIN_REGISTRY": "ghcr.io/tuna-os",
    })
    (tmp_path / "image-versions.yaml").write_text("downloads:\n  bootc_apt: v1.16.11\n", encoding="utf-8")
    proc = subprocess.run(
        ["bash", str(SCRIPT), containerfile, platform],
        env=env, text=True, capture_output=True, cwd=ROOT,
    )
    urls = (tmp_path / "urls.txt").read_text() if (tmp_path / "urls.txt").exists() else ""
    return proc, urls


def test_missing_toolchain_tag_fails_and_names_the_publisher(tmp_path):
    proc, urls = run_check(tmp_path, code=404)
    assert proc.returncode == 1
    assert "bootc-toolchain-trixie:v1.16.11-amd64" in proc.stderr
    assert "build-toolchain.yml" in proc.stderr
    assert "bootc_apt=v1.16.11" in proc.stderr
    assert "https://ghcr.io/v2/tuna-os/bootc-toolchain-trixie/manifests/v1.16.11-amd64" in urls


def test_published_toolchain_tag_passes(tmp_path):
    proc, _ = run_check(tmp_path, code=200)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "ok    200" in proc.stdout


@pytest.mark.parametrize(("containerfile", "base", "platform", "repo", "arch"), [
    ("Containerfile.debian", "docker.io/library/debian:sid", "linux/arm64",
     "bootc-toolchain-sid", "arm64"),
    ("Containerfile.ubuntu", "", "linux/arm64", "bootc-toolchain-sid", "arm64"),
])
def test_the_checked_tag_is_the_tag_the_containerfile_pulls(tmp_path, containerfile, base, platform, repo, arch):
    proc, urls = run_check(tmp_path, containerfile=containerfile, base_image=base, platform=platform, code=200)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert f"/v2/tuna-os/{repo}/manifests/v1.16.11-{arch}" in urls


def test_a_non_apt_containerfile_needs_no_toolchain_artifact(tmp_path):
    proc, _ = run_check(tmp_path, containerfile="Containerfile.el10")
    assert proc.returncode == 0
    assert "does not pull" in proc.stderr


def test_the_build_engine_runs_the_preflight_before_the_build():
    text = INNER.read_text(encoding="utf-8")
    assert 'check-bootc-toolchain.sh "${CONTAINERFILE}" "${PLATFORM}"' in text
    assert text.index("check-bootc-toolchain.sh") < text.index("build_attempt=1")


def test_the_toolchain_builder_has_bindgen_and_selinux_build_deps():
    """The first v1.16.11 toolchain build failed inside selinux-sys.

    v1.16.11 made the selinux crate non-optional; its -sys crate needs
    libselinux headers and libclang for bindgen. The normal (non-candidate)
    toolchain path had neither, so `make bin` failed and no v1.16.11 artifact
    was ever published. Both must live in the shared build-dependency layer,
    before the bootc build, not only in the candidate branch.
    """
    text = (ROOT / "toolchain/Containerfile.debian").read_text(encoding="utf-8")
    shared, _, _ = text.partition("# Rust toolchain (minimal)")
    assert "libselinux1-dev" in shared
    assert "libclang-dev" in shared
    assert text.index("libclang-dev") < text.index("make bin")
    # The candidate branch must not be the only place either dependency appears.
    assert text.count("libclang-dev") == 1
    assert text.count("libselinux1-dev") == 1
