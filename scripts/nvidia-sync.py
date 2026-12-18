#!/usr/bin/env python3
"""Sync nvidia inheritance entries in tunaos.toml [iso_delivery].cutover_targets.

Usage:
  scripts/nvidia-sync.py [--check | --write] [--toml PATH] [--receipts-dir PATH]

Every built nvidia flavor whose sibling (`nvidia_sibling`, e.g. `gnome` for
`gnome-nvidia` or `gnome-hwe` for `gnome-nvidia-hwe`) has a receipt-backed
entry in `cutover_targets` on the same variant and platform gains an
`inherits` entry with the sibling's `qualified_at` date (#4733).

Default mode prints missing TOML `cutover_targets` entries to stdout without
modifying any files. `--check` exits non-zero when syncable entries are missing
or existing `inherits` entries have drifted. `--write` updates `tunaos.toml`
in place after validating the resulting delivery policy.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from lib import qualification_receipt, tunaos_config

_POLICY_SPEC = importlib.util.spec_from_file_location(
    "iso_delivery_policy", SCRIPTS_DIR / "iso-delivery-policy.py"
)
assert _POLICY_SPEC and _POLICY_SPEC.loader
_POLICY = importlib.util.module_from_spec(_POLICY_SPEC)
_POLICY_SPEC.loader.exec_module(_POLICY)

BATCH_COMMENT = (
    "  # nvidia flavors inherit their sibling's receipt "
    "(maintainer decision 2026-11-12); batch added by nvidia-sync."
)


class SyncError(RuntimeError):
    """Raised when nvidia-sync cannot safely inspect or update tunaos.toml."""


@dataclass(frozen=True)
class SyncPlan:
    missing: tuple[dict[str, str], ...]
    drifted_dates: tuple[tuple[tuple[str, str, str], str, str], ...]
    orphaned: tuple[tuple[str, str, str, str], ...]
    skipped_unretained: tuple[tuple[str, str, str, str], ...]

    @property
    def needs_sync(self) -> bool:
        return bool(self.missing or self.drifted_dates or self.orphaned)


def format_entry(entry: dict[str, str]) -> str:
    fields = ("variant", "flavor", "platform", "qualification", "qualified_at", "inherits")
    rendered = ", ".join(f"{key} = {json.dumps(entry[key])}" for key in fields)
    return f"  {{ {rendered} }},"


def compute_plan(document: dict[str, Any]) -> SyncPlan:
    """Compute missing, drifted, orphaned, and unretained nvidia inheritance entries."""
    matrix = tunaos_config.matrix(document)
    policy = matrix.get("iso_delivery") or {}
    targets = list(policy.get("cutover_targets") or [])
    retained = set(policy.get("retained_r2_isos") or [])

    proven = {
        (t["variant"], t["flavor"], t["platform"]): t
        for t in targets
        if "evidence" in t
    }
    existing = {(t["variant"], t["flavor"], t["platform"]): t for t in targets}

    variants_by_id = {v["id"]: v for v in matrix.get("variants", [])}
    missing: list[dict[str, str]] = []
    skipped_unretained: list[tuple[str, str, str, str]] = []

    for variant in matrix.get("variants", []):
        variant_id = variant["id"]
        default_platforms = variant.get("platforms", [])
        for flavor in variant.get("flavors", []):
            flavor_id = flavor["id"]
            if flavor.get("build_image") is not True:
                continue
            sibling = _POLICY.nvidia_sibling(flavor_id)
            if sibling is None:
                continue
            platforms = flavor.get("platforms", default_platforms)
            for platform in platforms:
                if platform not in _POLICY.PLATFORM_ARCH:
                    continue
                parent = proven.get((variant_id, sibling, platform))
                if parent is None:
                    continue
                identity = (variant_id, flavor_id, platform)
                if flavor.get("build_iso") is True:
                    latest = _POLICY.latest_name(variant_id, flavor_id, platform)
                    if latest not in retained:
                        if identity not in existing:
                            skipped_unretained.append((variant_id, flavor_id, platform, latest))
                        continue
                if identity not in existing:
                    missing.append(
                        {
                            "variant": variant_id,
                            "flavor": flavor_id,
                            "platform": platform,
                            "qualification": _POLICY.QUALIFIED,
                            "qualified_at": parent["qualified_at"],
                            "inherits": sibling,
                        }
                    )

    drifted_dates: list[tuple[tuple[str, str, str], str, str]] = []
    orphaned: list[tuple[str, str, str, str]] = []
    for target in targets:
        if "inherits" not in target:
            continue
        identity = (target["variant"], target["flavor"], target["platform"])
        sibling = _POLICY.nvidia_sibling(target["flavor"])
        variant = variants_by_id.get(target["variant"])
        flavor = (
            next((f for f in variant.get("flavors", []) if f["id"] == target["flavor"]), None)
            if variant is not None
            else None
        )
        if flavor is None or flavor.get("build_image") is not True:
            orphaned.append((*identity, "flavor is absent or build_image != true"))
            continue
        if sibling is None or target["inherits"] != sibling:
            orphaned.append((*identity, f"invalid inherits={target['inherits']!r}"))
            continue
        parent = proven.get((target["variant"], sibling, target["platform"]))
        if parent is None:
            orphaned.append((*identity, f"sibling {sibling!r} has no receipt-backed cutover target"))
            continue
        if target["qualified_at"] != parent["qualified_at"]:
            drifted_dates.append((identity, target["qualified_at"], parent["qualified_at"]))

    return SyncPlan(
        missing=tuple(missing),
        drifted_dates=tuple(drifted_dates),
        orphaned=tuple(orphaned),
        skipped_unretained=tuple(skipped_unretained),
    )


def _skip_string(text: str, pos: int) -> int:
    quote = text[pos]
    if text[pos : pos + 3] == quote * 3:
        end = text.find(quote * 3, pos + 3)
        if end == -1:
            raise SyncError("unterminated multiline TOML string")
        return end + 3
    pos += 1
    while pos < len(text):
        ch = text[pos]
        if ch == "\\" and quote == '"':
            pos += 2
            continue
        if ch == quote:
            return pos + 1
        pos += 1
    raise SyncError("unterminated TOML string")


def _find_cutover_array_span(text: str) -> tuple[int, int]:
    """Return (open_bracket_index, close_bracket_index) of [iso_delivery].cutover_targets."""
    section = re.search(r"(?m)^\[iso_delivery\]\s*(?:#.*)?$", text)
    if section is None:
        raise SyncError("tunaos.toml is missing [iso_delivery]")
    after_section = text[section.end() :]
    next_header = re.search(r"(?m)^\[[^\[]", after_section)
    section_end = section.end() + next_header.start() if next_header else len(text)

    match = re.search(
        r"(?m)^[ \t]*cutover_targets[ \t]*=[ \t]*\[",
        text[section.end() : section_end],
    )
    if match is None:
        raise SyncError("[iso_delivery] is missing cutover_targets = [...]")

    open_idx = section.end() + match.end() - 1
    depth = 0
    pos = open_idx
    while pos < section_end:
        ch = text[pos]
        if ch in ('"', "'"):
            pos = _skip_string(text, pos)
            continue
        if ch == "#":
            nl = text.find("\n", pos)
            pos = len(text) if nl == -1 else nl + 1
            continue
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return open_idx, pos
        pos += 1
    raise SyncError("unterminated [iso_delivery].cutover_targets array")


def _iter_table_spans(array_body: str) -> list[tuple[int, int]]:
    """Return (start, end) spans of top-level `{ ... }` tables inside an array."""
    spans: list[tuple[int, int]] = []
    pos = 0
    while pos < len(array_body):
        ch = array_body[pos]
        if ch in ('"', "'"):
            pos = _skip_string(array_body, pos)
            continue
        if ch == "#":
            nl = array_body.find("\n", pos)
            pos = len(array_body) if nl == -1 else nl + 1
            continue
        if ch == "{":
            start = pos
            depth = 1
            pos += 1
            while pos < len(array_body) and depth > 0:
                inner = array_body[pos]
                if inner in ('"', "'"):
                    pos = _skip_string(array_body, pos)
                    continue
                if inner == "#":
                    nl = array_body.find("\n", pos)
                    pos = len(array_body) if nl == -1 else nl + 1
                    continue
                if inner == "{":
                    depth += 1
                elif inner == "}":
                    depth -= 1
                pos += 1
            if depth != 0:
                raise SyncError("unterminated inline table in cutover_targets")
            spans.append((start, pos))
            continue
        pos += 1
    return spans


def apply_plan_to_text(text: str, plan: SyncPlan) -> str:
    """Return updated TOML text with drifted dates repaired and missing entries inserted."""
    if plan.orphaned:
        details = "; ".join(f"{v}:{f}/{p} ({why})" for v, f, p, why in plan.orphaned)
        raise SyncError(f"cannot auto-repair orphaned inherits entries: {details}")

    open_idx, close_idx = _find_cutover_array_span(text)
    body = text[open_idx + 1 : close_idx]

    if plan.drifted_dates:
        repaired = {identity: new_date for identity, _, new_date in plan.drifted_dates}
        rebuilt: list[str] = []
        cursor = 0
        for start, end in _iter_table_spans(body):
            snippet = body[start:end]
            parsed = tunaos_config.parse(f"t = {snippet}\n".encode("utf-8"), Path("cutover_targets"))["t"]
            identity = (parsed["variant"], parsed["flavor"], parsed["platform"])
            if identity in repaired:
                new_date = repaired[identity]
                updated, count = re.subn(
                    r'(qualified_at\s*=\s*)"[^"]*"',
                    rf'\1{json.dumps(new_date)}',
                    snippet,
                    count=1,
                )
                if count != 1:
                    raise SyncError(f"could not update qualified_at in {snippet!r}")
                snippet = updated
            rebuilt.append(body[cursor:start])
            rebuilt.append(snippet)
            cursor = end
        rebuilt.append(body[cursor:])
        body = "".join(rebuilt)

    if plan.missing:
        lines_to_add = [BATCH_COMMENT, *(format_entry(entry) for entry in plan.missing)]
        block = "\n".join(lines_to_add)
        stripped = body.strip()
        if not stripped:
            body = f"\n{block}\n"
        else:
            last_nl = body.rfind("\n")
            if last_nl == -1:
                body = f"\n  {stripped},\n{block}\n"
            else:
                prefix = body[:last_nl]
                suffix = body[last_nl:]
                # Ensure the preceding entry has a trailing comma before appending.
                if prefix.rstrip().endswith("}"):
                    idx = len(prefix.rstrip())
                    prefix = prefix[:idx] + "," + prefix[idx:]
                body = f"{prefix}\n{block}{suffix}"

    return text[: open_idx + 1] + body + text[close_idx:]


def validate_updated_toml(text: str, toml_path: Path, receipts_dir: Path) -> None:
    document = tunaos_config.validate(tunaos_config.parse(text.encode("utf-8"), toml_path))
    _POLICY.active_targets(tunaos_config.matrix(document), receipts_dir=receipts_dir)


def atomic_write(path: Path, text: str) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def report_skipped(plan: SyncPlan) -> None:
    for variant, flavor, platform, latest in plan.skipped_unretained:
        print(
            f"note: skipped {variant}:{flavor}/{platform} "
            f"(build_iso = true without {latest!r} in retained_r2_isos)",
            file=sys.stderr,
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="fail if any nvidia inherits entry is missing or drifted")
    mode.add_argument("--write", action="store_true", help="update tunaos.toml in place")
    parser.add_argument("--toml", type=Path, default=ROOT / "tunaos.toml", help=argparse.SUPPRESS)
    parser.add_argument("--receipts-dir", type=Path, default=qualification_receipt.RECEIPTS_DIR, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    try:
        original_text = args.toml.read_text(encoding="utf-8")
        document = tunaos_config.load(args.toml)
        plan = compute_plan(document)
    except (OSError, SyncError, tunaos_config.ConfigError, _POLICY.PolicyError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    report_skipped(plan)

    if args.check:
        if not plan.needs_sync:
            return 0
        for entry in plan.missing:
            print(
                f"missing inherits entry: {entry['variant']}:{entry['flavor']}/{entry['platform']} "
                f"(inherits {entry['inherits']!r} @ {entry['qualified_at']})",
                file=sys.stderr,
            )
        for (variant, flavor, platform), old_date, new_date in plan.drifted_dates:
            print(
                f"drifted qualified_at: {variant}:{flavor}/{platform} has {old_date}, "
                f"expected {new_date}",
                file=sys.stderr,
            )
        for variant, flavor, platform, why in plan.orphaned:
            print(f"orphaned inherits entry: {variant}:{flavor}/{platform} ({why})", file=sys.stderr)
        return 1

    if args.write:
        if not plan.missing and not plan.drifted_dates and not plan.orphaned:
            return 0
        try:
            updated_text = apply_plan_to_text(original_text, plan)
            validate_updated_toml(updated_text, args.toml, args.receipts_dir)
            atomic_write(args.toml, updated_text)
        except (OSError, SyncError, tunaos_config.ConfigError, _POLICY.PolicyError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        print(
            f"updated {args.toml}: added {len(plan.missing)} inherits entry(ies), "
            f"repaired {len(plan.drifted_dates)} date(s)",
            file=sys.stderr,
        )
        return 0

    if plan.missing:
        print(BATCH_COMMENT)
        for entry in plan.missing:
            print(format_entry(entry))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
