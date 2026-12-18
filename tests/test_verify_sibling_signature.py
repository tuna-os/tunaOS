"""The sibling signature gate reads the config and names the right workflow (#5125)."""
from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import tomllib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "verify-sibling-signature.sh"
WORKFLOW = ROOT / ".github" / "workflows" / "verify-sibling-signatures.yml"


def run(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    merged = {
        **os.environ,
        # The repository an in-tree sibling's workflow runs in. Fixed here:
        # another test module sets a lowercase one for the whole process.
        "GITHUB_REPOSITORY": "tuna-os/tunaOS",
        **(env or {}),
    }
    return subprocess.run(
        ["bash", str(SCRIPT), *args], capture_output=True, text=True, check=False, env=merged,
    )


def published() -> dict[str, tuple[str, str, str]]:
    """Return expected id -> (ref, repo, workflow) for published siblings and disk images."""
    data = tomllib.loads((ROOT / "tunaos.toml").read_text())
    out: dict[str, tuple[str, str, str]] = {}
    for s in data["sibling_images"]:
        if s.get("image") and s.get("workflow"):
            tag = s["desktops"][0].lower() if s.get("tag_per_desktop") else s.get("installer_tag", "latest")
            repo = s.get("repo", "tuna-os/tunaOS")
            out[s["id"]] = (f"{s['image']}:{tag}", repo, s["workflow"])
    for d in data.get("disk_images", []):
        publish_wf = f"{d['id']}-publish.yml"
        if (ROOT / ".github" / "workflows" / publish_wf).is_file():
            for desktop in d.get("desktops", []):
                tag = desktop.lower()
                out[f"{d['id']}:{tag}"] = (
                    f"ghcr.io/tuna-os/{d['id']}:{tag}",
                    "tuna-os/tunaOS",
                    publish_wf,
                )
    return out


def test_every_published_sibling_is_checked_against_its_own_workflow():
    result = run("--list")
    assert result.returncode == 0, result.stderr
    rows = {line.split()[0]: line.split() for line in result.stdout.splitlines()}
    expected = published()
    assert set(rows) == set(expected)
    for sid, (expected_ref, repo, workflow) in expected.items():
        _, ref, identity = rows[sid]
        assert ref == expected_ref
        assert re.escape(repo.split("/")[1]) in identity
        assert re.escape(workflow) in identity


def test_ubuntu_core_desktop_selects_all_published_desktop_tags():
    result = run("--list", "tromso", "brussels", "ubuntu-core-desktop")
    assert result.returncode == 0, result.stderr
    ids = [line.split()[0] for line in result.stdout.splitlines()]
    assert ids == ["tromso", "brussels", "ubuntu-core-desktop:gnome", "ubuntu-core-desktop:kde"]


def test_unpublished_sibling_is_skipped_and_unknown_id_fails():
    skipped = run("--list", "athens")
    assert skipped.returncode == 1
    assert "unpublished" in skipped.stderr
    unknown = run("--list", "no-such-sibling")
    assert unknown.returncode != 0
    assert "unknown sibling id" in unknown.stderr


def test_verify_uses_anonymous_docker_config_and_checks_all_targets_on_failure(tmp_path: Path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    calls_log = tmp_path / "cosign-calls.jsonl"
    caller_docker_cfg = tmp_path / "caller-docker-cfg"
    caller_docker_cfg.mkdir()
    (caller_docker_cfg / "config.json").write_text('{"auths":{"ghcr.io":{"auth":"secret"}}}')

    cosign = bindir / "cosign"
    cosign.write_text(
        f"""#!/usr/bin/env python3
import json, os, sys
from pathlib import Path

cfg_dir = Path(os.environ["DOCKER_CONFIG"])
record = {{
    "args": sys.argv[1:],
    "docker_config_empty": not (cfg_dir / "config.json").exists(),
    "docker_config_isolated": str(cfg_dir) != {str(caller_docker_cfg)!r},
}}
with open({str(calls_log)!r}, "a") as f:
    f.write(json.dumps(record) + "\\n")

ref = sys.argv[2]
if "tromso" in ref:
    print("Error: no signatures found for " + ref, file=sys.stderr)
    raise SystemExit(1)
print(json.dumps([{{"critical": {{"image": {{"docker-manifest-digest": "sha256:" + "a" * 64}}}}}}]))
"""
    )
    cosign.chmod(cosign.stat().st_mode | stat.S_IEXEC)

    result = run(
        "tromso", "brussels", "ubuntu-core-desktop",
        env={"PATH": f"{bindir}:{os.environ['PATH']}", "DOCKER_CONFIG": str(caller_docker_cfg)},
    )
    assert result.returncode == 1
    calls = [json.loads(line) for line in calls_log.read_text().splitlines()]
    assert len(calls) == 4
    for call in calls:
        assert call["docker_config_empty"] is True
        assert call["docker_config_isolated"] is True
        assert "--certificate-identity-regexp" in call["args"]
        assert "--certificate-oidc-issuer" in call["args"]
        assert "https://token.actions.githubusercontent.com" in call["args"]
    assert "FAIL tromso" in result.stderr
    assert "OK   brussels" in result.stdout
    assert "OK   ubuntu-core-desktop:gnome" in result.stdout
    assert "OK   ubuntu-core-desktop:kde" in result.stdout


def test_workflow_is_readonly_scheduled_and_sha_pinned():
    doc = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    on = doc.get("on", doc.get(True, {}))
    assert set(on) == {"schedule", "workflow_dispatch"}
    assert doc["permissions"] == {"contents": "read"}

    job = doc["jobs"]["verify"]
    assert "permissions" not in job
    # cosign comes from the checksum-verifying, retrying installer at a pinned
    # release, never the single-curl action (tunaOS#5812).
    assert not any(str(s.get("uses", "")).startswith("sigstore/cosign-installer@") for s in job["steps"])
    cosign_step = next(s for s in job["steps"] if "install-cosign.sh" in s.get("run", ""))
    assert re.search(r"install-cosign\.sh v\d+\.\d+\.\d+\b", cosign_step["run"]), cosign_step["run"]

    verify_step = next(s for s in job["steps"] if "run" in s and "verify-sibling-signature.sh" in s["run"])
    for target in ("tromso", "brussels", "ubuntu-core-desktop"):
        assert target in verify_step["run"]
