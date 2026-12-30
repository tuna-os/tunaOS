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
    paths = re.findall(r"icefish\.baseContract\s*=\s*\./([^;\s]+)\s*;", flake)
    assert paths, "flake.nix sets no icefish.baseContract"
    assert all((ROOT / p).resolve() == (CHECKS / "verify-base-contract.sh").resolve() for p in paths)

    # verify-branding.sh resolves verify-branding-runtime.sh and
    # verify-branding-<desktop>.sh next to `readlink -f "$BASH_SOURCE"`, so all
    # of them must be staged in the same Nix store directory.
    bundle = re.search(
        r"brandingChecks\s*=\s*lib\.fileset\.toSource\s*\{(?P<body>.*?)\n\s*\};",
        flake,
        re.S,
    )
    assert bundle, "flake.nix does not stage brandingChecks with lib.fileset.toSource"
    needed = [
        "verify-branding.sh",
        "verify-branding-runtime.sh",
        "verify-branding-gnome.sh",
        "verify-branding-kde.sh",
        "verify-branding-niri.sh",
        "verify-branding-cosmic.sh",
        "verify-branding-xfce.sh",
        "verify-branding-pantheon.sh",
    ]
    for name in needed:
        assert f"./build_scripts/checks/{name}" in bundle.group("body"), (
            f"brandingChecks misses {name}"
        )
        assert (CHECKS / name).is_file(), name
    assert re.search(
        r'brandingContract\s*=\s*"\$\{brandingChecks\}/build_scripts/checks/verify-branding\.sh"\s*;',
        flake,
    ), "flake.nix does not point brandingContract at brandingChecks/build_scripts/checks/verify-branding.sh"
    assert re.search(r"icefish\.brandingContract\s*=\s*brandingContract\s*;", flake), (
        "flake.nix does not set icefish.brandingContract = brandingContract"
    )


def test_install_boot_installs_all_three_contracts():
    vm_test = (ROOT / "icefish/tests/install-boot.nix").read_text()
    # One `icefish = { inherit ...; }` set carries them (tunaOS#5487).
    node = re.search(r"\bicefish\s*=\s*\{\s*inherit\b(?P<names>[^;]*);", vm_test)
    assert node, "install-boot.nix sets no icefish options on nodes.machine"
    for opt in ("desktopContract", "brandingContract", "baseContract"):
        assert opt in node.group("names").split(), (
            f"install-boot.nix does not set icefish.{opt} on nodes.machine"
        )

    flake = (ROOT / "flake.nix").read_text()
    calls = re.findall(
        r'import "\$\{ice\}/tests/install-boot\.nix"\s*\{(?P<args>.*?)\n\s*\}',
        flake,
        re.S,
    )
    assert len(calls) >= 2, f"expected >=2 install-boot.nix imports in flake.nix, got {len(calls)}"
    for i, args in enumerate(calls):
        for opt in ("desktopContract", "brandingContract", "baseContract"):
            has_attr = re.search(rf"\b{opt}\s*=", args)
            has_inherit = re.search(rf"\binherit\b[^;]*\b{opt}\b", args)
            assert has_attr or has_inherit, (
                f"flake.nix install-boot.nix call #{i + 1} does not pass {opt}"
            )


def test_vm_test_runs_installed_checkers():
    t = (ROOT / "icefish/tests/install-boot.nix").read_text()
    session_guard = re.search(
        r"\$\{lib\.optionalString\s*\(session != null\)\s*''(?P<body>.*?)''\}",
        t,
        re.S,
    )
    assert session_guard, "install-boot.nix missing session != null guard"
    session_body = session_guard.group("body")
    outside_session = t[: session_guard.start()] + t[session_guard.end() :]

    assert "bash /etc/${brand.projectId}/verify-desktop-experience ${flavor} --runtime" in session_body
    for name in ("verify-branding", "verify-base-contract"):
        cmd = f"bash /etc/${{brand.projectId}}/{name} --runtime"
        assert cmd not in session_body, f"{name} must not be gated on session != null"
        assert cmd in outside_session, f"{name} must run outside session != null (including base)"
