"""Harness that qualifies Hummingbird against the signed OCI package repo (#5926).

The shim override is exercised over real HTTP with no registry: every GHCR
access is stubbed to fail, so a request that leaked past the override shows up.
"""
from __future__ import annotations

import hashlib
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
        env = {"PATH": "/usr/bin:/bin", "TMPDIR": str(tmp), "TUNAOS_REPO_SHIM_USERS": str(tmp / "users")}
        if local:
            env["TUNAOS_REPO_SHIM_LOCAL"] = local
        result = subprocess.run(["bash", "-c", f"set -euo pipefail\n. {ROOT}/scripts/lib/repo-shim.sh\n{stubs}{block}\nwait"],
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
        isolation: str = "success", boot: str | None = None) -> Path:
    directory = root / name
    directory.mkdir()
    status = {"prepare": prepare, "build": build, "isolation": isolation}
    if boot is not None:
        status["boot"] = boot
    (directory / "status.json").write_text(json.dumps(status))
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
    result = harness().compare(arm(tmp_path, "control", *control), arm(tmp_path, "candidate", *candidate), "gnome")
    assert result["verdict"] == verdict


def test_compare_reports_the_difference(tmp_path):
    result = harness().compare(arm(tmp_path, "control", "success", A), arm(tmp_path, "candidate", "success", B), "gnome")
    assert result["control_only"] == ["bash\t0:5.3-1\tx86_64"]
    assert result["candidate_only"] == ["bash\t0:5.3-2\tx86_64"]


@pytest.mark.parametrize("kwargs", [{"prepare": "failure"}, {"isolation": "failure"}])
def test_an_unverified_or_leaking_candidate_never_passes(tmp_path, kwargs):
    result = harness().compare(arm(tmp_path, "control", "success", A),
                               arm(tmp_path, "candidate", "success", A, **kwargs), "gnome")
    assert result["verdict"] == "harness-error"


def test_a_missing_arm_is_a_harness_error(tmp_path):
    result = harness().compare(arm(tmp_path, "control", "success", A), tmp_path / "candidate", "gnome")
    assert result["verdict"] == "harness-error"


def test_isolation_needs_an_override_hit_and_no_mirror_read(tmp_path):
    log = tmp_path / "shim.log"
    unsigned = f"ghcr-repo-shim: local override {PREFIX}: /{PREFIX}repodata/repomd.xml -> 200\n"
    used = unsigned + unsigned.replace("repomd.xml", "repomd.xml.asc")
    log.write_text(used)
    harness().check_isolation([log])
    for bad in ("", unsigned, used + "ghcr-repo-shim: tuna-os/tunaos-repo/hummingbird-20251124-x86_64:current -> sha256:0\n"):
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


# ── Boot evidence ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("flavor,outcome,recorded", [
    ("gnome", "success", "passed"),
    ("tuna", "failure", "failed"),
    ("gnome", "skipped", "not-run"),
    ("gnome", "cancelled", "not-run"),
    ("gnome", "", "not-run"),
    ("cosmic", "skipped", "not-run"),
    ("cosmic", "success", "not-run"),
])
def test_status_records_the_boot_outcome(tmp_path, flavor, outcome, recorded):
    subprocess.run([sys.executable, str(ROOT / "scripts/qualify-hummingbird-oci.py"), "status", str(tmp_path),
                    "--flavor", flavor, "--prepare", "success", "--build", "success",
                    "--isolation", "success", "--boot", outcome], check=True)
    assert json.loads((tmp_path / "status.json").read_text())["boot"] == recorded


def compare_cli(tmp_path, flavor, boot, rpms=A):
    control = arm(tmp_path, "control", "success", A, boot="not-run")
    candidate = arm(tmp_path, "candidate", "success", rpms, boot=boot)
    run = subprocess.run([sys.executable, str(ROOT / "scripts/qualify-hummingbird-oci.py"), "compare",
                          "--flavor", flavor, str(control), str(candidate)],
                         capture_output=True, text=True, check=False)
    return run.returncode, json.loads(run.stdout)


@pytest.mark.parametrize("flavor", ["gnome", "tuna"])
def test_a_booted_candidate_with_the_same_packages_passes(tmp_path, flavor):
    code, result = compare_cli(tmp_path, flavor, "passed")
    assert (code, result["verdict"], result["overall"]) == (0, "same-package-set", "pass")
    assert result["boot"] == {"control": "not-run", "candidate": "passed"}


@pytest.mark.parametrize("flavor", ["gnome", "tuna"])
@pytest.mark.parametrize("boot", ["failed", "not-run", "skipped", None])
def test_a_failed_or_missing_boot_never_passes(tmp_path, flavor, boot):
    code, result = compare_cli(tmp_path, flavor, boot)
    assert (code, result["verdict"], result["overall"]) == (1, "same-package-set", "fail")
    assert result["boot"]["candidate"] == ("failed" if boot == "failed" else "not-run")


@pytest.mark.parametrize("boot", ["not-run", "passed", None])
def test_cosmic_boot_is_not_run_and_never_a_pass(tmp_path, boot):
    code, result = compare_cli(tmp_path, "cosmic", boot)
    assert result["boot"]["candidate"] == "not-run"
    assert (code, result["overall"]) == (0, "boot-not-run")


@pytest.mark.parametrize("flavor", ["cosmic", "gnome"])
def test_a_boot_cannot_rescue_a_package_difference(tmp_path, flavor):
    code, result = compare_cli(tmp_path, flavor, "passed", rpms=B)
    assert (code, result["verdict"], result["overall"]) == (1, "package-set-differs", "fail")


def test_the_workflow_boots_the_candidate_and_keeps_the_evidence():
    steps = yaml.safe_load(WORKFLOW.read_text())["jobs"]["build"]["steps"]
    by_id = {s["id"]: (i, s) for i, s in enumerate(steps) if "id" in s}
    index, boot = by_id["boot"]
    assert index > by_id["inventory"][0]
    assert "matrix.arm == 'candidate'" in boot["if"] and "matrix.flavor != 'cosmic'" in boot["if"]
    assert "always()" not in boot["if"]
    assert 'scripts/corral-boot-gate.sh localhost/hummingbird:qualify' in boot["run"]
    assert boot["env"]["TUNAOS_QCOW2_FILESYSTEM"] == "ext4"
    assert "matrix.flavor == 'tuna'" in boot["env"]["TUNAOS_GDM_LOGIN_CHECK"]
    keep = next(s for s in steps if "chown" in s.get("run", ""))
    assert "always()" in keep["if"] and "steps.boot.outcome" in keep["if"]
    for name in ("serial.log", "png", "timelapse.webm", "corral/result.json", "corral/diagnostics"):
        assert name in keep["run"]
    record = next(s for s in steps if " status " in s.get("run", ""))
    assert record["env"]["BOOT"] == "${{ steps.boot.outcome }}"


# ── R2 deny, metadata signatures and fail-closed verification (#5928) ────────


CHAINS = ("OUTPUT", "PREROUTING")


def rules(hit: tuple[str, str] | None = None, *, chains=CHAINS, count: int = 0) -> str:
    """`iptables -L` output: every rule at COUNT packets, HIT at one more."""
    return "".join(
        f"Chain {chain} (policy ACCEPT 0 packets, 0 bytes)\n" + "".join(
            f"  {count + int((chain, name) == hit)}  0 DROP udp -- * * 0.0.0.0/0 0.0.0.0/0 /* r2-deny:{name} */\n"
            for name in harness().DENIED)
        for chain in chains)


def stub(path: Path, body: str) -> None:
    path.write_text(f"#!/bin/sh\n{body}\n")
    path.chmod(0o755)


def deny_check(tmp_path, listing: str, ip6_listing: str | None = None) -> subprocess.CompletedProcess:
    for tool, text in (("iptables", listing), ("ip6tables", listing if ip6_listing is None else ip6_listing)):
        stub(tmp_path / tool, f"cat <<'EOF'\n{text}EOF")
    return subprocess.run([sys.executable, str(ROOT / "scripts/qualify-hummingbird-oci.py"), "deny", "check"],
                          env={"PATH": f"{tmp_path}:/usr/bin:/bin"}, capture_output=True, text=True, check=False)


@pytest.mark.parametrize("chain", CHAINS)
def test_a_request_to_a_denied_host_fails(tmp_path, chain):
    assert deny_check(tmp_path, rules()).returncode == 0
    for name in harness().DENIED:
        run = deny_check(tmp_path, rules(hit=(chain, name)))
        assert run.returncode == 1 and name in run.stderr


def test_absent_deny_rules_fail(tmp_path):
    assert deny_check(tmp_path, "").returncode == 1
    for chain in CHAINS:
        assert deny_check(tmp_path, rules(chains=(chain,))).returncode == 1
    assert deny_check(tmp_path, rules(), ip6_listing="").returncode == 1


def deny_on(tmp_path, monkeypatch, *, host: int = 1, container: int = 1, getent_exit: int = 2):
    """Run `deny on` with stub iptables and podman; HOST and CONTAINER are the counted packets."""
    module = harness()
    log = tmp_path / "calls.log"
    (tmp_path / "before").write_text(rules(chains=("OUTPUT",), count=host) + rules(chains=("PREROUTING",)))
    (tmp_path / "after").write_text(rules(chains=("OUTPUT",), count=host) +
                                    rules(chains=("PREROUTING",), count=container))
    listing = tmp_path / "listing"
    listing.write_text((tmp_path / "before").read_text())
    for tool in ("iptables", "ip6tables"):
        stub(tmp_path / tool, f'echo "{tool} $*" >> {log}\ncase "$*" in *-L*) cat {listing} ;; esac')
    stub(tmp_path / "podman", f'echo "podman $*" >> {log}\ncp {tmp_path}/after {listing}\nexit {getent_exit}')
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")

    def unresolved(*args):
        raise OSError("dropped")

    monkeypatch.setattr(module.socket, "getaddrinfo", unresolved)
    monkeypatch.setattr(sys, "argv", ["q", "deny", "on", "--image", "base-image"])
    return module.main(), log.read_text().splitlines()


def test_deny_on_drops_both_chains_and_protocols_then_zeroes(tmp_path, monkeypatch):
    code, calls = deny_on(tmp_path, monkeypatch)
    assert code == 0
    module = harness()
    for tool in ("iptables", "ip6tables"):
        for name in module.DENIED:
            for chain in CHAINS:
                for protocol in ("udp", "tcp"):
                    assert (f"{tool} -t mangle -I {chain} -p {protocol} --dport 53 -m string --algo bm --icase "
                            f"--hex-string {module.dns_wire(name)} -m comment --comment r2-deny:{name} -j DROP") in calls
        assert calls.index(f"{tool} -t mangle -Z") > max(i for i, c in enumerate(calls) if c.startswith("podman "))
    lookups = [c for c in calls if c.startswith("podman ")]
    assert len(lookups) == len(module.DENIED)
    for name, call in zip(module.DENIED, lookups):
        # The build's own resolver (build-image-inner.sh), from the default network.
        assert "--dns=8.8.8.8" in call and "--network" not in call
        assert "base-image getent hosts control-" in call and call.endswith(f".{name}")


@pytest.mark.parametrize("kwargs,message", [
    ({"container": 0}, "PREROUTING"),
    ({"host": 0}, "OUTPUT"),
    ({"getent_exit": 0}, "still resolves"),
])
def test_deny_on_fails_when_a_path_is_not_filtered(tmp_path, monkeypatch, capsys, kwargs, message):
    code, calls = deny_on(tmp_path, monkeypatch, **kwargs)
    assert code == 1
    assert message in capsys.readouterr().err
    assert "iptables -t mangle -Z" not in calls


def test_every_r2_route_is_denied_in_dns_wire_form():
    module = harness()
    assert set(module.DENIED) == {"repo.tunaos.org", "download.tunaos.org", "r2.dev", "r2.cloudflarestorage.com"}
    assert module.dns_wire("r2.dev") == "|02|r2|03|dev|00|"


def pull_with(tmp_path, monkeypatch, cosign_exit: int, key: Path | None = None) -> Path:
    module = harness()
    tools = tmp_path / "tools"
    tools.mkdir()
    ran = tmp_path / "transport-ran"
    (tools / "transport.py").write_text(f"open({str(ran)!r}, 'w')\n")
    monkeypatch.setattr(module, "TRANSPORT_SHA256",
                        hashlib.sha256((tools / "transport.py").read_bytes()).hexdigest())
    (tools / "cosign").write_text(f"#!/bin/sh\nexit {cosign_exit}\n")
    (tools / "cosign").chmod(0o755)
    if key:
        monkeypatch.setattr(module, "KEY", key)
    monkeypatch.setattr(sys, "argv", ["q", "pull", "--digest", "sha256:" + "0" * 64, "--tools", str(tools),
                                      "--destination", str(tmp_path / "repo"),
                                      "--evidence", str(tmp_path / "evidence")])
    assert module.main() == 1
    return ran


def test_a_failed_verification_stops_before_the_pull(tmp_path, monkeypatch):
    assert not pull_with(tmp_path, monkeypatch, cosign_exit=1).exists()


def test_a_missing_key_stops_before_the_pull(tmp_path, monkeypatch):
    assert not pull_with(tmp_path, monkeypatch, cosign_exit=0, key=tmp_path / "absent.gpg").exists()


@pytest.mark.parametrize("marker,url,value", [
    (True, "https://repo.tunaos.org/hummingbird/20251124-$basearch/", "1"),
    (False, "https://repo.tunaos.org/hummingbird/20251124-$basearch/", "0"),
    (True, "https://repo.tunaos.org/xfce/44-x86_64/", "0"),
])
def test_only_the_qualification_build_checks_hummingbird_metadata(marker, url, value):
    script = (f"getent() {{ return {0 if marker else 2}; }}\n. {ROOT}/build_scripts/lib/tunaos-repo.sh\n"
              'tunaos_repo_metadata_gpgcheck "$1"')
    run = subprocess.run(["bash", "-c", script, "-", url], capture_output=True, text=True, check=True)
    assert run.stdout.strip() == value


def shell_block(path: str, first: str, last: str) -> str:
    """The shipped lines of PATH up to LAST, from the nearest FIRST before it."""
    text = (ROOT / path).read_text()
    begin = text.rindex(first, 0, text.index(last))
    return text[begin:text.index(last, begin) + len(last)]


def marked(marker: bool, script: str, **env: str) -> str:
    """Run SCRIPT with lib/tunaos-repo.sh, with or without the qualification marker host."""
    prelude = (f"set -euo pipefail\ngetent() {{ return {0 if marker else 2}; }}\n"
               f". {ROOT}/build_scripts/lib/tunaos-repo.sh\n")
    return subprocess.run(["bash", "-c", prelude + script], check=True, capture_output=True, text=True,
                          env={"PATH": "/usr/bin:/bin", "TUNAOS_REPO_SHIM_PRESENT": "1", **env}).stdout


@pytest.mark.parametrize("local,added", [
    (f"{PREFIX}=/oci-repo", True),
    ("", False),
    ("xfce/44-x86_64/=/oci-repo", False),
])
def test_the_build_engine_adds_the_marker_host_only_for_the_signed_index(local, added):
    block = shell_block("scripts/build-image-inner.sh", 'BUILD_ARGS+=("--add-host" "tunaos-repo.internal:',
                        "# Opt-in proof")
    env = {"TUNAOS_REPO_SHIM_HOST": "host-gateway"}
    if local:
        env["TUNAOS_REPO_SHIM_LOCAL"] = local
    out = marked(False, f'BUILD_ARGS=()\n{block}\nprintf "%s\\n" "${{BUILD_ARGS[@]}}"', **env)
    assert ("tunaos-repo-signed.internal:127.0.0.1" in out.splitlines()) == added


@pytest.mark.parametrize("marker", [True, False])
def test_the_base_stage_repo_checks_metadata_only_with_the_marker(tmp_path, marker):
    block = shell_block("build_scripts/10-base-packages.sh",
                        "tunaos_repo_filter >/etc/yum.repos.d/tunaos-hummingbird.repo",
                        "\t\t/etc/yum.repos.d/tunaos-hummingbird.repo\n")
    marked(marker, block.replace("/etc/yum.repos.d", str(tmp_path)))
    repo = (tmp_path / "tunaos-hummingbird.repo").read_text().splitlines()
    assert [line for line in repo if line.startswith("repo_gpgcheck=")] == [f"repo_gpgcheck={int(marker)}"]
    assert "gpgcheck=1" in repo


@pytest.mark.parametrize("marker", [True, False])
def test_the_desktop_stage_repo_checks_metadata_only_with_the_marker(tmp_path, marker):
    block = shell_block("build_scripts/desktop/install-desktop.sh", '{\n\t\t\techo "[${_TD_RN}]"',
                        '>"/etc/yum.repos.d/${_TD_RN}.repo"')
    marked(marker, block.replace("/etc/yum.repos.d", str(tmp_path)), _TD_RN="tunaos-hummingbird",
           _TD_RB="https://repo.tunaos.org/hummingbird/20251124-$basearch/", _TD_RU="false", _TD_RP="5")
    repo = (tmp_path / "tunaos-hummingbird.repo").read_text().splitlines()
    assert f"repo_gpgcheck={int(marker)}" in repo and "gpgcheck=1" in repo


def test_the_workflow_denies_r2_before_the_candidate_build_and_keeps_the_proof():
    steps = yaml.safe_load(WORKFLOW.read_text())["jobs"]["build"]["steps"]
    ids = [s.get("id") for s in steps]
    deny = steps[ids.index("deny")]
    assert ids.index("prepare") < ids.index("deny") < ids.index("build")
    assert deny["if"] == "matrix.arm == 'candidate'"
    run = deny["run"]
    assert run.index("get-base-image.sh hummingbird") < run.index("podman pull") < run.index("deny on --image")
    check = steps[ids.index("isolation")]["run"]
    assert "deny check" in check and "deny-proof.txt" in check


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
