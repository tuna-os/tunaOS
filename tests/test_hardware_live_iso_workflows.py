"""Workflows route hardware-profile live ISOs the way build-iso-tacklebox.sh does.

bonito gnome-x13s is arm64-only and its live ISO comes from
`tacklebox build --x13s-live` (scripts/lib/hardware-live.sh). The ISO boot
gate in reusable-build-artifacts.yml would otherwise treat it as a generic
ISO: it waits for the live desktop marker, which X13s media never prints in
QEMU. The ADSP barrier stops the boot first, by design.

Falsification: stop exporting LIVE_MARKER from the route in the boot gate,
and a test fails.
"""
from __future__ import annotations

import pathlib

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / ".github" / "workflows" / "reusable-build-artifacts.yml"


def _step(path: pathlib.Path, name: str) -> dict:
    workflow = yaml.safe_load(path.read_text())
    return next(step for job in workflow["jobs"].values() for step in job.get("steps", []) if step.get("name") == name)


def test_boot_gate_takes_its_marker_from_the_live_route():
    step = _step(ARTIFACTS, "Boot gate: verify ISO readiness")
    assert step["env"]["PLATFORM"] == "${{ inputs.platform }}"
    run = step["run"]
    route = run.index('ROUTE="$(tunaos_live_iso_route "$(tunaos_flavor_hardware "$VARIANT" "$FLAVOR")" "$PLATFORM")"')
    marker = run.index('LIVE_MARKER="$(tunaos_live_iso_boot_marker "$ROUTE")"')
    export = run.index("export LIVE_MARKER")
    gate = run.index("./scripts/iso-e2e.sh")
    assert route < marker < export < gate
    assert "sudo --preserve-env" in run
