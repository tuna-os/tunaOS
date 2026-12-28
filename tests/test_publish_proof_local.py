"""The throwaway-registry publish proof (#3801, RFC 016).

The real run needs docker, podman, skopeo and cosign and happens in
publish-proof.yml. Here command stubs stand in for them, so these tests cover
the script's own logic: what it logs in with, what it refuses, and cleanup.
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess

import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/publish-proof-local.sh"
WORKFLOW = ROOT / ".github/workflows/publish-proof.yml"

# One stub for every tool. A login writes "ok" to the auth store the tool would
# use; a registry operation without that "ok" is refused, unless OPEN_REGISTRY
# simulates a registry that forgot to require authentication. The registry
# speaks plain HTTP: podman and skopeo fail unless told so by a route the real
# tool reads. Only podman reads CONTAINERS_REGISTRIES_CONF.
STUB = r"""#!/usr/bin/env bash
tool="$(basename "$0")"
printf '%s %s\n' "$tool" "$*" >>"$STUB_LOG"
case "$tool" in
htpasswd) read -r _; echo "user:hash"; exit 0 ;;
curl) exit 0 ;;
esac
store="${REGISTRY_AUTH_FILE:-}"
[[ "$tool" == docker || "$tool" == cosign ]] && store="$DOCKER_CONFIG/config.json"
for arg in "$@"; do
	case "$arg" in
	--authfile=* | --src-authfile=* | --dest-authfile=*) store="${arg#*=}" ;;
	esac
done
plain_http() {
	local conf="$HOME/.config/containers/registries.conf" arg
	[[ "$tool" == podman || "$tool" == skopeo ]] || return 0
	for arg in "${args[@]}"; do
		[[ "$arg" == --tls-verify=false ]] && return 0
		[[ "$tool $arg" == "skopeo --src-tls-verify=false" ]] && return 0
	done
	[[ "$tool" == podman ]] && conf="${CONTAINERS_REGISTRIES_CONF:-$conf}"
	grep -A1 -Fx 'location = "localhost:5000"' "$conf" 2>/dev/null |
		grep -qx 'insecure = true' && return 0
	echo "http: server gave HTTP response to HTTPS client" >&2
	exit 1
}
args=("$@")
case "$1" in
login | push | pull | copy) plain_http ;;
esac
authed() {
	[[ -n "${OPEN_REGISTRY:-}" ]] || grep -q ok "$store" 2>/dev/null || {
		echo "unauthorized: authentication required" >&2
		exit 1
	}
}
case "$1" in
login) cat >/dev/null; echo ok >"$store" ;;
push)
	authed
	for arg in "$@"; do
		[[ "$arg" == --digestfile=* ]] && printf 'sha256:%064d' 7 >"${arg#*=}"
	done
	;;
pull | copy | sign | verify) authed ;;
generate-key-pair) : ;;
import) cat >/dev/null ;;
esac
exit 0
"""


def run(tmp_path, **extra):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for tool in ("docker", "podman", "skopeo", "cosign", "htpasswd", "curl"):
        path = bindir / tool
        path.write_text(STUB)
        path.chmod(0o755)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    home = tmp_path / "home"
    home.mkdir()
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("TUNAOS_", "GITHUB_", "CONTAINERS_"))}
    env.update(PATH=f"{bindir}:{env['PATH']}", STUB_LOG=str(tmp_path / "log"),
               TMPDIR=str(scratch), HOME=str(home), GITHUB_ACTIONS="true", **extra)
    result = subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=60)
    log = (tmp_path / "log").read_text() if (tmp_path / "log").exists() else ""
    return result, log, scratch


def test_proof_logs_in_each_tool_signs_the_digest_and_cleans_up(tmp_path):
    result, log, scratch = run(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    destination = "localhost:5000/publish-proof"
    for tool in ("podman", "skopeo", "docker", "cosign"):
        assert f"publish login: {tool} -> {destination}" in result.stderr
    digest = "sha256:" + "7".zfill(64)
    signed = [line for line in log.splitlines() if line.startswith("cosign sign ")]
    assert len(signed) == 1 and signed[0].endswith(f"@{digest}")
    assert "--tlog-upload=false" in signed[0] and "--use-signing-config=false" in signed[0]
    assert f"image digest: {digest}" in result.stdout
    assert "@sha256:" in next(line for line in log.splitlines() if line.startswith("docker run "))
    assert "docker rm -f" in log
    assert list(scratch.iterdir()) == []


def test_password_is_masked_and_never_an_argument(tmp_path):
    result, log, _ = run(tmp_path)
    masks = [line.removeprefix("::add-mask::") for line in result.stdout.splitlines()
             if line.startswith("::add-mask::")]
    assert len(masks) == 2
    for secret in masks:
        assert result.stdout.count(secret) == 1 and secret not in result.stderr
    assert masks[1] not in log


def test_proof_fails_when_the_registry_accepts_anonymous_writes(tmp_path):
    result, log, scratch = run(tmp_path, OPEN_REGISTRY="1")
    assert result.returncode != 0
    assert "was not refused" in result.stderr
    assert "docker rm -f" in log and list(scratch.iterdir()) == []


def test_workflow_holds_no_credential_and_no_write_permission():
    text = WORKFLOW.read_text()
    workflow = yaml.safe_load(text)
    assert workflow["permissions"] == {"contents": "read"}
    assert set(workflow[True]) == {"workflow_dispatch", "pull_request"}
    assert "scripts/publish-proof-local.sh" in workflow[True]["pull_request"]["paths"]
    for job in workflow["jobs"].values():
        assert "environment" not in job and "permissions" not in job
    assert "secrets." not in text
