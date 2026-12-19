"""tunaOS#5489: niri publish step must run skopeo and cosign from the flake lock, not live nixpkgs.

What shipped: icefish/ci/niri-gpu.sh pushed and signed ghcr.io/tuna-os/icefish:niri
with `nix run nixpkgs#skopeo` and `nix run nixpkgs#cosign`. Nix resolves bare
`nixpkgs#` through the flake registry to live nixpkgs-unstable rather than
flake.lock (run 47268433449 unpacked channels.nixos.org/nixpkgs-unstable/nixexprs.tar.zst
and ran skopeo-1.25.2 while the locked nixpkgs at 1c89083 held skopeo-1.24.1),
exposing REGISTRY_TOKEN and the OIDC signing identity to unpinned channel tools.

What the test holds: icefish/ci/niri-gpu.sh never references the unpinned
`nixpkgs#` flake registry, defines or runs `.#skopeo` and `.#cosign` for the
push and sign commands, and flake.nix exports `skopeo` and `cosign` from the
locked `pkgs` in `packages.${system}`.

Falsification: structural. Replace `.#skopeo` or `.#cosign` in
icefish/ci/niri-gpu.sh with `nixpkgs#skopeo` or `nixpkgs#cosign`, or remove
`skopeo` / `cosign` from `inherit (pkgs) ...` in flake.nix, and the
corresponding test fails.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NIRI_GPU = ROOT / "icefish" / "ci" / "niri-gpu.sh"
FLAKE = ROOT / "flake.nix"


def _code_lines(text: str) -> str:
    return "\n".join(
        line for line in text.splitlines() if not line.lstrip().startswith("#")
    )


def test_niri_gpu_uses_no_unpinned_nixpkgs_registry_ref():
    code = _code_lines(NIRI_GPU.read_text(encoding="utf-8"))
    assert "nixpkgs#" not in code, (
        "icefish/ci/niri-gpu.sh references bare nixpkgs# (resolves live channel, not flake.lock)"
    )


def test_niri_gpu_pins_skopeo_and_cosign_to_local_flake():
    code = _code_lines(NIRI_GPU.read_text(encoding="utf-8"))
    for tool in ("skopeo", "cosign"):
        assert f"nix run .#{tool}" in code, (
            f"icefish/ci/niri-gpu.sh does not run {tool} from the local flake (.#{tool})"
        )


def test_flake_exports_skopeo_and_cosign_from_locked_pkgs():
    code = _code_lines(FLAKE.read_text(encoding="utf-8"))
    m = re.search(r"packages\.\$\{system\}\s*=\s*\{(.*?)\n\s*\};", code, re.S)
    assert m, "flake.nix has no packages.${system} attribute set"
    packages_block = m.group(1)
    inherit_match = re.search(r"inherit\s*\(\s*pkgs\s*\)\s+([^;]+);", packages_block)
    assert inherit_match, "packages.${system} does not inherit tools from pkgs"
    inherited = set(inherit_match.group(1).split())
    assert {"mesa", "skopeo", "cosign"} <= inherited, (
        f"packages.${{system}} inherit (pkgs) missing tools: "
        f"expected mesa, skopeo, cosign; got {sorted(inherited)}"
    )
