"""Behavioral tests for rpak packaging, shell integration, and FlatPark live setup (tunaOS#4115)."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
INSTALL_RPAK = ROOT / "build_scripts" / "install-rpak.sh"
PROFILE_SH = ROOT / "system_files" / "etc" / "profile.d" / "tunaos-rpak.sh"
PROFILE_FISH = ROOT / "system_files" / "usr" / "share" / "fish" / "vendor_conf.d" / "tunaos-rpak.fish"
VDE = ROOT / "build_scripts" / "checks" / "verify-desktop-experience.sh"
CUSTOMIZE_LIVE = ROOT / "live-iso" / "common" / "src" / "customize-live.sh"


def _make_fake_rpak(path: Path) -> str:
    path.write_text(
        "#!/bin/sh\n"
        'case "${1:-}" in\n'
        '  --help) echo "Usage: rpak COMMAND [flatpak options and arguments...]" ;;\n'
        '  completion) echo "# completion for ${2:-bash}" ;;\n'
        '  *) echo "rpak-called:$*" ;;\n'
        "esac\n",
        encoding="utf-8",
    )
    path.chmod(0o755)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _install_env(tmp_path: Path, arch_uname: str, payload: Path) -> tuple[Path, Path, dict[str, str]]:
    root = tmp_path / "root"
    (root / "usr" / "bin").mkdir(parents=True)
    flatpak_bin = root / "usr" / "bin" / "flatpak"
    flatpak_bin.write_text("#!/bin/sh\necho real-flatpak\n", encoding="utf-8")
    flatpak_bin.chmod(0o755)

    dl = tmp_path / "downloads"
    stubs = tmp_path / "stubs"
    stubs.mkdir()

    uname = stubs / "uname"
    uname.write_text(f"#!/bin/sh\necho {arch_uname}\n", encoding="utf-8")
    uname.chmod(0o755)

    curl = stubs / "curl"
    curl.write_text(
        "#!/bin/sh\n"
        'out=""\n'
        'while [ $# -gt 0 ]; do\n'
        '  case "$1" in\n'
        '    -o) out="$2"; shift ;;\n'
        "  esac\n"
        "  shift\n"
        "done\n"
        f'cp "{payload}" "$out"\n',
        encoding="utf-8",
    )
    curl.chmod(0o755)

    env = os.environ.copy()
    env["PATH"] = f"{stubs}:{env['PATH']}"
    env["RPAK_ROOT"] = str(root)
    env["DOWNLOADS_DIR"] = str(dl)
    return root, dl, env


def test_install_rpak_is_executable_pinned_and_wired_to_every_base():
    assert INSTALL_RPAK.stat().st_mode & stat.S_IXUSR
    text = INSTALL_RPAK.read_text(encoding="utf-8")
    assert "/latest/" not in text
    assert re.search(r'^RPAK_VERSION="v[0-9]+\.[0-9]+\.[0-9]+"', text, re.M)
    assert "sha256sum --check --strict" in text

    assert "install-rpak.sh" in (ROOT / "build_scripts" / "26-packages-post.sh").read_text(encoding="utf-8")
    for base in ("arch", "debian", "ubuntu", "gentoo", "opensuse", "wolfi"):
        assert "install-rpak.sh" in (ROOT / f"Containerfile.{base}").read_text(encoding="utf-8"), base


def test_install_rpak_verifies_checksum_installs_completions_and_keeps_flatpak(tmp_path):
    payload = tmp_path / "rpak-payload"
    digest = _make_fake_rpak(payload)

    script = tmp_path / "install-rpak.sh"
    patched = re.sub(
        r'^(amd64\) RPAK_SHA256=")[0-9a-f]{64}(" ;;)$',
        rf"\g<1>{digest}\g<2>",
        INSTALL_RPAK.read_text(encoding="utf-8"),
        flags=re.M,
    )
    script.write_text(patched, encoding="utf-8")
    script.chmod(0o755)

    root, dl, env = _install_env(tmp_path, "x86_64", payload)
    res = subprocess.run(["bash", str(script)], env=env, text=True, capture_output=True)
    assert res.returncode == 0, res.stderr

    rpak_bin = root / "usr" / "bin" / "rpak"
    flatpak_bin = root / "usr" / "bin" / "flatpak"
    assert rpak_bin.is_file()
    assert flatpak_bin.read_text(encoding="utf-8") == "#!/bin/sh\necho real-flatpak\n"
    assert not os.path.samefile(rpak_bin, flatpak_bin)
    assert (root / "usr" / "share" / "bash-completion" / "completions" / "rpak").is_file()
    assert (root / "usr" / "share" / "zsh" / "site-functions" / "_rpak").is_file()
    assert (root / "usr" / "share" / "fish" / "vendor_completions.d" / "rpak.fish").is_file()

    contract = (root / "usr" / "share" / "tunaos" / "experience-contracts" / "rpak").read_text(encoding="utf-8")
    assert "validated_at_build=true" in contract
    assert not dl.exists()


def test_install_rpak_preserves_other_downloads_on_cleanup(tmp_path):
    payload = tmp_path / "rpak-payload"
    digest = _make_fake_rpak(payload)

    script = tmp_path / "install-rpak.sh"
    patched = re.sub(
        r'^(amd64\) RPAK_SHA256=")[0-9a-f]{64}(" ;;)$',
        rf"\g<1>{digest}\g<2>",
        INSTALL_RPAK.read_text(encoding="utf-8"),
        flags=re.M,
    )
    script.write_text(patched, encoding="utf-8")
    script.chmod(0o755)

    _, dl, env = _install_env(tmp_path, "x86_64", payload)
    dl.mkdir(parents=True)
    sibling = dl / "bluefin.pdf"
    sibling.write_text("keep", encoding="utf-8")

    res = subprocess.run(["bash", str(script)], env=env, text=True, capture_output=True)
    assert res.returncode == 0, res.stderr
    assert sibling.is_file()


def test_install_rpak_fails_closed_on_checksum_mismatch_and_bad_arch(tmp_path):
    payload = tmp_path / "rpak-payload"
    _make_fake_rpak(payload)

    root, _, env = _install_env(tmp_path, "x86_64", payload)
    bad = subprocess.run(["bash", str(INSTALL_RPAK)], env=env, text=True, capture_output=True)
    assert bad.returncode != 0
    assert not (root / "usr" / "bin" / "rpak").exists()
    assert not (root / "usr" / "share" / "tunaos" / "experience-contracts" / "rpak").exists()

    _, _, bad_arch_env = _install_env(tmp_path / "arch", "s390x", payload)
    unsupported = subprocess.run(["bash", str(INSTALL_RPAK)], env=bad_arch_env, text=True, capture_output=True)
    assert unsupported.returncode != 0
    assert "unsupported rpak architecture" in unsupported.stderr


def test_shell_integration_routes_interactive_flatpak_without_recursion(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    real_flatpak = bin_dir / "flatpak"
    real_flatpak.write_text("#!/bin/sh\necho real-flatpak:$*\n", encoding="utf-8")
    real_flatpak.chmod(0o755)

    # Simulate rpak resolving flatpak via PATH (exec.LookPath) and calling it once.
    rpak = bin_dir / "rpak"
    rpak.write_text(
        "#!/bin/sh\n"
        'fp="$(command -v flatpak)"\n'
        'echo "rpak-wrapper:$*"\n'
        '"$fp" "$@"\n',
        encoding="utf-8",
    )
    rpak.chmod(0o755)

    env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "TERM": "dumb"}

    # Interactive bash: alias applies, rpak runs, and rpak calls real flatpak once (no recursion).
    # Put the alias definition on an earlier line so bash parses `flatpak` after expansion.
    interactive = subprocess.run(
        ["bash", "-ic", f'. "{PROFILE_SH}"\nflatpak install flathub org.example.App'],
        env=env,
        text=True,
        capture_output=True,
    )
    assert interactive.returncode == 0, interactive.stderr
    assert interactive.stdout.splitlines() == [
        "rpak-wrapper:install flathub org.example.App",
        "real-flatpak:install flathub org.example.App",
    ]

    # `command flatpak` inside interactive shell bypasses the alias directly.
    bypass = subprocess.run(
        ["bash", "-ic", f'. "{PROFILE_SH}"\ncommand flatpak --version'],
        env=env,
        text=True,
        capture_output=True,
    )
    assert bypass.returncode == 0, bypass.stderr
    assert bypass.stdout.splitlines() == ["real-flatpak:--version"]

    # Non-interactive bash and POSIX dash: alias is NOT set even if profile.d is sourced.
    for shell in ("bash", "sh"):
        non_interactive = subprocess.run(
            [shell, "-c", f'. "{PROFILE_SH}"\nflatpak install flathub org.example.App'],
            env=env,
            text=True,
            capture_output=True,
        )
        assert non_interactive.returncode == 0, non_interactive.stderr
        assert non_interactive.stdout.splitlines() == ["real-flatpak:install flathub org.example.App"]

    # When rpak is absent, interactive shell cleanly falls back to real flatpak.
    no_rpak_bin = tmp_path / "no-rpak-bin"
    no_rpak_bin.mkdir()
    shutil.copy2(real_flatpak, no_rpak_bin / "flatpak")
    fallback = subprocess.run(
        ["bash", "-ic", f'. "{PROFILE_SH}"\nflatpak --version'],
        env={"PATH": f"{no_rpak_bin}:/usr/bin:/bin", "TERM": "dumb"},
        text=True,
        capture_output=True,
    )
    assert fallback.returncode == 0, fallback.stderr
    assert fallback.stdout.splitlines() == ["real-flatpak:--version"]


@pytest.mark.parametrize(
    "args",
    ["uninstall org.example.App", "remove org.example.App", "-v uninstall org.example.App", "list --app", ""],
)
def test_interactive_flatpak_keeps_stock_behaviour_outside_install_and_update(tmp_path, args):
    """rpak's uninstall adds --delete-data on a terminal; plain `flatpak` must not."""
    for name in ("flatpak", "rpak"):
        stub = tmp_path / name
        stub.write_text(f'#!/bin/sh\necho {name}:"$*"\n', encoding="utf-8")
        stub.chmod(0o755)

    res = subprocess.run(
        ["bash", "--norc", "-ic", f'. "{PROFILE_SH}"\nflatpak {args}'],
        env={"PATH": f"{tmp_path}:/usr/bin:/bin", "TERM": "dumb"},
        text=True,
        capture_output=True,
    )
    assert res.returncode == 0, res.stderr
    assert res.stdout.splitlines() == [f"flatpak:{args}"]


@pytest.mark.parametrize("command", ["install", "update", "upgrade"])
def test_interactive_transactions_go_through_rpak_with_its_exit_status(tmp_path, command):
    rpak = tmp_path / "rpak"
    rpak.write_text('#!/bin/sh\necho rpak:"$*"\nexit 7\n', encoding="utf-8")
    rpak.chmod(0o755)

    res = subprocess.run(
        ["bash", "--norc", "-ic", f'. "{PROFILE_SH}"\nflatpak {command} org.example.App'],
        env={"PATH": f"{tmp_path}:/usr/bin:/bin", "TERM": "dumb"},
        text=True,
        capture_output=True,
    )
    assert res.returncode == 7
    assert res.stdout.splitlines() == [f"rpak:{command} org.example.App"]


def test_fish_snippet_guards_interactive_and_rpak_presence():
    fish = PROFILE_FISH.read_text(encoding="utf-8")
    assert "status is-interactive" in fish
    assert "command -sq rpak" in fish
    assert "case install update upgrade" in fish
    assert "command flatpak $argv" in fish


def test_desktop_contract_and_live_customize_cover_rpak_and_flatpark():
    vde = VDE.read_text(encoding="utf-8")
    for token in ("rpak_not_found", "rpak_contract_missing", "flatpak_replaced_by_rpak", "tunaos-rpak.sh", "tunaos-rpak.fish"):
        assert token in vde

    live = CUSTOMIZE_LIVE.read_text(encoding="utf-8")
    assert "/etc/flatpak/remotes.d/flatpark.flatpakrepo" in live
    assert "flatpak remote-add --system --if-not-exists flatpark" in live


def _run_rpak_contract(root: Path) -> subprocess.CompletedProcess[str]:
    """Run the build-mode rpak check of the desktop contract against an image root."""
    text = VDE.read_text(encoding="utf-8")
    helpers = text[text.index("# contract-helpers: begin") : text.index("# contract-helpers: end")]
    return subprocess.run(
        ["bash", "-c", f"set -euo pipefail\n{helpers}\nrequire_rpak_integration"],
        env={"PATH": "/usr/bin:/bin", "TUNAOS_RPAK_ROOT": str(root)},
        text=True,
        capture_output=True,
    )


RPAK_BIN = "usr/bin/rpak"
RPAK_MARKER = "usr/share/tunaos/experience-contracts/rpak"
RPAK_SNIPPETS = (
    "etc/profile.d/tunaos-rpak.sh",
    "usr/share/fish/vendor_conf.d/tunaos-rpak.fish",
)


def _image_root(root: Path, *paths: str) -> Path:
    root.mkdir(exist_ok=True)
    for path in paths:
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).touch()
    return root


def test_contract_accepts_an_image_published_before_rpak(tmp_path):
    """The sweep and lifecycle jobs mount this script into older images."""
    res = _run_rpak_contract(_image_root(tmp_path / "root"))
    assert res.returncode == 0, res.stderr


@pytest.mark.parametrize("carried", [RPAK_BIN, RPAK_MARKER])
@pytest.mark.parametrize("missing", RPAK_SNIPPETS)
def test_contract_requires_both_snippets_when_the_image_carries_rpak(tmp_path, carried, missing):
    present = [snippet for snippet in RPAK_SNIPPETS if snippet != missing]
    res = _run_rpak_contract(_image_root(tmp_path / "root", carried, *present))
    assert res.returncode != 0
    assert f"missing required path: {tmp_path / 'root' / missing}" in res.stderr


def test_contract_accepts_an_image_with_rpak_and_its_snippets(tmp_path):
    res = _run_rpak_contract(_image_root(tmp_path / "root", RPAK_BIN, RPAK_MARKER, *RPAK_SNIPPETS))
    assert res.returncode == 0, res.stderr


def test_contract_main_flow_runs_the_rpak_check():
    assert re.search(r"^\t\trequire_rpak_integration$", VDE.read_text(encoding="utf-8"), re.M)
