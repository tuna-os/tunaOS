"""A later push builds one Tuna cell per recipe family for a shared input (#5857).

Falsification: reducing by default, dropping a variant-local cell, giving two
representatives one recipe, leaving a booted cell out, or reducing on opened,
reopened, ready_for_review or a `full-matrix` pull request each fail below.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from test_pr_boot_cells import DETECTOR, PR_IMAGES, ROOT, admitted_variants, booted_variants, recipe

REPRESENTATIVES = ["marlin", "yellowfin", "grouper", "flounder", "sailfin", "wolffish"]
SHARED = "build_scripts/lib.sh"


def select(*paths: str, reduced: str | None = "1") -> list[str]:
    env = {k: v for k, v in os.environ.items() if k not in ("TUNA_PR_REDUCED", "TUNA_PR_BASE_SHA")}
    if reduced is not None:
        env["TUNA_PR_REDUCED"] = reduced
    out = subprocess.run(
        ["bash", str(ROOT / ".github/scripts/tuna-pr-build-inputs.sh"), "--variants"],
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


def test_only_a_later_push_without_the_label_is_reduced():
    assert detector_step()["env"]["TUNA_PR_REDUCED"] == (
        "${{ github.event.action == 'synchronize' && "
        "!contains(github.event.pull_request.labels.*.name, 'full-matrix') && '1' || '0' }}"
    )
    trigger = PR_IMAGES[True]["pull_request"]
    assert trigger["types"] == ["opened", "synchronize", "reopened", "ready_for_review"]


def test_the_run_summary_names_the_choice_and_the_cells():
    run = detector_step()["run"]
    assert "GITHUB_STEP_SUMMARY" in run
