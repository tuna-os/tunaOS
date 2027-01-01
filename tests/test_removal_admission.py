"""REMOVAL_ADMISSION must match the checked-in evidence records (RFC 017, PR-8; #6677).

One record per cell, docs/removal-evidence/<variant>.json. A variant is admitted
only when all six levels of its record are `pass`, each with a run id, on one
identity. `not-run` is not a pass.
"""
from __future__ import annotations

import copy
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
CELLS = {"yellowfin": "dnf", "grouper": "apt"}
LEVELS = ("source-tests", "native-transaction", "image-build", "boot-login", "install-detached-boot", "update-rollback")
IDENTITY = ("flavor", "platform", "source_commit", "config_sha256", "base_image_digest", "repository_snapshot", "tool_versions")
RESULTS = ("pass", "fail", "not-run")


def gaps(record):
    """What keeps a record from admitting its cell; empty means admissible."""
    found = [f"identity.{key}" for key in IDENTITY if not record["identity"].get(key)]
    for name in LEVELS:
        level = record["levels"].get(name, {})
        if level.get("result") != "pass" or not re.fullmatch(r"[1-9][0-9]*", str(level.get("run_id"))):
            found.append(name)
    return found


def load(variant, records=RECORDS):
    return json.loads((records / f"{variant}.json").read_text())


def admission_errors(admission, records=RECORDS):
    errors = []
    for variant, record_id in admission.items():
        if record_id != f"docs/removal-evidence/{variant}.json" or not (records / f"{variant}.json").is_file():
            errors.append(f"{variant}: admission must name its record, docs/removal-evidence/{variant}.json")
        elif found := gaps(load(variant, records)):
            errors.append(f"{variant}: not a pass: {', '.join(found)}")
    return errors


def complete_record():
    return {"identity": {key: "x" for key in IDENTITY},
            "levels": {name: {"result": "pass", "run_id": "123"} for name in LEVELS}}


def test_every_admitted_variant_has_a_record_that_passes_all_six_levels():
    assert admission_errors(config.REMOVAL_ADMISSION) == []


@pytest.mark.parametrize("variant", CELLS)
def test_each_record_has_the_six_levels_and_the_identity_fields(variant):
    record = load(variant)
    assert record["variant"] == variant and record["family"] == CELLS[variant]
    assert set(record["levels"]) == set(LEVELS) and set(record["identity"]) == set(IDENTITY)
    assert all(level["result"] in RESULTS and set(level) == {"result", "run_id"} for level in record["levels"].values())


def test_a_complete_record_is_admissible():
    assert gaps(complete_record()) == []


@pytest.mark.parametrize("name", LEVELS)
@pytest.mark.parametrize("level", [{"result": "not-run", "run_id": None}, {"result": "fail", "run_id": "123"},
                                   {"result": "pass", "run_id": None}, None])
def test_any_level_that_is_not_a_pass_with_a_run_id_blocks(name, level):
    record = complete_record()
    if level is None:
        del record["levels"][name]
    else:
        record["levels"][name] = level
    assert gaps(record) == [name]


def test_admitting_a_cell_without_its_evidence_is_an_error(tmp_path):
    record = complete_record()
    record["levels"]["boot-login"] = {"result": "not-run", "run_id": None}
    (tmp_path / "yellowfin.json").write_text(json.dumps(record))
    admission = {"yellowfin": "docs/removal-evidence/yellowfin.json"}
    assert admission_errors(admission, tmp_path) == ["yellowfin: not a pass: boot-login"]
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
    rendered = config.render_image_packages(source, {variant: CELLS[variant]})
    assert f"{variant}\t{CELLS[variant]}\tremove\tnano" in rendered.splitlines()
