"""REMOVAL_ADMISSION must match the checked-in evidence records (RFC 017, PR-8; #6677).

One record per variant, docs/removal-evidence/<variant>.json, with one entry per
cell. A variant is admitted only when every flavor and platform it builds has a
cell with its own identity and a `pass` with a run id at every level. `not-run`
is not a pass.
"""
from __future__ import annotations

import copy
import functools
import importlib.util
import json
from pathlib import Path
import re

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("removal_admission_config_under_test", ROOT / "scripts/lib/tunaos_config.py")
config = importlib.util.module_from_spec(spec)
spec.loader.exec_module(config)

RECORDS = ROOT / "docs/removal-evidence"
CELLS = ("yellowfin", "grouper")
LEVELS = ("source-tests", "native-transaction", "image-build", "boot-login", "install-detached-boot", "update", "rollback")
IDENTITY = ("flavor", "platform", "source_commit", "config_sha256", "base_image_digest", "repository_snapshot", "tool_versions")
RESULTS = ("pass", "fail", "not-run")
SHA256 = r"sha256:[0-9a-f]{64}"
IDENTITY_FORMS = {"source_commit": r"[0-9a-f]{40}", "config_sha256": r"[0-9a-f]{64}",
                  "base_image_digest": SHA256, "repository_snapshot": SHA256}
SOURCE = config.load()


def matches(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


@functools.lru_cache(maxsize=None)
def family_of(variant):
    return config.variant_managers(SOURCE, [variant])[variant]


def built_cells(variant):
    """Every (flavor, platform) that a variant-wide removal would reach."""
    entry = SOURCE["variants"][variant]
    return {(flavor["id"], platform) for flavor in entry["flavors"] if flavor["build_image"]
            for platform in flavor.get("platforms", entry["platforms"])}


def cell_gaps(cell, variant):
    identity, levels = cell.get("identity", {}), cell.get("levels", {})
    found = [f"identity.{key}" for key, form in IDENTITY_FORMS.items() if not matches(form, identity.get(key))]
    pair = (identity.get("flavor"), identity.get("platform"))
    if not all(isinstance(value, str) for value in pair) or pair not in built_cells(variant):
        found.append("identity: not a built flavor and platform")
    tools = identity.get("tool_versions")
    if not (isinstance(tools, dict) and family_of(variant) in tools
            and all(matches(r"[0-9][A-Za-z0-9.+~:_-]*", version) for version in tools.values())):
        found.append("identity.tool_versions")
    for name in LEVELS:
        level = levels.get(name, {})
        if level.get("result") != "pass" or not matches(r"[1-9][0-9]*", str(level.get("run_id"))):
            found.append(name)
    return found


def gaps(record, variant):
    """What keeps a record from admitting its variant; empty means admissible."""
    if variant not in SOURCE["variants"]:
        return ["unknown variant"]
    found = []
    if record.get("variant") != variant:
        found.append("variant")
    family = family_of(variant)
    if family not in config.REMOVAL_FAMILIES or record.get("family") != family:
        found.append("family")
    cells = record.get("cells", [])
    for index, cell in enumerate(cells):
        found += [f"cells[{index}].{gap}" for gap in cell_gaps(cell, variant)]
    covered = [(cell.get("identity", {}).get("flavor"), cell.get("identity", {}).get("platform")) for cell in cells]
    found += [f"no evidence for {flavor} {platform}"
              for flavor, platform in sorted(built_cells(variant)) if (flavor, platform) not in covered]
    return found


def load(variant, records=RECORDS):
    return json.loads((records / f"{variant}.json").read_text())


def admission_errors(admission, records=RECORDS):
    errors = []
    for variant, record_id in admission.items():
        if record_id != f"docs/removal-evidence/{variant}.json" or not (records / f"{variant}.json").is_file():
            errors.append(f"{variant}: admission must name its record, docs/removal-evidence/{variant}.json")
        elif found := gaps(load(variant, records), variant):
            errors.append(f"{variant}: not a pass: {', '.join(found)}")
    return errors


def complete_record(variant="yellowfin"):
    def cell(flavor, platform):
        return {"identity": {"flavor": flavor, "platform": platform,
                             "source_commit": "0123456789abcdef0123456789abcdef01234567",
                             "config_sha256": "ab" * 32, "base_image_digest": "sha256:" + "cd" * 32,
                             "repository_snapshot": "sha256:" + "ef" * 32,
                             "tool_versions": {family_of(variant): "4.20.0"}},
                "levels": {name: {"result": "pass", "run_id": "37453199979"} for name in LEVELS}}
    return {"variant": variant, "family": family_of(variant),
            "cells": [cell(*pair) for pair in sorted(built_cells(variant))]}


def test_every_admitted_variant_has_a_record_that_passes_every_level():
    assert admission_errors(config.REMOVAL_ADMISSION) == []


def test_the_cells_of_the_issue_have_records():
    assert all((RECORDS / f"{variant}.json").is_file() for variant in CELLS)


@pytest.mark.parametrize("path", sorted(RECORDS.glob("*.json")), ids=lambda path: path.stem)
def test_every_record_has_the_shape_of_its_variant(path):
    record = json.loads(path.read_text())
    assert set(record) == {"variant", "family", "cells"}
    assert record["variant"] == path.stem and record["family"] == family_of(path.stem)
    assert record["family"] in config.REMOVAL_FAMILIES
    for cell in record["cells"]:
        assert set(cell) == {"identity", "levels"}
        assert set(cell["levels"]) == set(LEVELS) and set(cell["identity"]) == set(IDENTITY)
        assert all(level["result"] in RESULTS and set(level) == {"result", "run_id"}
                   for level in cell["levels"].values())


@pytest.mark.parametrize("variant", CELLS)
def test_a_complete_record_is_admissible(variant):
    assert gaps(complete_record(variant), variant) == []


@pytest.mark.parametrize("name", LEVELS)
@pytest.mark.parametrize("level", [{"result": "not-run", "run_id": None}, {"result": "fail", "run_id": "123"},
                                   {"result": "pass", "run_id": None}, None])
def test_any_level_that_is_not_a_pass_with_a_run_id_blocks(name, level):
    record = complete_record()
    if level is None:
        del record["cells"][0]["levels"][name]
    else:
        record["cells"][0]["levels"][name] = level
    assert gaps(record, "yellowfin") == [f"cells[0].{name}"]


@pytest.mark.parametrize("key", [*IDENTITY_FORMS, "tool_versions"])
@pytest.mark.parametrize("value", [None, "unknown", "not-run", "x", True, ["x"], {"dnf": "unknown"}])
def test_a_placeholder_identity_value_blocks(key, value):
    record = complete_record()
    record["cells"][0]["identity"][key] = value
    assert gaps(record, "yellowfin") == [f"cells[0].identity.{key}"]


@pytest.mark.parametrize("key", ["flavor", "platform"])
@pytest.mark.parametrize("value", [None, "unknown", True, ["x"]])
def test_a_cell_that_the_variant_does_not_build_blocks(key, value):
    record = complete_record()
    record["cells"][0]["identity"][key] = value
    assert "cells[0].identity: not a built flavor and platform" in gaps(record, "yellowfin")


@pytest.mark.parametrize("key, value", [("variant", "bonito"), ("variant", None),
                                        ("family", "apt"), ("family", "zypper"), ("family", None)])
def test_a_record_of_another_variant_or_family_blocks(key, value):
    record = complete_record()
    if value is None:
        del record[key]
    else:
        record[key] = value
    assert gaps(record, "yellowfin") == [key]


def test_one_cells_evidence_does_not_admit_the_whole_variant():
    record = complete_record()
    del record["cells"][1:]
    found = gaps(record, "yellowfin")
    assert len(found) == len(built_cells("yellowfin")) - 1
    assert all(gap.startswith("no evidence for ") for gap in found)


def test_admitting_a_variant_without_its_evidence_is_an_error(tmp_path):
    record = complete_record()
    record["cells"][0]["levels"]["rollback"] = {"result": "not-run", "run_id": None}
    (tmp_path / "yellowfin.json").write_text(json.dumps(record))
    admission = {"yellowfin": "docs/removal-evidence/yellowfin.json"}
    assert admission_errors(admission, tmp_path) == ["yellowfin: not a pass: cells[0].rollback"]
    assert admission_errors({"bonito": "docs/removal-evidence/bonito.json"}, tmp_path)
    assert admission_errors({"yellowfin": "evidence-1"}, tmp_path)


def removal_source(variant):
    source = copy.deepcopy(config.load())
    source["variants"][variant]["packages"] = {"remove": ["nano"]}
    return source


@pytest.mark.parametrize("variant", sorted({"bonito", *CELLS} - set(config.REMOVAL_ADMISSION)))
def test_a_variant_that_is_not_admitted_rejects_removal(variant):
    with pytest.raises(config.ConfigError, match="unsupported-family"):
        config.validate(removal_source(variant))


@pytest.mark.parametrize("variant", CELLS)
def test_an_admitted_removal_validates_and_compiles_in_the_cells_family(monkeypatch, variant):
    monkeypatch.setitem(config.REMOVAL_ADMISSION, variant, f"docs/removal-evidence/{variant}.json")
    source = removal_source(variant)
    config.validate(source)
    rendered = config.render_image_packages(source, {variant: family_of(variant)})
    assert f"{variant}\t{family_of(variant)}\tremove\tnano" in rendered.splitlines()
