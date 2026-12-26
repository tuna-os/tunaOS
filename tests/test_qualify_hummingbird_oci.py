"""Harness that qualifies Hummingbird against the signed OCI package repo (#5926).

The shim override is exercised over real HTTP with no registry: every GHCR
access is stubbed to fail, so a request that leaked past the override shows up.
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
PREFIX = "hummingbird/20251124-x86_64/"
WORKFLOW = ROOT / ".github/workflows/qualify-hummingbird-oci.yml"


def load(name: str, path: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


shim = load("ghcr_repo_shim_local", "scripts/ghcr-repo-shim.py")


@pytest.fixture
def served(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    (repo / "repodata").mkdir(parents=True)
    (repo / "repodata/repomd.xml").write_bytes(b"<local/>")
    (tmp_path / "secret").write_bytes(b"secret")
    (repo / "escape").symlink_to(tmp_path / "secret")
    registry: list[str] = []

    def no_registry(self):
        registry.append(self.name)
        raise RuntimeError("no registry in tests")

    monkeypatch.setattr(shim.Artifact, "index", no_registry)
    handler = type("H", (shim.Handler,), {
        "routes": shim.load_routes(ROOT / "scripts/ghcr-repo-routes.json"),
        "local": dict([shim.parse_local(f"{PREFIX}={repo}")]),
        "artifacts": {},
    })
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/", registry
    server.shutdown()
    server.server_close()


def fetch(url: str, method: str = "GET") -> tuple[int, bytes, str | None]:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method=method), timeout=10) as r:
            return r.status, r.read(), r.headers.get("Content-Length")
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers.get("Content-Length")


def test_override_serves_get_and_head_from_the_directory(served, capfd):
    base, registry = served
    assert fetch(f"{base}{PREFIX}repodata/repomd.xml") == (200, b"<local/>", "8")
    assert fetch(f"{base}{PREFIX}repodata/repomd.xml", "HEAD") == (200, b"", "8")
    assert registry == []
    assert "local override" in capfd.readouterr().err


@pytest.mark.parametrize("method", ["GET", "HEAD"])
def test_a_missing_local_file_is_404_with_no_fallback(served, method):
    base, registry = served
    assert fetch(f"{base}{PREFIX}repodata/absent.xml", method)[0] == 404
    assert fetch(f"{base}{PREFIX}", method)[0] == 404
    assert registry == []


@pytest.mark.parametrize("path", [
    "../secret", "%2e%2e/secret", "..%2fsecret", "repodata/%2e%2e/%2e%2e/secret",
    "%2fetc/hostname", "escape", "%00",
])
def test_the_override_refuses_to_leave_the_directory(served, path):
    base, registry = served
    status, body, _ = fetch(f"{base}{PREFIX}{path}")
    assert status in (400, 404)
    assert b"secret" not in body
    assert registry == []


def test_paths_outside_the_prefix_still_read_the_registry(served):
    base, registry = served
    assert fetch(f"{base}hummingbird/20251124-aarch64/repodata/repomd.xml")[0] == 502
    assert registry == ["tuna-os/tunaos-repo/hummingbird-20251124-aarch64"]


@pytest.mark.parametrize("spec", ["", "noequals", "=/tmp", "x=/tmp", "/x/=/tmp", "x/=/does/not/exist"])
def test_a_bad_override_is_rejected_at_start(spec):
    with pytest.raises(ValueError):
        shim.parse_local(spec)


def test_no_override_by_default():
    assert shim.Handler.local == {}


def test_the_build_engine_passes_the_override_and_never_reuses_a_shim():
    """Run the engine's shim block with stub curl and python3."""
    text = (ROOT / "scripts/build-image-inner.sh").read_text()
    block = text[text.index("TUNAOS_REPO_SHIM_PORT=8735"):text.index("# Rootful builders")]

    def run(healthy: bool, local: str, tmp: Path):
        stubs = (
            f"curl() {{ {'return 0' if healthy else '[[ -f $TMPDIR/started ]]'}; }}\n"
            'python3() { echo "$@" >"$TMPDIR/args"; : >"$TMPDIR/started"; }\n'
        )
        env = {"PATH": "/usr/bin:/bin", "TMPDIR": str(tmp)}
        if local:
            env["TUNAOS_REPO_SHIM_LOCAL"] = local
        result = subprocess.run(["bash", "-c", f"set -euo pipefail\n{stubs}{block}\nwait"],
                                env=env, capture_output=True, text=True, timeout=30)
        args = (tmp / "args").read_text() if (tmp / "args").exists() else ""
        return result, args

    import tempfile
    with tempfile.TemporaryDirectory() as d:
        result, args = run(False, "p/=/d", Path(d))
        assert result.returncode == 0, result.stderr
        assert "--local p/=/d" in args
    with tempfile.TemporaryDirectory() as d:
        result, args = run(False, "", Path(d))
        assert result.returncode == 0, result.stderr
        assert "--local" not in args
    with tempfile.TemporaryDirectory() as d:
        result, args = run(True, "p/=/d", Path(d))
        assert result.returncode != 0 and args == ""
    with tempfile.TemporaryDirectory() as d:
        result, args = run(True, "", Path(d))
        assert result.returncode == 0 and args == ""


# ── Harness script ───────────────────────────────────────────────────────────


def harness():
    return load("qualify_hummingbird_oci", "scripts/qualify-hummingbird-oci.py")


def arm(root: Path, name: str, build: str, rpms: str | None, prepare: str = "success",
        isolation: str = "success") -> Path:
    directory = root / name
    directory.mkdir()
    (directory / "status.json").write_text(json.dumps(
        {"prepare": prepare, "build": build, "isolation": isolation}))
    if rpms is not None:
        (directory / "rpm-qa.tsv").write_text(rpms)
    return directory


A = "bash\t0:5.3-1\tx86_64\nzlib\t0:1.3-1\tx86_64\n"
B = "bash\t0:5.3-2\tx86_64\nzlib\t0:1.3-1\tx86_64\n"


@pytest.mark.parametrize("control,candidate,verdict", [
    (("success", A), ("success", A), "same-package-set"),
    (("success", A), ("success", B), "package-set-differs"),
    (("failure", None), ("failure", None), "both-arms-failed"),
    (("success", A), ("failure", None), "candidate-only-failure"),
    (("failure", None), ("success", A), "control-only-failure"),
    (("success", A), ("success", None), "harness-error"),
    (("success", ""), ("success", ""), "harness-error"),
])
def test_compare_tells_the_failures_apart(tmp_path, control, candidate, verdict):
    result = harness().compare(arm(tmp_path, "control", *control), arm(tmp_path, "candidate", *candidate))
    assert result["verdict"] == verdict


def test_compare_reports_the_difference(tmp_path):
    result = harness().compare(arm(tmp_path, "control", "success", A), arm(tmp_path, "candidate", "success", B))
    assert result["control_only"] == ["bash\t0:5.3-1\tx86_64"]
    assert result["candidate_only"] == ["bash\t0:5.3-2\tx86_64"]


@pytest.mark.parametrize("kwargs", [{"prepare": "failure"}, {"isolation": "failure"}])
def test_an_unverified_or_leaking_candidate_never_passes(tmp_path, kwargs):
    result = harness().compare(arm(tmp_path, "control", "success", A),
                               arm(tmp_path, "candidate", "success", A, **kwargs))
    assert result["verdict"] == "harness-error"


def test_a_missing_arm_is_a_harness_error(tmp_path):
    result = harness().compare(arm(tmp_path, "control", "success", A), tmp_path / "candidate")
    assert result["verdict"] == "harness-error"


def test_isolation_needs_an_override_hit_and_no_mirror_read(tmp_path):
    log = tmp_path / "shim.log"
    used = f"ghcr-repo-shim: local override {PREFIX}: /{PREFIX}repodata/repomd.xml -> 200\n"
    log.write_text(used)
    harness().check_isolation([log])
    for bad in ("", used + "ghcr-repo-shim: tuna-os/tunaos-repo/hummingbird-20251124-x86_64:current -> sha256:0\n"):
        log.write_text(bad)
        with pytest.raises(ValueError):
            harness().check_isolation([log])
    with pytest.raises(ValueError):
        harness().check_isolation([])


def test_a_build_that_failed_early_is_not_an_isolation_failure(tmp_path):
    log = tmp_path / "shim.log"
    log.write_text("")
    harness().check_isolation([log], built=False)
    log.write_text("ghcr-repo-shim: tuna-os/tunaos-repo/hummingbird-20251124-x86_64:current -> sha256:0\n")
    with pytest.raises(ValueError):
        harness().check_isolation([log], built=False)


def test_the_tools_are_pinned():
    module = harness()
    pins = json.loads((ROOT / "scripts/diagnostics/rpm_rehearsal.json").read_text())
    sources = module.tool_sources()
    assert sources["cosign"][1] == pins["cosign_sha256"]
    assert sources["oras.tar.gz"][1] == pins["oras_archive_sha256"]
    url, checksum = sources["transport.py"]
    assert module.TRANSPORT_COMMIT in url and len(module.TRANSPORT_COMMIT) == 40
    assert checksum == module.TRANSPORT_SHA256
    assert module.IDENTITY.endswith("/publish-build-chain-rpms.yml@refs/heads/main")


@pytest.mark.parametrize("value", ["latest", "sha256:12", "ghcr.io/evil/x@sha256:" + "0" * 64, "sha256:" + "0" * 64 + "\nx"])
def test_only_a_digest_is_accepted(value):
    with pytest.raises(ValueError):
        harness().reference(value)


def test_flavors_are_an_allowlist():
    module = harness()
    assert module.flavors('["cosmic","gnome","tuna"]') == ["cosmic", "gnome", "tuna"]
    for bad in ('[]', '["kde"]', '"gnome"', '["gnome; true"]', 'x'):
        with pytest.raises(ValueError):
            module.flavors(bad)


# ── Workflow ─────────────────────────────────────────────────────────────────


def test_the_workflow_is_manual_read_only_and_publishes_nothing():
    text = WORKFLOW.read_text()
    document = yaml.safe_load(text)
    triggers = document.get("on", document.get(True))
    assert set(triggers) == {"workflow_dispatch"}
    assert document["permissions"] == {"contents": "read"}
    assert json.loads(triggers["workflow_dispatch"]["inputs"]["flavors"]["default"]) == ["cosmic", "gnome", "tuna"]
    assert "secrets." not in text
    for verb in ("podman push", "buildah push", "cosign sign", "oras push", "skopeo copy", "podman login"):
        assert verb not in text
    for job in document["jobs"].values():
        assert "permissions" not in job and "environment" not in job
        for step in job["steps"]:
            assert "${{" not in step.get("run", ""), step.get("name")


def test_each_flavor_builds_both_arms_on_separate_runners():
    jobs = yaml.safe_load(WORKFLOW.read_text())["jobs"]
    strategy = jobs["build"]["strategy"]
    assert strategy["fail-fast"] is False
    assert strategy["matrix"]["arm"] == ["control", "candidate"]
    assert "fromJson(needs.resolve.outputs.flavors)" in strategy["matrix"]["flavor"]
    assert jobs["compare"]["strategy"]["fail-fast"] is False
    build = next(s for s in jobs["build"]["steps"] if s.get("id") == "build")
    assert '"$just" build hummingbird "$FLAVOR" linux/amd64 1' in build["run"]
    assert "cache" not in build["run"].lower()
    upload = jobs["build"]["steps"][-1]
    assert upload["if"] == "always()" and upload["with"]["retention-days"] == 30
