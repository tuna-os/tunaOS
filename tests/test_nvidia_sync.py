"""scripts/nvidia-sync.py keeps nvidia inheritance entries synced in tunaos.toml."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SYNC_SCRIPT = ROOT / "scripts" / "nvidia-sync.py"
FIXTURE_RECEIPT = ROOT / "tests" / "fixtures" / "browser-iso-qualification-v1" / "receipt.json"

sys.path.insert(0, str(ROOT / "scripts"))
from lib import qualification_receipt, tunaos_config

_POLICY_SPEC = importlib.util.spec_from_file_location(
    "iso_delivery_policy_sync_test", ROOT / "scripts" / "iso-delivery-policy.py"
)
assert _POLICY_SPEC and _POLICY_SPEC.loader
POLICY = importlib.util.module_from_spec(_POLICY_SPEC)
_POLICY_SPEC.loader.exec_module(POLICY)


_SYNC_SPEC = importlib.util.spec_from_file_location("nvidia_sync_mod", SYNC_SCRIPT)
assert _SYNC_SPEC and _SYNC_SPEC.loader
NVIDIA_SYNC = importlib.util.module_from_spec(_SYNC_SPEC)
sys.modules[_SYNC_SPEC.name] = NVIDIA_SYNC
_SYNC_SPEC.loader.exec_module(NVIDIA_SYNC)


def _write_receipt(receipts_dir: Path, variant: str, flavor: str, qualified_at: str) -> str:
    receipt = json.loads(FIXTURE_RECEIPT.read_text(encoding="utf-8"))
    image = f"{qualification_receipt.publish_destination()}/{variant}:{flavor}"
    receipt["target"].update(variant=variant, flavor=flavor, image=image)
    receipt["qualifiedAt"] = f"{qualified_at}T01:02:03Z"
    for mode in receipt["modes"].values():
        mode["target_imgref"] = image
    canonical = qualification_receipt.canonical(receipt)
    digest = "sha256:" + hashlib.sha256(canonical).hexdigest()
    receipts_dir.mkdir(parents=True, exist_ok=True)
    (receipts_dir / f"{digest.removeprefix('sha256:')}.json").write_bytes(canonical)
    return digest


def _clone_toml_with_delivery(
    tmp_path: Path,
    cutover_lines: list[str],
    retained: list[str] | None = None,
    *,
    unhold: tuple[str, str] | None = None,
) -> Path:
    text = (ROOT / "tunaos.toml").read_text(encoding="utf-8")
    open_idx, close_idx = NVIDIA_SYNC._find_cutover_array_span(text)
    inner = "\n" + "\n".join(cutover_lines) + "\n" if cutover_lines else ""
    text = text[: open_idx + 1] + inner + text[close_idx:]

    retained_json = json.dumps(retained or [])
    start = text.index("retained_r2_isos = [")
    end = text.index("]", start) + 1
    text = text[:start] + f"retained_r2_isos = {retained_json}" + text[end:]

    if unhold is not None:
        variant_id, flavor_id = unhold
        marker = f"[variants.{variant_id}]"
        v_pos = text.index(marker)
        f_pos = text.index(f'id = "{flavor_id}"', v_pos)
        b_pos = text.index("build_image = false", f_pos)
        text = text[:b_pos] + "build_image = true" + text[b_pos + len("build_image = false") :]

    toml_path = tmp_path / "tunaos.toml"
    toml_path.write_text(text, encoding="utf-8")
    return toml_path


def _run_sync(toml_path: Path, receipts_dir: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(SYNC_SCRIPT),
            *extra,
            "--toml",
            str(toml_path),
            "--receipts-dir",
            str(receipts_dir),
        ],
        text=True,
        capture_output=True,
        check=False,
    )


def test_committed_tunaos_toml_is_synced():
    res = subprocess.run(
        [sys.executable, str(SYNC_SCRIPT), "--check"],
        text=True,
        capture_output=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr


def test_adding_qualified_sibling_triggers_check_and_write_syncs_it(tmp_path):
    receipts = tmp_path / "receipts"
    ev = _write_receipt(receipts, "marlin", "niri", "2026-12-01")
    toml_path = _clone_toml_with_delivery(
        tmp_path,
        [
            f'  {{ variant = "marlin", flavor = "niri", platform = "linux/amd64", qualification = "browser-qualified", qualified_at = "2026-12-01", evidence = "{ev}" }},',
        ],
        retained=["marlin-niri-latest.iso"],
    )

    check_before = _run_sync(toml_path, receipts, "--check")
    assert check_before.returncode == 1
    assert "marlin:niri-nvidia/linux/amd64" in check_before.stderr

    preview = _run_sync(toml_path, receipts)
    assert preview.returncode == 0, preview.stderr
    assert 'flavor = "niri-nvidia"' in preview.stdout
    assert 'inherits = "niri"' in preview.stdout

    write = _run_sync(toml_path, receipts, "--write")
    assert write.returncode == 0, write.stderr

    check_after = _run_sync(toml_path, receipts, "--check")
    assert check_after.returncode == 0, check_after.stderr

    # Policy validation accepts the generated inherits entry and --write is idempotent.
    doc = tunaos_config.load(toml_path)
    active = POLICY.active_targets(tunaos_config.matrix(doc), receipts_dir=receipts)
    assert ("marlin", "niri", "linux/amd64") in active
    assert ("marlin", "niri-nvidia", "linux/amd64") in active

    written_once = toml_path.read_text(encoding="utf-8")
    write_again = _run_sync(toml_path, receipts, "--write")
    assert write_again.returncode == 0, write_again.stderr
    assert toml_path.read_text(encoding="utf-8") == written_once


def test_held_nvidia_flavor_is_not_synced_until_unheld(tmp_path):
    receipts = tmp_path / "receipts"
    ev = _write_receipt(receipts, "yellowfin", "gnome-hwe", "2026-12-02")
    entry = (
        f'  {{ variant = "yellowfin", flavor = "gnome-hwe", platform = "linux/amd64", '
        f'qualification = "browser-qualified", qualified_at = "2026-12-02", evidence = "{ev}" }},'
    )

    held_toml = _clone_toml_with_delivery(tmp_path, [entry])
    assert _run_sync(held_toml, receipts, "--check").returncode == 0
    assert _run_sync(held_toml, receipts).stdout == ""

    unheld_dir = tmp_path / "unheld"
    unheld_dir.mkdir()
    unheld_toml = _clone_toml_with_delivery(
        unheld_dir, [entry], unhold=("yellowfin", "gnome-nvidia-hwe")
    )
    res = _run_sync(unheld_toml, receipts, "--check")
    assert res.returncode == 1
    assert "yellowfin:gnome-nvidia-hwe/linux/amd64" in res.stderr

    assert _run_sync(unheld_toml, receipts, "--write").returncode == 0
    assert _run_sync(unheld_toml, receipts, "--check").returncode == 0
    active = POLICY.active_targets(tunaos_config.matrix(tunaos_config.load(unheld_toml)), receipts_dir=receipts)
    assert ("yellowfin", "gnome-nvidia-hwe", "linux/amd64") in active


def test_build_iso_true_without_retained_r2_iso_is_skipped_safely(tmp_path):
    receipts = tmp_path / "receipts"
    ev = _write_receipt(receipts, "bonito", "niri", "2026-12-03")
    entry = (
        f'  {{ variant = "bonito", flavor = "niri", platform = "linux/amd64", '
        f'qualification = "browser-qualified", qualified_at = "2026-12-03", evidence = "{ev}" }},'
    )

    toml_no_ret = _clone_toml_with_delivery(tmp_path, [entry], retained=["bonito-niri-latest.iso"])
    check_no_ret = _run_sync(toml_no_ret, receipts, "--check")
    assert check_no_ret.returncode == 0
    assert "bonito:niri-nvidia/linux/amd64" in check_no_ret.stderr

    ret_dir = tmp_path / "retained"
    ret_dir.mkdir()
    toml_ret = _clone_toml_with_delivery(
        ret_dir,
        [entry],
        retained=["bonito-niri-latest.iso", "bonito-niri-nvidia-latest.iso"],
    )
    assert _run_sync(toml_ret, receipts, "--check").returncode == 1
    assert _run_sync(toml_ret, receipts, "--write").returncode == 0
    assert _run_sync(toml_ret, receipts, "--check").returncode == 0


def test_drifted_qualified_at_is_detected_and_repaired(tmp_path):
    receipts = tmp_path / "receipts"
    ev = _write_receipt(receipts, "marlin", "niri", "2026-12-04")
    toml_path = _clone_toml_with_delivery(
        tmp_path,
        [
            f'  {{ variant = "marlin", flavor = "niri", platform = "linux/amd64", qualification = "browser-qualified", qualified_at = "2026-12-04", evidence = "{ev}" }},',
            '  { variant = "marlin", flavor = "niri-nvidia", platform = "linux/amd64", qualification = "browser-qualified", qualified_at = "2026-11-19", inherits = "niri" },',
        ],
        retained=["marlin-niri-latest.iso"],
    )

    check = _run_sync(toml_path, receipts, "--check")
    assert check.returncode == 1
    assert "drifted qualified_at: marlin:niri-nvidia/linux/amd64" in check.stderr

    write = _run_sync(toml_path, receipts, "--write")
    assert write.returncode == 0, write.stderr
    assert _run_sync(toml_path, receipts, "--check").returncode == 0


def test_orphaned_inherits_entry_is_detected(tmp_path):
    receipts = tmp_path / "receipts"
    toml_path = _clone_toml_with_delivery(
        tmp_path,
        [
            '  { variant = "marlin", flavor = "niri-nvidia", platform = "linux/amd64", qualification = "browser-qualified", qualified_at = "2026-11-19", inherits = "niri" },',
        ],
    )
    check = _run_sync(toml_path, receipts, "--check")
    assert check.returncode == 1
    assert "orphaned inherits entry: marlin:niri-nvidia/linux/amd64" in check.stderr
    write = _run_sync(toml_path, receipts, "--write")
    assert write.returncode == 1
