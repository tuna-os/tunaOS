"""The README's hand-written variant table must list the desktops we build.

That table is the first thing a reader sees, and it is the only part of the
README that is NOT generated: `update-build-status.yml` rewrites the build
status block further down, and never touches this one. So it drifts silently,
and it has -- measured 2026-09-13, ten of fourteen rows disagreed with
`.github/build-config.yml`, in both directions:

    guppy         advertised GNOME, which tunaOS#2451 removed for the GNOME 50
                  floor; omitted XFCE, which it does build
    grouper       advertised Niri, which it has never built
    flounder      advertised COSMIC and Niri, neither built
    flounder-sid  advertised COSMIC and Niri, neither built
    wahoo         omitted COSMIC and KDE
    sailfin       omitted COSMIC
    bonito        omitted XFCE
    skipjack      omitted XFCE
    yellowfin     omitted XFCE
    albacore      omitted XFCE

Advertising a desktop nobody builds is the worse direction: a reader pulls
`ghcr.io/tuna-os/flounder:cosmic` and gets a 404, and nothing in the repo
disagreed with the claim.

The generated block below it is not a substitute. It reports how many cells
are green, per variant -- not which desktops exist -- so a variant can read
`5/5` while the row above it names a flavor that was never built.

`base` is excluded because every variant has one and only the base-centric
rows mention it, and each flavor is reduced to the desktop its
[flavor_metadata] entry names (gnome-hwe, gnome-x13s -> gnome) because the
column lists desktops, not the matrix. Change either convention and this test needs to change with it,
which is the point: the rule becomes explicit instead of remembered.
"""
from __future__ import annotations

import json
import pathlib
import re

import pytest

yaml = pytest.importorskip("yaml")

ROOT = pathlib.Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
CONFIG = ROOT / ".github" / "build-config.yml"
FLAVOR_METADATA = ROOT / "docs" / "iso-builder.flavors.json"


def _desktop_of(flavor_id: str) -> str:
    flavors = json.loads(FLAVOR_METADATA.read_text(encoding="utf-8"))["flavors"]
    desktop = next(entry["desktop"] for entry in flavors if entry["id"] == flavor_id)
    return "base" if desktop == "none" else desktop


def _config_desktops() -> dict[str, set[str]]:
    cfg = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    out = {}
    for v in cfg["variants"]:
        names = {_desktop_of(f["id"]) for f in v["flavors"] if f.get("build_image")}
        names.discard("base")
        out[v["id"]] = names
    return out


def _readme_rows() -> dict[str, set[str]]:
    """The desktop column of each hand-written variant row.

    Parenthetical notes are dropped before splitting on commas -- "GNOME
    (x86_64 only, see note)" is one entry, not two.
    """
    rows = {}
    for line in README.read_text(encoding="utf-8").splitlines():
        m = re.match(r"\|\s*\S+\s+\*\*([A-Za-z ]+?)\*\*\s*\|", line)
        if not m or line.count("|") < 5:
            continue
        variant = m.group(1).strip().lower().replace(" ", "-")
        column = re.sub(r"\([^)]*\)", "", line.split("|")[4])
        names = {t.strip().lower() for t in column.split(",")}
        names -= {"", "base"}
        rows[variant] = names
    return rows


def test_the_table_and_the_config_are_both_readable():
    """Guard both selectors: either coming back empty, or keyed differently,
    would make the assertion below vacuously true (tunaOS#1730)."""
    rows, conf = _readme_rows(), _config_desktops()
    assert rows, "no variant rows parsed out of README.md"
    assert conf, "no variants parsed out of build-config.yml"
    shared = set(rows) & set(conf)
    assert len(shared) >= 10, (
        f"only {sorted(shared)} matched by name; the table's row format or the "
        "config's variant ids moved, so most rows are being skipped silently")


# Variants the README table deliberately has no row for (tunaOS#4759). Before
# this list existed the check below ran only over variants present in BOTH the
# table and the config, so deleting a row made its test vanish instead of fail.
# Add a README row rather than a name here; each entry needs a reason.
NO_ROW_YET = {
    "bonito-rawhide": "Fedora rawhide track of bonito, not in the table",
    "flounder-sid": "Debian sid track of flounder, not in the table",
    "stingray": "dispatch-only Ubuntu interim variant, not in the table",
}


@pytest.mark.parametrize("variant", sorted(_config_desktops()))
def test_a_variant_row_lists_the_desktops_it_builds(variant: str):
    if variant in NO_ROW_YET:
        pytest.skip(f"no README row by design: {NO_ROW_YET[variant]}")
    assert variant in _readme_rows(), (
        f"build-config.yml builds {variant} but README.md's variant table has "
        "no row for it. Add the row, or list it in NO_ROW_YET with a reason.")
    listed = _readme_rows()[variant]
    built = _config_desktops()[variant]
    assert listed == built, (
        f"README's {variant} row lists {sorted(listed) or '[]'} but "
        f"build-config.yml builds {sorted(built) or '[]'}.\n"
        f"  advertised but not built: {sorted(listed - built) or '[]'}  "
        f"(a reader pulling that tag gets a 404)\n"
        f"  built but not advertised: {sorted(built - listed) or '[]'}\n"
        "Update the row, or the flavor list, so the two say the same thing."
    )


def test_the_no_row_list_has_no_stale_entries():
    """An exemption must disappear once its row is added or variant removed."""
    stale = {v for v in NO_ROW_YET
             if v in _readme_rows() or v not in _config_desktops()}
    assert not stale, f"drop from NO_ROW_YET: {sorted(stale)}"
