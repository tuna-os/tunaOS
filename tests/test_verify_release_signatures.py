"""The read-only release-key signature check of published tags (#4695, SECURITY.md precondition 1).

A fake registry (skopeo) and a fake cosign stand in for ghcr.io: each ref maps
to a manifest, and each digest to a cosign outcome.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import stat
import sys
import textwrap
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / ".github/scripts/verify-release-signatures.py"
WORKFLOW = ROOT / ".github/workflows/verify-release-signatures.yml"


def load():
    spec = importlib.util.spec_from_file_location("verify_release_signatures", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def digest_of(raw: str) -> str:
    return "sha256:" + hashlib.sha256(raw.encode()).hexdigest()


def child(arch: str, seed: str) -> dict:
    return {"mediaType": "application/vnd.oci.image.manifest.v1+json", "digest": "sha256:" + seed * 64,
            "platform": {"os": "linux", "architecture": arch}}


ATTESTATION = {"mediaType": "application/vnd.oci.image.manifest.v1+json", "digest": "sha256:" + "e" * 64,
               "platform": {"os": "unknown", "architecture": "unknown"}}
INDEX = json.dumps({"mediaType": "application/vnd.oci.image.index.v1+json",
                    "manifests": [child("amd64", "a"), child("arm64", "b"), ATTESTATION]})


def install_fakes(tmp_path: Path, manifests: dict[str, str], outcomes: dict[str, tuple[int, str]]):
    """manifests: ref -> raw manifest or 'ERROR:<text>'; outcomes: digest -> (code, stderr)."""
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"manifests": manifests, "outcomes": outcomes}))
    log = tmp_path / "cosign.log"
    skopeo = tmp_path / "skopeo"
    skopeo.write_text(textwrap.dedent(f"""\
        #!{sys.executable}
        import json, sys
        ref = sys.argv[-1].removeprefix("docker://")
        value = json.load(open({str(state)!r}))["manifests"].get(ref, "ERROR:manifest unknown")
        if value.startswith("ERROR:"):
            sys.stderr.write(value[6:] + "\\n")
            sys.exit(1)
        sys.stdout.write(value)
    """))
    cosign = tmp_path / "cosign"
    cosign.write_text(textwrap.dedent(f"""\
        #!{sys.executable}
        import json, sys
        ref = sys.argv[-1]
        open({str(log)!r}, "a").write(" ".join(sys.argv[1:]) + "\\n")
        code, err = json.load(open({str(state)!r}))["outcomes"].get(ref.split("@")[1], [1, "no signatures found"])
        sys.stderr.write(err + "\\n")
        sys.exit(code)
    """))
    for tool in (skopeo, cosign):
        tool.chmod(tool.stat().st_mode | stat.S_IXUSR)
    return skopeo, cosign, log


def run_check(module, tmp_path, monkeypatch, manifests, outcomes, repositories=("yellowfin",)):
    skopeo, cosign, log = install_fakes(tmp_path, manifests, outcomes)
    monkeypatch.setenv("SKOPEO", str(skopeo))
    monkeypatch.setenv("COSIGN", str(cosign))
    out = tmp_path / "report.json"
    args = ["--output", str(out), "--summary", str(tmp_path / "summary.md"), "--workers", "2"]
    for repository in repositories:
        args += ["--repository", repository]
    code = module.main(args)
    return code, json.loads(out.read_text()), log


def everything_in(module, repository, manifest):
    tags = module.consumer_tags(module.tunaos_config.load())[repository]
    return {f"ghcr.io/tuna-os/{repository}:{tag}": manifest for tag in tags}


def signed_outcomes():
    return {digest: [0, ""] for digest in (digest_of(INDEX), "sha256:" + "a" * 64, "sha256:" + "b" * 64)}


def test_every_tag_signed_passes_and_checks_the_index_and_each_platform(tmp_path, monkeypatch):
    module = load()
    code, report, log = run_check(module, tmp_path, monkeypatch,
                                  everything_in(module, "yellowfin", INDEX), signed_outcomes())
    assert code == 0
    assert report["summary"]["unsigned"] == report["summary"]["error"] == 0
    first = report["refs"][0]
    assert [m["platform"] for m in first["manifests"]] == ["index", "linux/amd64", "linux/arm64"]
    verified = log.read_text().splitlines()
    assert all("--new-bundle-format=false" in line and "tuna-os.pub" in line for line in verified)
    assert f"ghcr.io/tuna-os/yellowfin@{'sha256:' + 'e' * 64}" not in log.read_text()


def test_an_unsigned_platform_manifest_fails_the_ref(tmp_path, monkeypatch):
    module = load()
    outcomes = signed_outcomes()
    outcomes["sha256:" + "b" * 64] = [1, "Error: no signatures found"]
    code, report, _ = run_check(module, tmp_path, monkeypatch, everything_in(module, "yellowfin", INDEX), outcomes)
    assert code == 1
    assert {r["status"] for r in report["refs"]} == {"unsigned"}
    assert "linux/arm64" in report["refs"][0]["detail"]


def test_a_registry_or_tool_failure_is_an_error_not_unsigned(tmp_path, monkeypatch):
    module = load()
    manifests = everything_in(module, "yellowfin", INDEX)
    missing = next(iter(manifests))
    manifests[missing] = "ERROR:manifest unknown"
    outcomes = signed_outcomes()
    outcomes["sha256:" + "a" * 64] = [1, "Error: GET https://ghcr.io/v2/: TOOMANYREQUESTS"]
    code, report, _ = run_check(module, tmp_path, monkeypatch, manifests, outcomes)
    by_ref = {r["ref"]: r for r in report["refs"]}
    assert code == 1
    assert by_ref[missing]["status"] == "error"
    assert by_ref[missing]["detail"].startswith("registry:")
    assert "unsigned" not in {r["status"] for r in report["refs"]}


def test_candidate_and_signing_tags_are_never_checked():
    module = load()
    config = {"variants": {"x": {"flavors": [
        {"id": "gnome", "build_image": True},
        {"id": "gnome-candidate", "build_image": True},
        {"id": "kde-signing", "build_image": True},
        {"id": "docs", "build_image": False},
    ]}}}
    assert module.consumer_tags(config) == {"x": ["gnome", "gnome-testing"]}


def test_tags_come_from_the_manifest_for_every_published_repository():
    module = load()
    tags = module.consumer_tags(module.tunaos_config.load())
    for repository in module.read_repositories():
        assert tags.get(repository), f"{repository} has no consumer tag in tunaos.toml"


def test_tags_follow_promotion_suffix_alias_and_hold_rules():
    module = load()
    config = {"variants": {
        "x": {"publish_name": "x", "aliases": ["xa"], "tag_suffix": "sid", "flavors": [
            {"id": "gnome", "build_image": True},
            {"id": "kde", "build_image": True, "promotion_hold": True},
        ]},
        "y": {"flavors": [{"id": "gnome", "build_image": True}]},
    }}
    assert module.consumer_tags(config) == {
        "x": ["gnome-sid", "gnome-sid-testing"],
        "xa": ["gnome-sid"],
        "y": ["gnome", "gnome-testing"],
    }


def test_real_manifest_tags_match_what_promotion_publishes():
    module = load()
    tags = module.consumer_tags(module.tunaos_config.load())
    assert "gnome-rawhide" in tags["bonito"] and "gnome-rawhide-testing" in tags["bonito"]
    assert "gnome-rawhide" in tags["fedora"] and "gnome-rawhide-testing" not in tags["fedora"]
    assert "gnome-sid" in tags["debian"] and "gnome-sid-testing" not in tags["debian"]
    assert "gnome" not in tags["flounder"] and "gnome-nvidia" not in tags["flounder"]
    assert "gnome" not in tags["debian"]
    for repository in ("guppy", "grouper"):
        assert "pantheon" not in tags.get(repository, [])
    for repository, found in tags.items():
        if repository not in module.read_repositories():
            continue
        assert not any(t.endswith(("-candidate", "-signing")) for t in found)


def test_an_unknown_repository_is_refused(tmp_path, monkeypatch):
    module = load()
    skopeo, cosign, _ = install_fakes(tmp_path, {}, {})
    monkeypatch.setenv("SKOPEO", str(skopeo))
    monkeypatch.setenv("COSIGN", str(cosign))
    assert module.main(["--repository", "not-a-repository"]) == 2


def test_the_workflow_is_read_only_and_manual():
    document = yaml.safe_load(WORKFLOW.read_text())
    triggers = document.get("on", document.get(True))
    assert set(triggers) == {"workflow_dispatch"}
    assert document["permissions"] == {"contents": "read", "packages": "read"}
    assert "secrets." not in WORKFLOW.read_text()
    assert "${{ inputs." not in "".join(
        step.get("run", "") for step in document["jobs"]["verify"]["steps"])
