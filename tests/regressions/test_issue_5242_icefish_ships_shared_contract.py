"""tunaOS#5242: the NixOS image must run the shared desktop contract checker.

#5265 taught build_scripts/checks/verify-desktop-experience.sh to resolve
/usr paths through the NixOS system profile. The NixOS image (icefish) did
not run that file: it installed icefish/vendor/verify-desktop-experience.sh,
a copy frozen at the checker's state before #5265 (git blob c7fbaab7, the
pre-image of 45f50765). So the one base the fix was for kept the FHS-only
checker, and nothing tied the copy to the original.

The image now installs the shared file through icefish.desktopContract, which
flake.nix sets from this tree. This test holds that wiring and that no fork of
a shared checker lives under icefish/ again.

Falsification: structural -- reverting the change restores
icefish/vendor/verify-desktop-experience.sh (test_no_checker_fork_under_icefish
goes red) and removes icefish.desktopContract from flake.nix
(test_flake_installs_the_shared_checker goes red).
"""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
CHECKS = ROOT / "build_scripts/checks"
SHARED = CHECKS / "verify-desktop-experience.sh"


def test_no_checker_fork_under_icefish():
    shared = {p.name: p.read_bytes() for p in CHECKS.glob("*.sh")}
    forks = [
        str(p.relative_to(ROOT))
        for p in (ROOT / "icefish").rglob("*")
        if p.is_file() and (p.name in shared or p.read_bytes() in shared.values())
    ]
    assert not forks, f"copies of build_scripts/checks under icefish/: {forks}"


def test_flake_installs_the_shared_checker():
    flake = (ROOT / "flake.nix").read_text()
    paths = re.findall(r"icefish\.desktopContract\s*=\s*\./([^;\s]+)\s*;", flake)
    assert paths, "flake.nix sets no icefish.desktopContract"
    assert all((ROOT / p).resolve() == SHARED.resolve() for p in paths), paths


def test_module_installs_the_option_not_a_path():
    module = (ROOT / "icefish/modules/icefish-base.nix").read_text()
    assert "cfg.desktopContract" in module
    assert "../vendor/" not in module


def test_flake_installs_branding_and_base_checkers():
    flake = (ROOT / "flake.nix").read_text()
    for opt, name in (
        ("brandingContract", "verify-branding.sh"),
        ("baseContract", "verify-base-contract.sh"),
    ):
        paths = re.findall(rf"icefish\.{opt}\s*=\s*\./([^;\s]+)\s*;", flake)
        assert paths, f"flake.nix sets no icefish.{opt}"
        assert all((ROOT / p).resolve() == (CHECKS / name).resolve() for p in paths)


def test_vm_test_runs_installed_checkers():
    t = (ROOT / "icefish/tests/install-boot.nix").read_text()
    for name in ("verify-branding", "verify-base-contract"):
        assert f"bash /etc/${{brand.projectId}}/{name} --runtime" in t
