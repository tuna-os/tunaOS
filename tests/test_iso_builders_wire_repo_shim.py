"""ISO builders must give customize-live.sh the GHCR package shim.

luks-e2e.yml run 52018171740 failed in `Build dev ISO`: customize-live.sh
installed flatpak with dnf5 and resolved the retired repo.tunaos.org, because
only live-overlay.yml had been wired to the shim (4dbeba8e7).
"""

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BUILDERS = ["scripts/build-iso-tacklebox.sh", "scripts/build-iso-group.sh"]


@pytest.mark.parametrize("path", BUILDERS)
def test_builder_starts_shim_and_copies_repo_helper(path):
    text = (ROOT / path).read_text()
    assert "tunaos_start_repo_shim" in text
    assert 'build_scripts/lib/tunaos-repo.sh" "$' in text
    assert "export TUNA_REPO_SHIM_ADDR=%q" in text
    assert text.index("tunaos_start_repo_shim \"$REPO_ROOT\"") < text.index("export TUNA_REPO_SHIM_ADDR=%q")


def test_helper_runs_the_pinned_shim_and_registers_its_pid():
    text = (ROOT / "scripts/lib/repo-shim.sh").read_text()
    for needle in ("scripts/ghcr-repo-shim.py", "--bind 0.0.0.0", "--port", "tideforge-public.gpg", "--users-dir", "/healthz", "TUNAOS_REPO_SHIM_HOST", ':>"${users}/$$"'.replace(":>", ": >")):
        assert needle in text, needle


def _wrapper(tmp_path, shim_addr):
    source = (ROOT / "scripts/build-iso-group.sh").read_text()
    start = source.index("\t{\n\t\techo '#!/usr/bin/env bash'")
    end = source.index('\n\tchmod 0755 "${customize_dir}/customize-live.sh"', start)
    customize_dir = tmp_path / "c"
    customize_dir.mkdir()
    (customize_dir / "customize-live-real.sh").write_text('echo "${TUNA_REPO_SHIM_ADDR-unset}"\n')
    env = {k: v for k, v in os.environ.items() if k != "TUNA_REPO_SHIM_ADDR"}
    env |= {"customize_dir": str(customize_dir), "ref": "ghcr.io/tuna-os/x:y"}
    if shim_addr:
        env["TUNA_REPO_SHIM_ADDR"] = shim_addr
    subprocess.run(["bash", "-euc", source[start:end]], env=env, check=True)
    return subprocess.run(["bash", str(customize_dir / "customize-live.sh")], env=env, text=True, capture_output=True, check=True).stdout.strip()


def test_group_wrapper_exports_the_address_only_when_set(tmp_path):
    assert _wrapper(tmp_path, "10.1.2.3") == "10.1.2.3"
    (tmp_path / "x").mkdir()
    assert _wrapper(tmp_path / "x", "") == "unset"


def test_group_builder_skips_the_shim_in_inert_test_mode():
    text = (ROOT / "scripts/build-iso-group.sh").read_text()
    guard = text.index('if [[ "${TUNAOS_ALLOW_UNPRIVILEGED:-0}" != "1" ]]; then\n\ttunaos_start_repo_shim')
    assert guard < text.index('tunaos_start_repo_shim "$REPO_ROOT"')


def test_shim_users_dir_is_the_same_host_wide_path_for_every_caller():
    # Callers share port 8735, so a TMPDIR-relative dir would hide their PID.
    for path in ("scripts/lib/repo-shim.sh", "scripts/build-image-inner.sh"):
        text = (ROOT / path).read_text()
        assert '"/tmp/ghcr-repo-shim.users"' in text, path
        assert "TMPDIR:-/tmp}/ghcr-repo-shim.users" not in text, path
