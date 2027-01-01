"""A later push builds one Tuna cell per recipe family for a shared input (#5857).

Falsification: reducing by default, dropping a variant-local cell, giving two
representatives one recipe, leaving a booted cell out, or reducing on opened,
reopened, ready_for_review or a `full-matrix` pull request each fail below.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from test_pr_boot_cells import DETECTOR, PR_IMAGES, ROOT, admitted_variants, booted_variants, recipe

REPRESENTATIVES = ["marlin", "yellowfin", "grouper", "flounder", "sailfin", "wolffish"]
SHARED = "build_scripts/lib.sh"


def select(
    *paths: str, reduced: str | None = "1", root: Path = ROOT, base: str | None = None
) -> list[str]:
    env = {k: v for k, v in os.environ.items() if k not in ("TUNA_PR_REDUCED", "TUNA_PR_BASE_SHA")}
    if reduced is not None:
        env["TUNA_PR_REDUCED"] = reduced
    if base is not None:
        env["TUNA_PR_BASE_SHA"] = base
    out = subprocess.run(
        ["bash", str(root / ".github/scripts/tuna-pr-build-inputs.sh"), "--variants"],
        input="".join(f"{p}\n" for p in paths), env=env, capture_output=True, text=True, check=True,
    ).stdout
    return json.loads(out)


def in_order(*variants: str) -> list[str]:
    return [v for v in admitted_variants() if v in variants]


def test_a_shared_input_selects_the_representatives():
    assert select(SHARED) == in_order(*REPRESENTATIVES)


@pytest.mark.parametrize(
    ("local", "added"),
    [
        ("system_files_overrides/bonito/etc/x", ["bonito", "bonito-rawhide"]),
        ("Containerfile.gentoo", ["guppy"]),
        ("Containerfile.ubuntu", ["grouper", "stingray"]),
    ],
)
def test_variant_local_cells_join_the_representatives_in_either_path_order(local, added):
    expected = in_order(*REPRESENTATIVES, *added)
    assert select(SHARED, local) == select(local, SHARED) == expected


@pytest.mark.parametrize(
    "paths",
    [("Containerfile.debian",), ("system_files_overrides/bonito/etc/x",), ("docs/x.md",)],
)
def test_variant_local_and_unrelated_selections_do_not_change(paths):
    assert select(*paths) == select(*paths, reduced=None)


@pytest.mark.parametrize("reduced", [None, "0", ""])
def test_the_default_is_the_full_matrix(reduced):
    assert select(SHARED, reduced=reduced) == [v for v in admitted_variants() if v != "guppy"]


def test_each_representative_is_a_distinct_recipe_and_covers_every_family():
    recipes = [recipe(v) for v in select(SHARED)]
    assert len(recipes) == len(set(recipes))
    assert set(recipes) == {recipe(v) for v in admitted_variants() if v != "guppy"}


def test_every_booted_cell_is_a_representative():
    assert set(booted_variants()) <= set(select(SHARED))
    assert "TUNA_PR_REDUCED" in DETECTOR


def detector_step() -> dict:
    steps = PR_IMAGES["jobs"]["tuna_build_inputs"]["steps"]
    return next(s for s in steps if s.get("id") == "filter")


def test_a_later_push_or_a_queue_entry_without_the_label_is_reduced():
    assert detector_step()["env"]["TUNA_PR_REDUCED"] == (
        "${{ (github.event_name == 'merge_group' || github.event.action == 'synchronize') && "
        "!contains(github.event.pull_request.labels.*.name, 'full-matrix') && '1' || '0' }}"
    )
    trigger = PR_IMAGES[True]["pull_request"]
    assert trigger["types"] == ["opened", "synchronize", "reopened", "ready_for_review"]


def test_the_run_summary_names_the_choice_and_the_cells():
    run = detector_step()["run"]
    assert "GITHUB_STEP_SUMMARY" in run


def _git(cwd: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *args],
        cwd=cwd, text=True, stderr=subprocess.DEVNULL,
    ).strip()


BASE_CONFIG = (
    '[project]\nname = "TunaOS"\n'
    '[tuna_rollout.albacore]\nstatus = "admitted"\n'
    + "".join(
        f'[variants.{v}]\nweekly_flavors = ["gnome"]\n'
        for v in ("yellowfin", "albacore", "bonito", "guppy")
    )
)


@pytest.fixture
def repo(tmp_path):
    """A throwaway checkout holding the selector, its helper and a base commit."""
    for rel in (
        ".github/scripts/tuna-pr-build-inputs.sh",
        ".github/scripts/tunaos-config-scope.py",
        "scripts/lib/tunaos_config.py",
    ):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, tmp_path / rel)
    shutil.copytree(ROOT / "scripts/lib/_vendor", tmp_path / "scripts/lib/_vendor")
    (tmp_path / "tunaos.toml").write_text(BASE_CONFIG)
    (tmp_path / "image-versions.yaml").write_text("images: []\n")
    _git(tmp_path, "init")
    _git(tmp_path, "add", "tunaos.toml", "image-versions.yaml")
    _git(tmp_path, "commit", "-qm", "base")
    return tmp_path, _git(tmp_path, "rev-parse", "HEAD")


def add_flavor(variant: str) -> tuple[str, str]:
    table = f"[variants.{variant}]\nweekly_flavors = "
    return table + '["gnome"]', table + '["gnome", "kde"]'


@pytest.mark.parametrize(
    ("edits", "added"),
    [
        # A list item added: the helper cannot prove the edit local.
        ([add_flavor("bonito")], ["bonito"]),
        ([add_flavor("albacore"), add_flavor("bonito")], ["albacore", "bonito"]),
        # A variant edit next to a shared edit.
        ([add_flavor("bonito"), ('"TunaOS"', '"Fork"')], ["bonito"]),
        ([('"gnome"]\n[variants.bonito]', '"kde"]\n[variants.bonito]'), ('"TunaOS"', '"Fork"')], ["albacore"]),
        # The variant's rollout record, and a variant table that is new.
        ([('status = "admitted"', 'status = "unsupported"')], ["albacore"]),
        ([("[variants.guppy]", '[variants.skipjack]\nweekly_flavors = []\n[variants.guppy]')], ["skipjack"]),
        ([add_flavor("guppy")], ["guppy"]),
    ],
)
def test_a_changed_variant_table_is_built_on_a_later_push(repo, edits, added):
    root, base = repo
    text = BASE_CONFIG
    for old, new in edits:
        assert old in text
        text = text.replace(old, new)
    (root / "tunaos.toml").write_text(text)
    assert select("tunaos.toml", root=root, base=base) == in_order(*REPRESENTATIVES, *added)


@pytest.mark.parametrize("path", ["tunaos.toml", "image-versions.yaml"])
@pytest.mark.parametrize("base", [None, "0" * 40])
def test_an_unreadable_base_is_never_reduced(repo, path, base):
    root, _ = repo
    full = select(path, root=root, base=base, reduced=None)
    assert set(full) >= {v for v in admitted_variants() if v != "guppy"}
    # Neither path order, nor a second shared input, may narrow it again.
    assert select(path, SHARED, root=root, base=base) == full
    assert select(SHARED, path, root=root, base=base) == full


def test_an_unparsable_config_is_never_reduced(repo):
    root, base = repo
    (root / "tunaos.toml").write_text(BASE_CONFIG + "invalid TOML [")
    assert select("tunaos.toml", root=root, base=base) == admitted_variants()


@pytest.mark.parametrize(
    ("path", "variant"),
    [
        ("system_files/usr/share/backgrounds/tunaos/bonito.jpg", "bonito"),
        ("system_files/usr/share/tunaos/fastfetch/albacore.logo.json", "albacore"),
        ("system_files/usr/share/tunaos/lettermarks/bonito-rawhide-dark.svg", "bonito-rawhide"),
        ("system_files/usr/share/tunaos/logos/hummingbird.svg", "hummingbird"),
    ],
)
def test_a_file_named_for_a_variant_builds_that_variant(path, variant):
    assert (ROOT / path).is_file()
    assert select(path) == in_order(*REPRESENTATIVES, variant)
    assert select(path, reduced=None) == select(SHARED, reduced=None)


BRANDING_DIRS = [
    "system_files/usr/share/backgrounds/tunaos",
    "system_files/usr/share/tunaos/fastfetch",
    "system_files/usr/share/tunaos/lettermarks",
    "system_files/usr/share/tunaos/logos",
]


def test_a_later_push_never_builds_a_cell_the_full_set_leaves_out():
    """Includes guppy's own branding: no shared input builds guppy."""
    paths = [f"{d}/{p.name}" for d in BRANDING_DIRS for p in (ROOT / d).iterdir()]
    assert any("/guppy" in path for path in paths)
    for path in paths:
        assert set(select(path)) <= set(select(path, reduced=None)), path


@pytest.mark.parametrize("directory", BRANDING_DIRS)
@pytest.mark.parametrize("name", [".gitkeep", ".DS_Store", "tunaos-default.jpg", "README"])
def test_a_branding_file_named_for_no_variant_selects_the_representatives(directory, name):
    assert select(f"{directory}/{name}") == in_order(*REPRESENTATIVES)


@pytest.mark.parametrize(
    ("name", "variant"),
    [
        # select-wallpaper.sh and verify-branding-kde.sh read these names.
        ("bonito-kde.jpg", "bonito"),
        ("albacore-anime.jpg", "albacore"),
        ("bonito-rawhide-gnome.jpg", "bonito-rawhide"),
        ("flounder-sid-xfce.jpg", "flounder-sid"),
    ],
)
def test_a_desktop_wallpaper_builds_its_variant(name, variant):
    assert select(f"{BRANDING_DIRS[0]}/{name}") == in_order(*REPRESENTATIVES, variant)
