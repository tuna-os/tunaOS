#!/usr/bin/env python3
"""Import the newest strict-run receipt of every cut-over target (#5971).

Looks through the successful dispatched runs of the receipt producer
(qualification_receipt.PRODUCER) on main. For each edition the newest run with a
receipt counts. When that receipt is not committed yet,
scripts/collect-qualification-receipt.py authenticates and validates it exactly
as it does for a person, and the target's entry in tunaos.toml
[iso_delivery].cutover_targets gets the new `evidence` and `qualified_at`.

Only existing entries change. A receipt for a target without an entry is
reported: a new cutover also decides which R2 ISOs are retained, so a person
adds it (docs/build-pipeline.md, "ISO delivery cutover").

The caller then runs scripts/nvidia-sync.py --write and scripts/config.py
generate. Exit 0: done, also when there was nothing to import. Exit 3: a receipt
could not be downloaded or was refused; the others were still imported.
Exit 1: nothing was changed.

GH_TOKEN needs to read Actions runs and artifacts of the producer repository.
"""

from __future__ import annotations

import argparse
import datetime
import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Any

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
from lib import qualification_receipt, tunaos_config
from lib.gh import GhError, gh


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), SCRIPTS / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


collector = _load("collect-qualification-receipt")
nvidia_sync = _load("nvidia-sync")

ARTIFACT = re.compile(r"qualification-receipt-(?P<slug>.+)-run(?P<run>\d+)-a\d+")
# How long an automatic strict run keeps its ISO artifact (escape-hatch
# start-strict-runs.py). Without the ISO a receipt cannot be bound.
RETENTION = datetime.timedelta(days=14)
NOTE = "  # Entry below: receipt of {repository} run {run} attempt {attempt}, imported by import-qualification-receipts.\n"
NOTE_LINE = re.compile(r"  # Entry below: receipt of [^\n]*\n\Z")


def committed(receipts_dir: Path) -> dict[tuple[str, int], str]:
    """(producer repository, run id) -> evidence digest of every committed receipt."""
    found = {}
    for path in receipts_dir.glob("*.json"):
        producer = json.loads(path.read_text(encoding="utf-8"))["producer"]
        found[producer["repository"], producer["runId"]] = f"sha256:{path.stem}"
    return found


def now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def newest_runs(known: dict, wanted: set[str]) -> dict[str, int]:
    """Edition slug -> newest successful main run that has a receipt for it.

    Each run costs one artifact listing, so this stops when every slug in
    `wanted` has its run, and at runs older than RETENTION. An edition whose
    slug is not <variant>-<flavor> never stops the search early; the age does.
    """
    oldest = now() - RETENTION
    workflow = collector.WORKFLOW.rsplit("/", 1)[-1]
    runs = json.loads(gh(["api", f"repos/{collector.REPOSITORY}/actions/workflows/{workflow}/runs"
                                 "?event=workflow_dispatch&branch=main&status=success&per_page=100"
                                 f"&created=%3E%3D{oldest:%Y-%m-%d}"],
                         retries=3))["workflow_runs"]
    newest: dict[str, int] = {}
    for run in sorted(runs, key=lambda run: run["created_at"], reverse=True):
        if wanted <= newest.keys() or datetime.datetime.fromisoformat(run["created_at"]) < oldest:
            break
        names = {str(artifact.get("name", "")) for artifact in collector.list_artifacts(run["id"])
                 if artifact.get("expired") is False}
        for name in sorted(names):
            match = ARTIFACT.fullmatch(name)
            if match and int(match["run"]) == run["id"] and match["slug"] not in newest:
                # The receipt outlives its ISO, but cannot be bound without it.
                if ((collector.REPOSITORY, run["id"]) in known
                        or name.replace("qualification-receipt-", "iso-", 1) in names):
                    newest[match["slug"]] = run["id"]
                else:
                    print(f"::warning::{match['slug']}: the ISO artifact of run {run['id']} is gone, so its "
                          "receipt cannot be imported; the target needs a new strict run", file=sys.stderr)
    return newest


def update_entry(text: str, receipt: dict[str, Any], evidence: str) -> str | None:
    """`text` with the target's entry on this receipt; None when it has no own entry."""
    start, end = nvidia_sync._find_cutover_array_span(text)
    body = text[start + 1:end]
    wanted = (receipt["target"]["variant"], receipt["target"]["flavor"], qualification_receipt.BASIS_PLATFORM)
    for first, last in nvidia_sync._iter_table_spans(body):
        snippet = body[first:last]
        entry = tunaos_config.parse(f"t = {snippet}\n".encode(), Path("cutover_targets"))["t"]
        if (entry["variant"], entry["flavor"], entry["platform"]) != wanted or "evidence" not in entry:
            continue
        if receipt["qualifiedAt"][:10] < entry["qualified_at"]:
            return text  # An older receipt never replaces a newer one.
        for key, value in (("evidence", evidence), ("qualified_at", receipt["qualifiedAt"][:10])):
            snippet, count = re.subn(rf'\b{key}\s*=\s*"[^"]*"', f'{key} = "{value}"', snippet)
            if count != 1:
                raise nvidia_sync.SyncError(f"could not update {key} of {wanted}")
        line = body.rfind("\n", 0, first) + 1
        producer = receipt["producer"]
        # The comments above an entry are hand-written history and stay. This
        # one line is ours and is replaced each time.
        before = NOTE_LINE.sub("", body[:line]) + NOTE.format(
            repository=producer["repository"], run=producer["runId"], attempt=producer["runAttempt"])
        return text[:start + 1] + before + body[line:first] + snippet + body[last:] + text[end:]
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--toml", type=Path, default=SCRIPTS.parent / "tunaos.toml", help=argparse.SUPPRESS)
    parser.add_argument("--receipts-dir", type=Path, default=qualification_receipt.RECEIPTS_DIR,
                        help=argparse.SUPPRESS)
    args = parser.parse_args()

    known = committed(args.receipts_dir)
    text = original = args.toml.read_text(encoding="utf-8")
    refused = 0
    written: list[Path] = []
    try:
        targets = tunaos_config.parse(text.encode(), args.toml)["iso_delivery"]["cutover_targets"]
        runs = newest_runs(known, {f"{t['variant']}-{t['flavor']}" for t in targets if "evidence" in t})
        for slug, run_id in sorted(runs.items()):
            if (collector.REPOSITORY, run_id) in known:
                continue
            try:
                receipt, evidence = collector.collect(run_id, slug, args.receipts_dir)
            except (collector.CollectError, GhError, json.JSONDecodeError) as error:
                print(f"::error::{slug}: receipt of run {run_id} was not imported: "
                      + " ".join(str(error).split()), file=sys.stderr)
                refused += 1
                continue
            path = qualification_receipt.path_for(evidence, args.receipts_dir)
            updated = update_entry(text, receipt, evidence)
            if updated is None or updated == text:
                path.unlink()
                reason = "has no cutover entry; a person has to add it" if updated is None else "has a newer receipt"
                print(f"::notice::{slug}: run {run_id} passed, but the target {reason}", file=sys.stderr)
                continue
            text = updated
            written.append(path)
            print(f"{slug}: receipt {evidence} of run {run_id}")
        if text != original:
            nvidia_sync.validate_updated_toml(
                # The siblings' dates follow in nvidia-sync.py --write.
                nvidia_sync.apply_plan_to_text(text, nvidia_sync.compute_plan(
                    tunaos_config.parse(text.encode(), args.toml))),
                args.toml, args.receipts_dir)
            nvidia_sync.atomic_write(args.toml, text)
    except (GhError, OSError, KeyError, json.JSONDecodeError, nvidia_sync.SyncError,
            tunaos_config.ConfigError, nvidia_sync._POLICY.PolicyError) as error:
        for path in written:
            path.unlink(missing_ok=True)
        print(f"::error::no receipt was imported: {error}", file=sys.stderr)
        return 1
    return 3 if refused else 0


if __name__ == "__main__":
    sys.exit(main())
