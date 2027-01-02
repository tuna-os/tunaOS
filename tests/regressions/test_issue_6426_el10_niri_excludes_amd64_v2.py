"""tunaOS#6426: EL10 `niri` flavors must not schedule `linux/amd64/v2`.

Run 53216802327 failed `yellowfin / niri / linux-amd64-v2` with `missing
required command: niri` and skipped signing and promotion. Commit 0a5ca00de
moved `niri` into the `tunaos-niri-tools` companion repo (`arch = "x86_64"`,
the x86-64-v3 build), and `_td_companion_serves` in
build_scripts/desktop/install-desktop.sh skips such a repo on x86_64_v2. This
test holds that no EL10 niri flavor whose desktop depends on an `x86_64`
companion repo lists `linux/amd64/v2`.

Falsification: structural. Remove `platforms` from the yellowfin `niri` flavor
in tunaos.toml (it then inherits `linux/amd64/v2` from the variant) and this
test fails.
"""
from __future__ import annotations

import pathlib
import tomllib

ROOT = pathlib.Path(__file__).resolve().parents[2]
CFG = tomllib.loads((ROOT / "tunaos.toml").read_text())
V2 = "linux/amd64/v2"
EL10_NIRI_VARIANTS = ("yellowfin", "albacore")


def _niri_needs_x86_64_only_repo() -> bool:
    repos = CFG["desktops"]["niri"]["packages"]["el10"]["repos"]
    return any(r.get("arch") == "x86_64" for r in repos)


def test_el10_niri_flavors_do_not_schedule_amd64_v2():
    assert _niri_needs_x86_64_only_repo()
    checked = 0
    for name in EL10_NIRI_VARIANTS:
        variant = CFG["variants"][name]
        for flavor in variant["flavors"]:
            if flavor["id"] not in ("niri", "niri-hwe"):
                continue
            platforms = flavor.get("platforms", variant.get("platforms", []))
            assert V2 not in platforms, f"{name}:{flavor['id']} schedules {V2}"
            checked += 1
    assert checked == 4
