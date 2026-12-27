"""tunaOS#5887: /etc/bootc-installer/images.json leaves name the root filesystem.

Owner decision (tuna-os/installer#542): the installer now falls back to btrfs
when a catalog leaf names no filesystem, so every EL10 leaf must set
`filesystem` to `xfs` explicitly, and non-EL leaves name `btrfs` (or `ext4`
when a composefs cell declares/measures `ext4` in tunaos.toml /
installer-medium/evidence/images.json).

build_scripts/90-image-info.sh writes the single-leaf catalog with that
explicit `filesystem` key, and build_scripts/checks/verify-installer-catalog.sh
fails when any leaf has no `filesystem` or when an EL10 leaf is not `xfs`.

Falsification: behavioural — runs the real 90-image-info.sh and
verify-installer-catalog.sh against EL10, non-EL, ext4 composefs, and
missing-filesystem fixtures; fails on the unfixed tree because 90-image-info.sh
writes no `filesystem` key and verify-installer-catalog.sh accepts leaves with
missing `filesystem` or non-xfs EL10 leaves.
"""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_anime_finalization import Image  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
CHECK = ROOT / "build_scripts/checks/verify-installer-catalog.sh"
STOCK_RECIPE = ROOT / "system_files/etc/bootc-installer/recipe.json"


def built_image(tmp_path, variant, flavor, flag):
    image = Image(tmp_path, variant, flavor)
    flags = {
        f"IS_{base}": "false"
        for base in (
            "FEDORA",
            "HUMMINGBIRD",
            "ELN",
            "RHEL",
            "ALMALINUX",
            "ALMALINUXKITTEN",
            "CENTOS",
            "UBUNTU",
            "DEBIAN",
            "ARCH",
            "OPENSUSE",
            "GENTOO",
            "WOLFI",
        )
    }
    flags[flag] = "true"
    image.env.update(flags, IMAGE_FLAVOR=flavor)
    recipe = image.root / "etc/bootc-installer/recipe.json"
    recipe.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(STOCK_RECIPE, recipe)
    return image


def catalog_of(image):
    return json.loads((image.root / "etc/bootc-installer/images.json").read_text())


def check(etc_dir):
    return subprocess.run(
        ["bash", str(CHECK)],
        env={"PATH": "/usr/bin:/bin", "TUNAOS_INSTALLER_ETC": str(etc_dir)},
        capture_output=True,
        text=True,
    )


def fixture(tmp_path, catalog, imgref):
    etc_dir = tmp_path / "etc-bootc-installer"
    etc_dir.mkdir(exist_ok=True)
    (etc_dir / "recipe.json").write_text(json.dumps({"imgref": imgref}))
    (etc_dir / "images.json").write_text(json.dumps({"fallback_flatpaks": [], **catalog}))
    return etc_dir


@pytest.mark.parametrize(
    "variant,flavor,flag",
    [
        ("albacore", "gnome", "IS_ALMALINUX"),
        ("yellowfin", "kde", "IS_ALMALINUXKITTEN"),
        ("skipjack", "cosmic", "IS_CENTOS"),
    ],
)
def test_el10_build_writes_xfs_on_catalog_leaf(tmp_path, variant, flavor, flag):
    image = built_image(tmp_path, variant, flavor, flag)
    image.info()
    leaf = catalog_of(image)["images"][0]
    assert leaf["filesystem"] == "xfs"
    assert check(image.root / "etc/bootc-installer").returncode == 0


@pytest.mark.parametrize(
    "variant,flavor,flag,expected_fs",
    [
        ("bonito", "niri", "IS_FEDORA", "btrfs"),
        ("wahoo", "gnome", "IS_ELN", "btrfs"),
        ("hummingbird", "gnome", "IS_HUMMINGBIRD", "btrfs"),
        ("marlin", "gnome", "IS_ARCH", "ext4"),
    ],
)
def test_non_el_build_writes_expected_filesystem_on_catalog_leaf(
    tmp_path, variant, flavor, flag, expected_fs
):
    image = built_image(tmp_path, variant, flavor, flag)
    image.info()
    leaf = catalog_of(image)["images"][0]
    assert leaf["filesystem"] == expected_fs
    assert check(image.root / "etc/bootc-installer").returncode == 0


def test_declared_ext4_composefs_cell_keeps_ext4():
    spec = importlib.util.spec_from_file_location("c", ROOT / "scripts/lib/tunaos_config.py")
    cfg_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cfg_mod)
    medium = cfg_mod.installer_medium_policy()
    primary = cfg_mod.load(ROOT / "tunaos.toml")
    assert medium.cell_filesystem(primary, "tromso:kde") == "ext4"
    assert medium.cell_filesystem(primary, "ohio:tuna") == "ext4"
    assert medium.cell_filesystem(primary, "snapper:gnome") == "ext4"
    assert medium.cell_filesystem(primary, "bonito:gnome") == "btrfs"
    assert medium.cell_filesystem(primary, "albacore:gnome") == "xfs"


@pytest.mark.parametrize(
    "imgref,fs",
    [
        ("ghcr.io/tuna-os/albacore:gnome", "xfs"),
        ("ghcr.io/tuna-os/bonito:niri", "btrfs"),
        ("ghcr.io/tuna-os/marlin:gnome", "ext4"),
    ],
)
def test_verify_installer_catalog_accepts_valid_filesystems(tmp_path, imgref, fs):
    etc_dir = fixture(
        tmp_path,
        {"images": [{"name": "Test", "imgref": imgref, "filesystem": fs}]},
        imgref=imgref,
    )
    result = check(etc_dir)
    assert result.returncode == 0, result.stderr
    assert "TUNAOS_INSTALLER_CATALOG_OK" in result.stdout


@pytest.mark.parametrize(
    "imgref,leaf,expected_err",
    [
        (
            "ghcr.io/tuna-os/bonito:niri",
            {"name": "Bonito", "imgref": "ghcr.io/tuna-os/bonito:niri"},
            "filesystem",
        ),
        (
            "ghcr.io/tuna-os/albacore:gnome",
            {"name": "Albacore", "imgref": "ghcr.io/tuna-os/albacore:gnome"},
            "filesystem",
        ),
        (
            "ghcr.io/tuna-os/bonito:niri",
            {"name": "Bonito", "imgref": "ghcr.io/tuna-os/bonito:niri", "filesystem": ""},
            "filesystem",
        ),
        (
            "ghcr.io/tuna-os/albacore:gnome",
            {"name": "Albacore", "imgref": "ghcr.io/tuna-os/albacore:gnome", "filesystem": "btrfs"},
            "xfs",
        ),
        (
            "ghcr.io/tuna-os/yellowfin:kde",
            {"name": "Yellowfin", "imgref": "ghcr.io/tuna-os/yellowfin:kde", "filesystem": "ext4"},
            "xfs",
        ),
        (
            "ghcr.io/tuna-os/skipjack:cosmic",
            {"name": "Skipjack", "imgref": "ghcr.io/tuna-os/skipjack:cosmic", "filesystem": "btrfs"},
            "xfs",
        ),
    ],
    ids=[
        "non-el-missing-filesystem",
        "el10-missing-filesystem",
        "empty-filesystem",
        "albacore-btrfs",
        "yellowfin-ext4",
        "skipjack-btrfs",
    ],
)
def test_verify_installer_catalog_rejects_missing_or_wrong_el10_filesystem(
    tmp_path, imgref, leaf, expected_err
):
    etc_dir = fixture(tmp_path, {"images": [leaf]}, imgref=imgref)
    result = check(etc_dir)
    assert result.returncode != 0
    assert "TUNAOS_INSTALLER_CATALOG_FAIL" in result.stdout
    assert expected_err in result.stderr
