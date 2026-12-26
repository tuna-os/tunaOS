"""ISO builders must give customize-live.sh the GHCR package shim.

luks-e2e.yml run 52018171740 failed in `Build dev ISO`: customize-live.sh
installed flatpak with dnf5 and resolved the retired repo.tunaos.org, because
only live-overlay.yml had been wired to the shim (4dbeba8e7).
"""

import importlib.util
import os
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
GROUP = "scripts/build-iso-group.sh"
TACKLEBOX = "scripts/build-iso-tacklebox.sh"
BUILDERS = [TACKLEBOX, GROUP]
HELPER = ROOT / "scripts/lib/repo-shim.sh"


@pytest.mark.parametrize("path", BUILDERS)
def test_builder_starts_shim_and_copies_repo_helper(path):
    text = (ROOT / path).read_text()
    assert "tunaos_start_repo_shim" in text
    assert 'build_scripts/lib/tunaos-repo.sh" "$' in text
    assert "export TUNA_REPO_SHIM_ADDR=%q" in text
    assert text.index('tunaos_start_repo_shim "$REPO_ROOT"') < text.index("export TUNA_REPO_SHIM_ADDR=%q")


def test_helper_runs_the_pinned_shim_and_registers_its_pid():
    text = HELPER.read_text()
    for needle in ("scripts/ghcr-repo-shim.py", "--bind 0.0.0.0", "--port", "tideforge-public.gpg",
                   "--users-dir", "/healthz", "TUNAOS_REPO_SHIM_HOST", "tunaos_register_repo_shim_user"):
        assert needle in text, needle


def _wrapper(tmp_path, builder, shim_addr):
    """Generate the builder's customize-live.sh and run it; return what the real script sees."""
    source = (ROOT / builder).read_text()
    start = source.index("{\n\techo '#!/usr/bin/env bash'" if builder == TACKLEBOX else "\t{\n\t\techo '#!/usr/bin/env bash'")
    end = source.index('chmod 0755 "${', start)
    out = tmp_path / "c"
    out.mkdir(parents=True)
    (out / "customize-live-real.sh").write_text('echo "${TUNA_REPO_SHIM_ADDR-unset}"\n')
    # The generator and the generated script see different environments: the
    # address must travel through the file, not through the inherited env.
    env = {k: v for k, v in os.environ.items() if k != "TUNA_REPO_SHIM_ADDR"}
    env |= {"customize_dir": str(out), "CUSTOMIZE_DIR": str(out), "ref": "ghcr.io/tuna-os/x:y",
            "IMAGE_REF": "ghcr.io/tuna-os/x:y", "BASE_DIGEST": "sha256:0", "SOURCE_PLATFORM": "linux/amd64",
            "LIVE_ROUTE": "default", "PAYLOAD_REF": "ghcr.io/tuna-os/x:y", "TUNAOS_INSTALLER_ALLOW_BTRFS": "0"}
    if shim_addr:
        env["TUNA_REPO_SHIM_ADDR"] = shim_addr
    subprocess.run(["bash", "-euc", source[start:end]], env=env, check=True)
    child = {k: v for k, v in env.items() if k != "TUNA_REPO_SHIM_ADDR"}
    run = subprocess.run(["bash", str(out / "customize-live.sh")], env=child, text=True, capture_output=True, check=True)
    return run.stdout.strip()


@pytest.mark.parametrize("builder", BUILDERS)
def test_wrapper_exports_the_address_only_when_set(tmp_path, builder):
    assert _wrapper(tmp_path / "set", builder, "10.1.2.3") == "10.1.2.3"
    assert _wrapper(tmp_path / "empty", builder, "") == "unset"


def test_group_builder_skips_the_shim_in_inert_test_mode():
    text = (ROOT / GROUP).read_text()
    guard = text.index('if [[ "${TUNAOS_ALLOW_UNPRIVILEGED:-0}" != "1" ]]; then\n\ttunaos_start_repo_shim')
    assert guard < text.index('tunaos_start_repo_shim "$REPO_ROOT"')


def _register(users: Path, pre: str = "") -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", "-c", f'. {HELPER}\n{pre}\ntunaos_register_repo_shim_user "{users}"; rc=$?; echo $$; exit $rc'],
        env={"PATH": "/usr/bin:/bin"}, text=True, capture_output=True)


def test_registration_creates_a_dir_that_root_and_users_can_share(tmp_path):
    users = tmp_path / "users"
    run = _register(users)
    assert run.returncode == 0, run.stderr
    mode = users.stat().st_mode
    assert stat.S_ISDIR(mode) and stat.S_IMODE(mode) == 0o1777
    assert (users / run.stdout.strip()).is_file()


def test_registration_opens_a_dir_an_older_build_made_private(tmp_path):
    users = tmp_path / "users"
    users.mkdir(mode=0o755)
    users.chmod(0o755)
    assert _register(users).returncode == 0
    assert stat.S_IMODE(users.stat().st_mode) == 0o1777


def test_registration_refuses_a_symlinked_users_dir(tmp_path):
    (tmp_path / "real").mkdir()
    (tmp_path / "users").symlink_to(tmp_path / "real")
    run = _register(tmp_path / "users")
    assert run.returncode != 0
    assert list((tmp_path / "real").iterdir()) == []


def test_registration_never_writes_through_a_link_planted_at_the_pid_name(tmp_path):
    users, victim = tmp_path / "users", tmp_path / "victim"
    victim.write_text("keep")
    run = _register(users, pre=f'mkdir -p -m 1777 "{users}"; ln -s "{victim}" "{users}/$$"')
    assert run.returncode == 0, run.stderr
    assert victim.read_text() == "keep"
    assert not (users / run.stdout.strip()).is_symlink()


def test_registration_requires_an_absolute_path():
    assert _register(Path("relative/users")).returncode != 0


def test_the_build_engine_shares_the_helper_and_the_users_dir():
    text = (ROOT / "scripts/build-image-inner.sh").read_text()
    assert "source scripts/lib/repo-shim.sh" in text
    assert 'tunaos_register_repo_shim_user "${TUNAOS_REPO_SHIM_USERS}"' in text
    assert "TMPDIR:-/tmp}/ghcr-repo-shim.users" not in text
    assert "ghcr-repo-shim.users" in HELPER.read_text()


def test_the_shim_survives_a_pid_file_it_may_not_remove(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("ghcr_repo_shim_users", ROOT / "scripts/ghcr-repo-shim.py")
    shim = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(shim)
    users = tmp_path / "users"
    users.mkdir()
    (users / "999999999").touch()
    real_unlink = Path.unlink

    def deny(self, *a, **k):
        if self.parent == users:
            raise PermissionError(13, "sticky")
        return real_unlink(self, *a, **k)

    class Stop(Exception):
        pass

    def stop(_code):
        raise Stop

    monkeypatch.setattr(Path, "unlink", deny)
    monkeypatch.setattr(shim.time, "sleep", lambda _s: None)
    monkeypatch.setattr(shim.os, "_exit", stop)
    with pytest.raises(Stop):  # reached the exit decision instead of dying on PermissionError
        shim._exit_with_users(users)
