"""tunaOS#5887: /etc/bootc-installer/images.json leaves name the root filesystem.

Owner decision (tuna-os/installer#542): the installer now falls back to btrfs
when a catalog leaf names no filesystem, so every EL10 leaf must set
`filesystem` to `xfs` explicitly, and non-EL leaves name `btrfs` (or `ext4`
when a composefs cell declares/measures `ext4` in tunaos.toml /
installer-medium/evidence/images.json).

build_scripts/90-image-info.sh writes the single-leaf catalog with that
explicit `filesystem` key, and build_scripts/checks/verify-installer-catalog.sh
fails when any leaf has no/invalid `filesystem`, when an EL10 leaf is not `xfs`,
or when a non-EL leaf sets `xfs`.

Falsification: behavioural — runs the real 90-image-info.sh and
verify-installer-catalog.sh against EL10, non-EL (including Ubuntu, Debian,
openSUSE, Gentoo, Wolfi, suffixed flavors, and no-tunaos.toml fallback), ext4
composefs, contradicting-declaration, and invalid/missing/mismatched
filesystem fixtures; fails when 90-image-info.sh omits `filesystem`, when
cell_filesystem() lets stale declarations override measured evidence or ignores
build_image=false, or when verify-installer-catalog.sh accepts missing,
invalid, non-xfs EL10, or xfs non-EL leaves.
"""
import copy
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


def _load_config_and_medium():
    spec = importlib.util.spec_from_file_location("c", ROOT / "scripts/lib/tunaos_config.py")
    cfg_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cfg_mod)
    return cfg_mod, cfg_mod.installer_medium_policy()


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


def check(etc_dir, extra_env=None, check_script=CHECK):
    env = {"PATH": "/usr/bin:/bin", "TUNAOS_INSTALLER_ETC": str(etc_dir)}
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        ["bash", str(check_script)],
        env=env,
        capture_output=True,
        text=True,
    )


def fixture(tmp_path, catalog, imgref):
    etc_dir = tmp_path / "etc-bootc-installer"
    etc_dir.mkdir(exist_ok=True)
    (etc_dir / "recipe.json").write_text(json.dumps({"imgref": imgref}))
    (etc_dir / "images.json").write_text(json.dumps({"fallback_flatpaks": [], **catalog}))
    return etc_dir


def _evidence_record(cell, filesystem, os_release="ID=fedora\n"):
    return {
        "cell": cell,
        "image": "example.invalid/x",
        "digest": "sha256:" + "0" * 64,
        "read": "2026-12-20",
        "facts": {"os_release": os_release},
        "probe": {"bootloader": "systemd", "composeFsBackend": "true", "filesystem": filesystem},
    }


@pytest.mark.parametrize(
    "variant,flavor,flag",
    [
        ("albacore", "gnome", "IS_ALMALINUX"),
        ("yellowfin", "kde", "IS_ALMALINUXKITTEN"),
        ("skipjack", "cosmic", "IS_CENTOS"),
        ("yellowfin", "gnome-hwe", "IS_ALMALINUXKITTEN"),
        ("albacore", "kde-nvidia", "IS_ALMALINUX"),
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
        ("bonito", "gnome-hwe", "IS_FEDORA", "btrfs"),
        ("bonito", "kde-nvidia", "IS_FEDORA", "btrfs"),
        ("wahoo", "gnome", "IS_ELN", "btrfs"),
        ("hummingbird", "gnome", "IS_HUMMINGBIRD", "btrfs"),
        ("marlin", "gnome", "IS_ARCH", "ext4"),
        ("marlin", "kde-nvidia", "IS_ARCH", "ext4"),
        ("grouper", "gnome", "IS_UBUNTU", "ext4"),
        ("stingray", "gnome", "IS_UBUNTU", "btrfs"),
        ("flounder", "kde", "IS_DEBIAN", "ext4"),
        ("flounder", "kde-nvidia", "IS_DEBIAN", "ext4"),
        ("flounder-sid", "xfce", "IS_DEBIAN", "ext4"),
        ("sailfin", "gnome", "IS_OPENSUSE", "ext4"),
        ("guppy", "gnome", "IS_GENTOO", "ext4"),
        ("guppy", "tuna", "IS_GENTOO", "btrfs"),
        ("wolffish", "gnome", "IS_WOLFI", "ext4"),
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


@pytest.mark.parametrize(
    "variant,flavor,flag,base_image,expected_fs",
    [
        ("albacore", "gnome", "IS_ALMALINUX", "quay.io/almalinuxorg/almalinux-bootc:10", "xfs"),
        ("albacore", "gnome", "IS_FEDORA", "quay.io/almalinuxorg/almalinux-bootc:10", "xfs"),
        ("bonito", "niri", "IS_FEDORA", "quay.io/fedora/fedora-bootc:43", "btrfs"),
        ("grouper", "gnome", "IS_UBUNTU", "docker.io/library/ubuntu:noble", "btrfs"),
        ("wahoo", "gnome", "IS_ELN", "registry.fedoraproject.org/eln-bootc:latest", "btrfs"),
        ("hummingbird", "gnome", "IS_HUMMINGBIRD", "quay.io/hummingbird-bootc/fedora:latest", "btrfs"),
    ],
    ids=[
        "env-el10",
        "base-image-el10",
        "env-fedora",
        "env-ubuntu",
        "env-eln",
        "env-hummingbird",
    ],
)
def test_no_tunaos_toml_fallback_in_90_image_info(
    tmp_path, variant, flavor, flag, base_image, expected_fs
):
    image = built_image(tmp_path, variant, flavor, flag)
    image.env["BASE_IMAGE"] = base_image
    (image.context / "tunaos.toml").unlink()
    image.info()
    leaf = catalog_of(image)["images"][0]
    assert leaf["filesystem"] == expected_fs
    result = check(
        image.root / "etc/bootc-installer",
        extra_env={flag: "true", "BASE_IMAGE": base_image},
        check_script=image.context / "build_scripts/checks/verify-installer-catalog.sh",
    )
    assert result.returncode == 0, result.stderr


def test_declared_ext4_composefs_cell_keeps_ext4():
    cfg_mod, medium = _load_config_and_medium()
    primary = cfg_mod.load(ROOT / "tunaos.toml")
    assert medium.cell_filesystem(primary, "tromso:kde") == "ext4"
    assert medium.cell_filesystem(primary, "ohio:tuna") == "ext4"
    assert medium.cell_filesystem(primary, "snapper:gnome") == "ext4"
    assert medium.cell_filesystem(primary, "bonito:gnome") == "btrfs"
    assert medium.cell_filesystem(primary, "albacore:gnome") == "xfs"


def test_cell_filesystem_prefers_evidence_allows_only_btrfs_to_ext4_and_respects_build_image():
    cfg_mod, medium = _load_config_and_medium()
    primary = copy.deepcopy(cfg_mod.load(ROOT / "tunaos.toml"))

    # Measured btrfs + declared ext4 is the one allowed override.
    btrfs_to_ext4 = copy.deepcopy(primary)
    btrfs_to_ext4["installer_medium"]["cells"] = [
        {"cell": "bonito:gnome", "filesystem": "ext4", "reason": "test"}
    ]
    assert (
        medium.cell_filesystem(
            btrfs_to_ext4,
            "bonito:gnome",
            evidence={"bonito:gnome": _evidence_record("bonito:gnome", "btrfs")},
        )
        == "ext4"
    )

    # Measured ext4 + declared btrfs contradicts evidence and must raise MediumError,
    # matching resolve() instead of letting a stale declaration win.
    ext4_to_btrfs = copy.deepcopy(primary)
    ext4_to_btrfs["installer_medium"]["cells"] = [
        {"cell": "marlin:gnome", "filesystem": "btrfs", "reason": "stale"}
    ]
    with pytest.raises(medium.MediumError, match="contradicts the image evidence"):
        medium.cell_filesystem(
            ext4_to_btrfs,
            "marlin:gnome",
            evidence={"marlin:gnome": _evidence_record("marlin:gnome", "ext4", "ID=arch\n")},
        )

    # build_image = false ignores stale evidence and returns the base fallback.
    assert (
        medium.cell_filesystem(
            primary,
            "flounder:gnome",
            evidence={"flounder:gnome": _evidence_record("flounder:gnome", "ext4", "ID=debian\n")},
        )
        == "btrfs"
    )

    el10_unbuilt = copy.deepcopy(primary)
    next(f for f in el10_unbuilt["variants"]["albacore"]["flavors"] if f["id"] == "gnome")[
        "build_image"
    ] = False
    assert (
        medium.cell_filesystem(
            el10_unbuilt,
            "albacore:gnome",
            evidence={"albacore:gnome": _evidence_record("albacore:gnome", "ext4", "ID=almalinux\n")},
        )
        == "xfs"
    )


@pytest.mark.parametrize(
    "imgref,fs",
    [
        ("ghcr.io/tuna-os/albacore:gnome", "xfs"),
        ("ghcr.io/tuna-os/bonito:niri", "btrfs"),
        ("ghcr.io/tuna-os/marlin:gnome", "ext4"),
        ("ghcr.io/tuna-os/grouper:gnome", "ext4"),
        ("ghcr.io/tuna-os/flounder:kde", "ext4"),
        ("ghcr.io/tuna-os/sailfin:gnome", "ext4"),
        ("ghcr.io/tuna-os/guppy:gnome", "ext4"),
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
            "ghcr.io/tuna-os/bonito:niri",
            {"name": "Bonito", "imgref": "ghcr.io/tuna-os/bonito:niri", "filesystem": "zfs"},
            "zfs",
        ),
        (
            "ghcr.io/tuna-os/albacore:gnome",
            {"name": "Albacore", "imgref": "ghcr.io/tuna-os/albacore:gnome", "filesystem": "zfs"},
            "zfs",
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
        (
            "ghcr.io/tuna-os/almalinux:gnome",
            {"name": "Albacore", "imgref": "ghcr.io/tuna-os/almalinux:gnome", "filesystem": "btrfs"},
            "xfs",
        ),
        (
            "ghcr.io/tuna-os/bonito:niri",
            {"name": "Bonito", "imgref": "ghcr.io/tuna-os/bonito:niri", "filesystem": "xfs"},
            "non-EL",
        ),
        (
            "ghcr.io/tuna-os/marlin:gnome",
            {"name": "Marlin", "imgref": "ghcr.io/tuna-os/marlin:gnome", "filesystem": "xfs"},
            "non-EL",
        ),
        (
            "ghcr.io/tuna-os/grouper:gnome",
            {"name": "Grouper", "imgref": "ghcr.io/tuna-os/grouper:gnome", "filesystem": "xfs"},
            "non-EL",
        ),
        (
            "ghcr.io/tuna-os/flounder:kde",
            {"name": "Flounder", "imgref": "ghcr.io/tuna-os/flounder:kde", "filesystem": "xfs"},
            "non-EL",
        ),
        (
            "ghcr.io/tuna-os/sailfin:gnome",
            {"name": "Sailfin", "imgref": "ghcr.io/tuna-os/sailfin:gnome", "filesystem": "xfs"},
            "non-EL",
        ),
        (
            "ghcr.io/tuna-os/guppy:gnome",
            {"name": "Guppy", "imgref": "ghcr.io/tuna-os/guppy:gnome", "filesystem": "xfs"},
            "non-EL",
        ),
        (
            "ghcr.io/tuna-os/fedora:niri",
            {"name": "Bonito", "imgref": "ghcr.io/tuna-os/fedora:niri", "filesystem": "xfs"},
            "non-EL",
        ),
    ],
    ids=[
        "non-el-missing-filesystem",
        "el10-missing-filesystem",
        "empty-filesystem",
        "non-el-invalid-zfs",
        "el10-invalid-zfs",
        "albacore-btrfs",
        "yellowfin-ext4",
        "skipjack-btrfs",
        "almalinux-alias-btrfs",
        "bonito-xfs",
        "marlin-xfs",
        "grouper-xfs",
        "flounder-xfs",
        "sailfin-xfs",
        "guppy-xfs",
        "fedora-alias-xfs",
    ],
)
def test_verify_installer_catalog_rejects_invalid_or_mismatched_filesystem(
    tmp_path, imgref, leaf, expected_err
):
    etc_dir = fixture(tmp_path, {"images": [leaf]}, imgref=imgref)
    result = check(etc_dir)
    assert result.returncode != 0
    assert "TUNAOS_INSTALLER_CATALOG_FAIL" in result.stdout
    assert expected_err in result.stderr


@pytest.mark.parametrize(
    "extra_env,fs,should_pass,expected_err",
    [
        (
            {"IS_ALMALINUX": "true", "BASE_IMAGE": "quay.io/almalinuxorg/almalinux-bootc:10"},
            "xfs",
            True,
            "",
        ),
        (
            {"IS_ALMALINUX": "true", "BASE_IMAGE": "quay.io/almalinuxorg/almalinux-bootc:10"},
            "btrfs",
            False,
            "xfs",
        ),
        (
            {"IS_FEDORA": "true", "BASE_IMAGE": "quay.io/fedora/fedora-bootc:43"},
            "btrfs",
            True,
            "",
        ),
        (
            {"IS_FEDORA": "true", "BASE_IMAGE": "quay.io/fedora/fedora-bootc:43"},
            "xfs",
            False,
            "non-EL",
        ),
        (
            {"IS_HUMMINGBIRD": "true", "IS_RHEL": "true", "BASE_IMAGE": "quay.io/hummingbird-bootc/fedora:latest"},
            "xfs",
            False,
            "non-EL",
        ),
        (
            {"IS_ELN": "true", "IS_RHEL": "true", "BASE_IMAGE": "registry.fedoraproject.org/eln-bootc:latest"},
            "xfs",
            False,
            "non-EL",
        ),
    ],
    ids=[
        "fork-el10-xfs-ok",
        "fork-el10-btrfs-fail",
        "fork-non-el-btrfs-ok",
        "fork-non-el-xfs-fail",
        "fork-hummingbird-xfs-fail",
        "fork-eln-xfs-fail",
    ],
)
def test_verify_installer_catalog_env_paths_for_fork_imgref(
    tmp_path, extra_env, fs, should_pass, expected_err
):
    imgref = "ghcr.io/acme/customfish:gnome"
    etc_dir = fixture(
        tmp_path,
        {"images": [{"name": "Customfish", "imgref": imgref, "filesystem": fs}]},
        imgref=imgref,
    )
    result = check(etc_dir, extra_env=extra_env)
    if should_pass:
        assert result.returncode == 0, result.stderr
        assert "TUNAOS_INSTALLER_CATALOG_OK" in result.stdout
    else:
        assert result.returncode != 0
        assert "TUNAOS_INSTALLER_CATALOG_FAIL" in result.stdout
        assert expected_err in result.stderr


def test_verify_installer_catalog_base_image_el10_without_tunaos_toml(tmp_path):
    imgref = "ghcr.io/acme/customfish:gnome"
    etc_dir = fixture(
        tmp_path,
        {"images": [{"name": "Customfish", "imgref": imgref, "filesystem": "btrfs"}]},
        imgref=imgref,
    )
    isolated = tmp_path / "isolated-check/build_scripts/checks/verify-installer-catalog.sh"
    isolated.parent.mkdir(parents=True)
    shutil.copy2(CHECK, isolated)
    result = check(
        etc_dir,
        extra_env={"BASE_IMAGE": "quay.io/almalinuxorg/almalinux-bootc:10"},
        check_script=isolated,
    )
    assert result.returncode != 0
    assert "TUNAOS_INSTALLER_CATALOG_FAIL" in result.stdout
    assert "xfs" in result.stderr
