#!/usr/bin/env python3
"""Build the scoped workflow matrix and fork pull-request event payloads.

The scope is deliberately explicit.  Running the image/ISO workflows under
``act`` would rebuild or boot multi-gigabyte images three times every week;
PR #2604 measured that design and was closed for that reason.  Every PR
workflow must therefore be classified here.  Workflows whose fork-sensitive
write paths can run cheaply belong in SIMULATED; heavyweight or read-only
lanes need a recorded reason in EXCLUDED.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"

# These are the workflows with write/secret paths that can be exercised under
# act without building an image.  The classification test makes additions to
# the repository's pull_request workflow set fail closed until reviewed.
SIMULATED = (
    "drop-bot-review-requests.yml",
    "just-fix.yml",
    "matrix-status.yml",
    "pr-nudges.yml",
)

EXCLUDED = {
    "build-snapper.yml": "the pull_request job is read-only (gate build and QEMU boot, multi-gigabyte); the push/sign job never runs on pull_request",
    "actions-security.yml": "read-only lockfile and zizmor checks; no secret or write path",
    "renovate-health.yml": "read-only measurement on a PR; the job with issues: write does not run on a PR",
    "arm64-boot-probe.yml": "read-only install and boot of published arm64 images (multi-gigabyte, emulated); the GHCR login uses GITHUB_TOKEN to pull, and nothing is pushed",
    "aurora-trial-families.yml": "read-only arm64 image builds (multi-gigabyte) with no secret, login or push; the token is the same for every persona",
    "aurora-trial.yml": "read-only arm64 image builds (multi-gigabyte) with no secret, login or push; the token is the same for every persona",
    "build-icefish.yml": "builds multi-gigabyte NixOS images and boots them under KVM; Push and Sign are guarded off on pull_request",
    "build-toolchain.yml": "builds the bootc toolchain tarballs without publishing; the login and push steps are guarded off on pull_request and checkout does not persist credentials",
    "check-download-checksums.yml": "read-only download verification; no secret or write path",
    "coverage-upload.yml": "uploads one coverage report to Codecov and runs no repository code; a fork gets no OIDC token, and the static fork-safety test covers that",
    "sigpolicy-vm.yml": "installs and boots a multi-gigabyte published image under KVM",
    "corral-boot-gate.yml": "boots two multi-gigabyte published images under KVM",
    "guppy-pantheon-image-probe.yml": "multi-hour uncached guppy:pantheon image build; read-only token, no secret, never publishes",
    "guppy-pantheon-overlay-probe.yml": "multi-hour Portage build in the Gentoo stage3; read-only token, no secret, never publishes",
    "hybrid-third-party.yml": "multi-hour medium build and QEMU boots; same-repository head only, read-only token, never publishes",
    "branded-journey.yml": "label-gated image builds and QEMU run under KVM; same-repository head only, no write scope",
    "image-installer.yml": "label-gated multi-hour QEMU run under KVM; same-repository head only, never publishes",
    "installer-disk-scenarios.yml": "multi-hour medium build and QEMU boots; same-repository head only, read-only token, never publishes",
    "installer-fisherman-pins.yml": "read-only cross-repository check; no secret or write path",
    "iso-e2e.yml": "builds or boots a live ISO under privileged KVM",
    "publish-proof.yml": "read-only proof against a registry inside the job; needs Docker, no secret or write path",
    "pr.yml": "entry workflow: one read-only changes job, then calls lint.yml, test.yml and gnome-setup-series.yml (classified here on their own)",
    "gnome-setup-series.yml": "read-only Rust build of the gnome-setup patch series in a container; no secret or write path",
    "lint.yml": "read-only lint lane; no secret or write path",
    "test.yml": "read-only test lane; OIDC is covered by the static fork-safety test",
    "nvidia-sync.yml": "the pull_request job is a read-only `nvidia-sync.py --check`; the write sync job never runs on pull_request",
    "live-iso-bootc.yml": "builds a multi-gigabyte live ISO",
    "ratchet.yml": "read-only count-ratchet check of .ratchet.toml; no secret or write path",
    "tuna-pr-images.yml": "builds eleven multi-gigabyte images through the reusable build workflow",
    "validate-renovate.yaml": "read-only configuration validation; no secret or write path",
}

SIMULATION_JOBS = {
    "drop-bot-review-requests.yml": "drop",
    "just-fix.yml": "format-pr",
    "matrix-status.yml": "regenerate",
    "pr-nudges.yml": "remind",
}


def _permissions(value: object) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    return {
        str(scope): str(level)
        for scope, level in value.items()
        if isinstance(scope, str) and isinstance(level, str)
    }


def workflow_permissions(workflow: str) -> dict[str, dict[str, str]]:
    path = WORKFLOWS / workflow
    if not path.is_file():
        return {}
    document = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    top = _permissions(document.get("permissions"))
    result = {}
    for job, body in (document.get("jobs") or {}).items():
        job_permissions = body.get("permissions") if isinstance(body, dict) else None
        result[job] = _permissions(job_permissions) if job_permissions is not None else dict(top)
    return result

PERSONAS = {
    "first-time-external": {
        "actor": "fork-simulation-newcomer",
        "association": "FIRST_TIME_CONTRIBUTOR",
        "actor_type": "User",
        "same_repo": False,
    },
    "same-repo-contributor": {
        "actor": "fork-simulation-contributor",
        "association": "MEMBER",
        "actor_type": "User",
        "same_repo": True,
    },
    "renovate": {
        "actor": "renovate[bot]",
        "association": "CONTRIBUTOR",
        "actor_type": "Bot",
        "same_repo": True,
    },
}


def triggers(document: dict) -> dict:
    value = document.get("on", document.get(True, {}))
    if isinstance(value, str):
        return {value: None}
    if isinstance(value, list):
        return dict.fromkeys(value)
    return value or {}


LOCAL_CALLS = ("$/.github/workflows/", "./.github/workflows/")


def pull_request_workflows() -> list[str]:
    """Workflows that run on pull_request, directly or called by an entry
    workflow named pr.yml (lint.yml, test.yml, gnome-setup-series.yml).
    Calls from other PR workflows
    (tuna-pr-images.yml -> reusable-build-image.yml) are reviewed with their
    caller, as before."""
    documents = {
        path.name: yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for path in sorted(WORKFLOWS.glob("*.y*ml"))
    }
    result = {name for name, doc in documents.items() if "pull_request" in triggers(doc)}
    pending = [name for name in result if name == "pr.yml"]
    while pending:
        for job in (documents[pending.pop()].get("jobs") or {}).values():
            uses = str((job or {}).get("uses", ""))
            if not uses.startswith(LOCAL_CALLS):
                continue
            called = uses.split("/.github/workflows/", 1)[1]
            if called in documents and called not in result:
                result.add(called)
                pending.append(called)
    return sorted(result)


def matrix() -> list[dict[str, str]]:
    return [
        {"workflow": workflow, "persona": persona}
        for workflow in SIMULATED
        for persona in PERSONAS
    ]


def event(
    persona: str,
    repository: str,
    head_sha: str,
    base_sha: str,
    workflow: str = "synthetic-workflow.yml",
) -> dict:
    profile = PERSONAS[persona]
    owner, _ = repository.split("/", 1)
    head_repo = repository if profile["same_repo"] else f"{profile['actor']}/tunaos"
    branch = f"fork-simulation/{persona}"
    user = {"login": profile["actor"], "type": profile["actor_type"]}
    return {
        "simulation_fixture": {
            "workflow": workflow,
            "permissions": workflow_permissions(workflow),
            "pull_request": {
                "number": 1,
                "files": [f".github/workflows/{workflow}"],
                "reviewers": ["fork-simulation-reviewer"],
                "comments": [],
            },
        },
        "action": "opened",
        "number": 1,
        "repository": {
            "full_name": repository,
            "default_branch": "main",
            "owner": {"login": owner},
        },
        "sender": user,
        "pull_request": {
            "number": 1,
            "draft": False,
            "author_association": profile["association"],
            "user": user,
            "head": {
                "label": f"{profile['actor']}:{branch}",
                "ref": branch,
                "sha": head_sha,
                "repo": {
                    "fork": not profile["same_repo"],
                    "full_name": head_repo,
                },
            },
            "base": {
                "label": f"{owner}:main",
                "ref": "main",
                "sha": base_sha,
                "repo": {"fork": False, "full_name": repository},
            },
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("matrix")
    subparsers.add_parser("classifications")
    actor_parser = subparsers.add_parser("actor")
    actor_parser.add_argument("persona", choices=PERSONAS)
    event_parser = subparsers.add_parser("event")
    event_parser.add_argument("--workflow", default="synthetic-workflow.yml")
    event_parser.add_argument("persona", choices=PERSONAS)
    event_parser.add_argument("--repository", required=True)
    event_parser.add_argument("--head-sha", required=True)
    event_parser.add_argument("--base-sha", required=True)
    args = parser.parse_args()

    if args.command == "matrix":
        print(json.dumps({"include": matrix()}, separators=(",", ":")))
    elif args.command == "classifications":
        print(json.dumps({"simulated": SIMULATED, "excluded": EXCLUDED}, sort_keys=True))
    elif args.command == "actor":
        print(PERSONAS[args.persona]["actor"])
    else:
        print(json.dumps(event(
            args.persona,
            args.repository,
            args.head_sha,
            args.base_sha,
            args.workflow,
        )))


if __name__ == "__main__":
    main()
