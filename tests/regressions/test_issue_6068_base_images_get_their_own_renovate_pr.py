"""tunaOS#6068: each variant base image gets its own Renovate PR, never automerged.

All base image digests shared the `all non-major dependencies` PR (#5684), red
from 2026-12-11 to 2026-12-22, so one bad update kept every base image old.

Falsification: delete one variant's rule from renovate.json, or pin a variant
that has no rule in tunaos.toml, and the first test fails. Move the base image
rules above the blanket automerge rule and the automerge test fails.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib.tunaos_config import parse  # noqa: E402

RULES = json.loads((ROOT / "renovate.json").read_text(encoding="utf-8"))["packageRules"]
BASES = {
    name: variant["base_image"]
    for name, variant in parse((ROOT / "tunaos.toml").read_text(encoding="utf-8"))["variants"].items()
    if "@sha256:" in variant["base_image"]
}
PINNED = {name: base.split("@")[0].rsplit(":", 1) for name, base in BASES.items()}


def _value_matches(pattern: str, value: str) -> bool:
    if pattern.startswith("/") and pattern.endswith("/"):
        return re.search(pattern[1:-1], value) is not None
    return pattern == value


def _file_matches(patterns: list[str], path: str) -> bool:
    """`<dir>/**`, or a list of only `!<dir>/**` exclusions, as these rules use."""
    assert all(p.endswith("/**") for p in patterns), patterns
    if all(p.startswith("!") for p in patterns):
        return not any(path.startswith(p[1:-2]) for p in patterns)
    return any(path.startswith(p[:-2]) for p in patterns)


def _resolve(package: str, tag: str, path: str) -> dict:
    """Settings of a docker digest update; a later rule wins, as in Renovate."""
    # What the org throttle preset sets before this file's rules apply.
    settings = {"groupSlug": "all-non-major"}
    for rule in RULES:
        selectors = {k for k in rule if k.startswith("match")}
        if selectors - {
            "matchDatasources", "matchPackageNames", "matchCurrentValue", "matchFileNames", "matchUpdateTypes",
        }:
            continue
        if (
            "docker" in rule.get("matchDatasources", ["docker"])
            and package in rule.get("matchPackageNames", [package])
            and "digest" in rule.get("matchUpdateTypes", ["digest"])
            and _value_matches(rule.get("matchCurrentValue", tag), tag)
            and ("matchFileNames" not in rule or _file_matches(rule["matchFileNames"], path))
        ):
            settings.update({k: v for k, v in rule.items() if not k.startswith("match")})
    return settings


@pytest.mark.parametrize("variant", sorted(PINNED))
def test_a_pinned_variant_base_has_its_own_group(variant: str) -> None:
    settings = _resolve(*PINNED[variant], "tunaos.toml")
    assert settings["groupSlug"] == f"base-image-{variant}"


@pytest.mark.parametrize("variant", sorted(PINNED))
def test_a_base_image_update_never_automerges(variant: str) -> None:
    settings = _resolve(*PINNED[variant], "tunaos.toml")
    assert settings["automerge"] is False
    assert settings["schedule"] == ["before 6am"]
    assert settings["prPriority"] < 0


def test_a_repeated_pin_moves_in_the_same_pr() -> None:
    """Containerfile defaults and image-versions.yaml repeat some of the pins."""
    slug_of = {base.split("@")[1]: f"base-image-{v}" for v, base in BASES.items()}
    repeats = [
        (path, image, tag, digest)
        for path in (
            *sorted(p.name for p in ROOT.glob("Containerfile.*")),
            "snapper/Containerfile",
            "toolchain/Containerfile.debian",
        )
        for image, tag, digest in re.findall(
            r"^ARG \w+=\"?([^\s:\"]+):([^@\s]+)@(sha256:[0-9a-f]{64})", (ROOT / path).read_text(encoding="utf-8"), re.M
        )
    ]
    repeats += [
        ("image-versions.yaml", i["image"], str(i["tag"]), i["digest"])
        for i in yaml.safe_load((ROOT / "image-versions.yaml").read_text(encoding="utf-8"))["images"]
    ]
    matched = 0
    for path, image, tag, digest in repeats:
        if digest in slug_of:
            matched += 1
            assert _resolve(image, tag, path)["groupSlug"] == slug_of[digest], path
    assert matched, "no repeated pin found: the patterns above no longer match the files"


def test_workflow_pins_of_the_same_image_keep_the_general_group() -> None:
    settings = _resolve("cgr.dev/chainguard/wolfi-base", "latest", ".github/workflows/reusable-build-image.yml")
    assert not settings["groupSlug"].startswith("base-image-")
