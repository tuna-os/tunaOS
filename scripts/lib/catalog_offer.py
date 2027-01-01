"""Should the desktop app offer a catalog target? (tunaOS#5971)

Escape Hatch builds an installer for a catalog target. It offers a target only
while the evidence says that this works. `offer.app` of a CatalogSnapshot entry
is that answer, computed from the evidence on every run:

  offered    the newest result for this exact target is a pass
  untested   no result, or one too old to speak for the image. The app hides
             these behind a switch and labels them "Not tested".
  withheld   the newest result is a failure, or the live overlay carries an
             installer with a known defect. Never offered.

The evidence for one target, newest first:

  image-installer  the scheduled image-installer.yml runs, as docs/matrix-provenance.json
                   records it. It installs the same published image with an
                   installer medium in a VM. It does not test the ISO the app builds.
  browser-receipt  the committed BrowserIsoQualificationReceipt/v1 that qualifies
                   the target. The app builds from the same pinned inputs.

A result counts only for the target it ran on. A pass on linux/amd64 says
nothing about linux/arm64, and a pass without the NVIDIA driver nothing about
the image with it: such a target is `untested`, and `related` names the result
it does not inherit.

No answer is not a failure and not a pass. A result that this run cannot read
is taken from the prior snapshot, with its own date. A failure stays until a
newer pass replaces it.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

# A nightly pass on an older image still speaks for the tag this long.
MAX_RESULT_AGE_DAYS = 14
# The nightly run has stopped when its newest result is older than this.
MAX_NIGHTLY_AGE_DAYS = 3
# A refresh that takes more of the offered targets away than this is refused.
MAX_DROP_COUNT = 5
MAX_DROP_SHARE = 0.15

INSTALLER_LABEL = "org.tunaos.live-overlay.installer"
# <app id>@sha256:<digest of the pinned bundle or image>; live-overlay.yml.
PIN_LABEL = "org.tunaos.live-overlay.installer-pin"
DEFECT = "installer-predates-tpm-fix"
AMD64 = "linux/amd64"


class OfferError(RuntimeError):
    """The evidence cannot be read, or it changes too much at once."""


def load_results(path: Path) -> dict[str, dict[str, Any]]:
    """`<variant>:<flavor>` -> its image-installer pass or failure."""
    try:
        cells = json.loads(path.read_text(encoding="utf-8"))["cells"]
        records = {cell: axes["image_installer"] for cell, axes in cells.items() if "image_installer" in axes}
        results = {}
        for cell, record in records.items():
            if record["verdict"] not in ("pass", "fail"):
                continue
            date.fromisoformat(record["date"])
            results[cell] = {
                "date": record["date"], "failed": list(record["failed"]), "result": record["verdict"],
                "run": record["run"], "test": "image-installer",
                "testedDigest": (record.get("tested_digest") or {}).get("amd64"),
            }
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise OfferError(f"cannot read the installer results in {path}: {exc!r}") from exc
    if not results:
        raise OfferError(f"{path} holds no image-installer result")
    return results


def nightly_is_late(results: dict[str, dict[str, Any]], today: date) -> str | None:
    newest = max(result["date"] for result in results.values())
    if (today - date.fromisoformat(newest)).days <= MAX_NIGHTLY_AGE_DAYS:
        return None
    return f"the newest image-installer result is from {newest}"


def receipt_result(entry: dict[str, Any]) -> dict[str, Any] | None:
    """The target's own browser receipt as a result; an inherited one is not its own."""
    qualification = entry["qualification"]
    if qualification["status"] != "qualified" or "inheritedFrom" in qualification:
        return None
    producer = qualification.get("producer") or {}
    return {
        "date": qualification["qualifiedAt"][:10], "failed": [], "result": "pass",
        "run": f"https://github.com/{producer.get('repository')}/actions/runs/{producer.get('runId')}",
        "test": "browser-receipt", "testedDigest": qualification.get("receiptImageDigest"),
    }


def newest(candidates: list[dict[str, Any] | None]) -> dict[str, Any] | None:
    """The newest result. On the same day a failure wins."""
    found = [c for c in candidates if c]
    return max(found, key=lambda c: (c["date"], c["result"] == "fail"), default=None)


def defective(installer: dict[str, Any] | None, receipts_all_pre_fix: bool,
              pre_fix: dict[str, str], pre_fix_commits: set[str]) -> bool:
    """The live overlay carries an installer from before the TPM fix.

    `pre_fix` holds the digests of those installers. An overlay names its
    installer by that digest in the pin label. An older overlay has only the
    Flatpak commit, so it is compared with the commits in the overlays that the
    receipts for those installers name.
    """
    installer = installer or {}
    pin = installer.get("pin")
    if pin:
        return pin.partition("@")[2] in pre_fix
    return receipts_all_pre_fix or installer.get("installer") in pre_fix_commits


def speaks_for(result: dict[str, Any], digests: set[str | None], today: date) -> bool:
    if result["test"] == "browser-receipt":
        return True  # qualify() pinned the target to the inputs it proves
    if result["testedDigest"] and result["testedDigest"] in digests:
        return True
    return (today - date.fromisoformat(result["date"])).days <= MAX_RESULT_AGE_DAYS


def related_key(target: dict[str, str], keys: set[str]) -> str | None:
    """The target whose result is closest to this one's: the same flavor on
    linux/amd64, for an NVIDIA flavor the one without the driver."""
    tokens = [t for t in target["flavor"].split("-") if t != "nvidia"]
    for flavor in (target["flavor"], "-".join(tokens)):
        key = f"{target['variant']}:{flavor}:{AMD64}"
        if key != f"{target['variant']}:{target['flavor']}:{target['platform']}" and key in keys:
            return key
    return None


def app_offers(entries: list[dict[str, Any]], results: dict[str, dict[str, Any]],
               installers: dict[str, dict[str, Any] | None], unread: set[str],
               prior: dict[str, dict[str, Any]], pre_fix: dict[str, str],
               pre_fix_commits: set[str], pre_fix_only: set[tuple[str, str]],
               today: date) -> dict[str, dict[str, Any]]:
    """targetKey -> offer.app.

    `installers` maps a targetKey to {pin, installer, baseDigest} of its live
    overlay, or to None when none is published; the keys in `unread` could not
    be read. `pre_fix_only` holds each (variant, flavor) whose every receipt
    names an installer from before the fix.
    """
    keys = {entry["targetKey"] for entry in entries}
    bad: set[str] = set()
    own: dict[str, dict[str, Any] | None] = {}
    seen: dict[str, dict[str, Any] | None] = {}
    for entry in entries:
        key, target = entry["targetKey"], entry["target"]
        before = ((prior.get(key) or {}).get("offer") or {}).get("app") or {}
        seen[key] = before.get("installer") if key in unread else installers.get(key)
        nightly = results.get(f"{target['variant']}:{target['flavor']}") if target["platform"] == AMD64 else None
        kept = before.get("evidence")
        if kept and kept["test"] == "browser-receipt":
            kept = None  # receipts are always read again
        own[key] = newest([nightly, receipt_result(entry), kept])
        if seen[key] and defective(seen[key], (target["variant"], target["flavor"]) in pre_fix_only
                                   and target["platform"] == AMD64, pre_fix, pre_fix_commits):
            bad.add(key)
    offers = {}
    for entry in entries:
        key, target = entry["targetKey"], entry["target"]
        installer, evidence = seen[key], own[key]
        digests = {entry["facts"].get("digest"), (installer or {}).get("baseDigest")}
        # The same release of the installer for another architecture has another
        # commit. An overlay without a pin was built with that release.
        twin = f"{target['variant']}:{target['flavor']}:{AMD64}"
        related = None
        if key in bad or (twin in bad and installer and not installer.get("pin")):
            state, reason = "withheld", DEFECT
        elif evidence and evidence["result"] == "fail":
            state, reason = "withheld", "test-failed"
        elif key in unread and installer is None:
            state, reason = "untested", "installer-undetermined"
        elif evidence and speaks_for(evidence, digests, today):
            state, reason = "offered", "test-passed"
        else:
            state = "untested"
            if evidence:
                reason = "result-too-old"
            elif target["platform"] != AMD64:
                reason = "platform-not-tested"
            elif "nvidia" in target["flavor"].split("-"):
                reason = "nvidia-not-tested"
            else:
                reason = "no-installer-test"
            other = related_key(target, keys)
            if not evidence and other and own[other]:
                related = {"targetKey": other, **own[other]}
        offers[key] = {"evidence": evidence, "imageDigest": entry["facts"].get("digest"), "installer": installer,
                       "reason": reason, "related": related, "state": state}
    return offers


def refuse_a_mass_drop(entries: list[dict[str, Any]], prior: dict[str, dict[str, Any]]) -> None:
    """Many targets that vanish at once point at the evidence, not at the images."""
    def state(entry: dict[str, Any] | None) -> str | None:
        return (((entry or {}).get("offer") or {}).get("app") or {}).get("state")

    now = {entry["targetKey"]: entry for entry in entries}
    before = [key for key, entry in prior.items() if state(entry) == "offered" and key in now]
    lost = sorted(key for key in before if state(now[key]) != "offered")
    limit = max(MAX_DROP_COUNT, int(len(before) * MAX_DROP_SHARE))
    if len(lost) > limit:
        detail = "\n".join(f"  {key}: {now[key]['offer']['app']['reason']}" for key in lost)
        raise OfferError(f"{len(lost)} of {len(before)} offered targets would go at once (limit {limit}). "
                         "Check the evidence; if it is right, pass --accept-offer-drop.\n" + detail)


def day(stamp: str) -> date:
    return datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").date()
