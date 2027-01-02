"""Icefish is an in-tree sibling: icefish/, the root flake.nix and build-icefish.yml.

The flavor list has one source, the icefish record of tunaos.toml. The flake
reads it at evaluation and the workflow reads it in its resolve job. These
tests hold the two readers, the schema of an in-tree sibling, and the
knowledge the workflow carries over from tuna-os/icefish.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/build-icefish.yml"
FLAKE = ROOT / "flake.nix"
RESOLVER = ROOT / "scripts/icefish-flavors.py"
SPEC = importlib.util.spec_from_file_location("icefish_config_under_test", ROOT / "scripts/lib/tunaos_config.py")
config = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(config)


def record(document=None) -> dict:
    document = document or config.load()
    return next(s for s in document["sibling_images"] if s["id"] == "icefish")


def workflow() -> dict:
    return yaml.safe_load(WORKFLOW.read_text())


def triggers() -> dict:
    doc = workflow()
    return doc.get("on", doc.get(True))


def steps_text(job: str) -> str:
    return "\n".join(str(step.get("run", "")) for step in workflow()["jobs"][job]["steps"])


# ── the record and the schema ──────────────────────────────────────────────


def test_icefish_is_built_in_this_repository():
    icefish = record()
    assert "repo" not in icefish
    assert (ROOT / icefish["path"]).is_dir()
    assert (ROOT / ".github/workflows" / icefish["workflow"]) == WORKFLOW


@pytest.mark.parametrize("change", [
    {"repo": "tuna-os/icefish"},            # both repo and path
    {"path": None},                         # neither
    {"path": "../icefish"},
    {"path": "/icefish"},
    {"path": "icefish/../.."},
])
def test_an_in_tree_sibling_needs_exactly_one_relative_path(change):
    document = config.load()
    icefish = record(document)
    for key, value in change.items():
        if value is None:
            icefish.pop(key)
        else:
            icefish[key] = value
    with pytest.raises(config.ConfigError):
        config.validate(document)


# ── one flavor list ────────────────────────────────────────────────────────


def resolved(root: Path = ROOT) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(RESOLVER), "--root", str(root)],
                          capture_output=True, text=True)


def test_the_resolver_prints_base_then_the_lowercased_desktops():
    proc = resolved()
    assert proc.returncode == 0, proc.stderr
    flavors = json.loads(proc.stdout)
    assert flavors == ["base"] + [d.lower() for d in record()["desktops"]]


def test_the_resolver_follows_a_desktop_added_to_the_record(tmp_path):
    source = (ROOT / "tunaos.toml").read_text()
    head, sep, tail = source.partition('id = "icefish"')
    # A desktop the record does not list yet (the record rejects duplicates).
    assert "Hyprland" not in record()["desktops"]
    tail = re.sub(r'^desktops = \[', 'desktops = ["Hyprland", ', tail, count=1, flags=re.M)
    (tmp_path / "tunaos.toml").write_text(head + sep + tail)
    proc = resolved(tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)[:2] == ["base", "hyprland"]


def test_every_declared_desktop_has_a_module_and_a_flake_entry():
    flake = FLAKE.read_text()
    known = flake[flake.index("known = {"):flake.index("# base, then the desktops")]
    for desktop in record()["desktops"]:
        name = desktop.lower()
        assert (ROOT / "icefish/modules/desktops" / f"{name}.nix").is_file(), name
        assert re.search(rf"^\s+{name} = \{{", known, re.M), f"flake.nix known has no {name}"


def test_the_flake_reads_the_record_from_tunaos_toml():
    flake = FLAKE.read_text()
    assert "builtins.readFile ./tunaos.toml" in flake
    assert '"icefish"' in flake and "record.desktops" in flake
    # The installer pins are this tree's, not a second copy in flake inputs.
    assert "medium.fisherman_ref" in flake
    assert "installer-medium/frontends/gnome-setup/PIN" in flake
    inputs = flake[flake.index("inputs = {"):flake.index("outputs =")]
    assert "tuna-os/tunaOS" not in inputs and "tuna-os/installer" not in inputs


def test_derivations_read_filtered_sources_not_the_whole_tree():
    flake = FLAKE.read_text()
    assert "lib.fileset.toSource" in flake
    # Every Icefish file the outputs name comes from the filtered source.
    assert not re.search(r'(?<![\w/])\./(modules|pkgs|tests|patches)/', flake)


# ── the workflow ───────────────────────────────────────────────────────────


def test_the_matrix_comes_from_the_resolve_job():
    jobs = workflow()["jobs"]
    assert "scripts/icefish-flavors.py" in steps_text("resolve")
    assert jobs["build"]["strategy"]["matrix"]["flavor"] == (
        "${{ fromJSON(needs.changed.outputs.flavors || needs.resolve.outputs.flavors) }}")
    assert "needs.resolve.outputs.flavors" in str(jobs["eval"]["steps"])


def test_eval_checks_nix_formatting():
    flake = FLAKE.read_text()
    assert "formatter.${system}" in flake
    assert "nix fmt -- --ci" in steps_text("eval")


def test_the_workflow_runs_on_its_inputs_nightly_and_on_dispatch():
    on = triggers()
    assert on["schedule"] and "workflow_dispatch" in on
    for event in ("push", "pull_request"):
        paths = on[event]["paths"]
        for needed in ("icefish/**", "flake.nix", "flake.lock", "tunaos.toml",
                       "installer-medium/**", ".github/workflows/build-icefish.yml"):
            assert needed in paths, f"{event} paths miss {needed}"


def test_the_image_name_follows_the_repository_owner():
    assert workflow()["env"]["IMAGE"] == "ghcr.io/${{ github.repository_owner }}/icefish"
    assert "ghcr.io/tuna-os" not in WORKFLOW.read_text()


def test_the_vm_tests_keep_their_disks_on_runner_temp():
    text = steps_text("build")
    assert text.count('export TMPDIR="$RUNNER_TEMP" XDG_RUNTIME_DIR="$RUNNER_TEMP/xdg"') == 2


def test_only_main_pushes_and_signs():
    for step in workflow()["jobs"]["build"]["steps"]:
        if step.get("name") in ("Publish",) or "cosign-installer" in str(step.get("uses", "")):
            condition = step["if"]
            assert "github.ref == 'refs/heads/main'" in condition
            assert "github.event_name != 'pull_request'" in condition
            assert "matrix.flavor != 'niri'" in condition


# ── the key signature (#5491) ──────────────────────────────────────────────


SIGN_KEY = ROOT / "icefish/ci/sign-key.sh"
REF = "ghcr.io/example/icefish@sha256:" + "0" * 64


def owner() -> str:
    """The owner of the published image, which names its key file."""
    return record()["image"].split("/")[1]


def sign_key(tmp_path, key, status=0, as_function=False, ref=REF):
    """Run sign-key.sh with a stub cosign; return the process and its arguments."""
    log = tmp_path / "cosign.args"
    stub = f'printf "%s\\n" "$@" >"{log}"; exit {status}'
    env = {"PATH": f"{tmp_path}:/usr/bin:/bin", "COSIGN_PASSWORD": "pass-word-value"}
    if key is not None:
        env["COSIGN_PRIVATE_KEY"] = key
    command = ["bash", str(SIGN_KEY), ref]
    if as_function:
        # niri-gpu.sh has no cosign binary, only a shell function around nix run.
        command = ["bash", "-c", f'cosign() (\n{stub}\n); export -f cosign; bash "$0" "$1"',
                   str(SIGN_KEY), ref]
    else:
        (tmp_path / "cosign").write_text(f"#!/bin/sh\n{stub}\n")
        (tmp_path / "cosign").chmod(0o755)
    proc = subprocess.run(command, env=env, capture_output=True, text=True)
    return proc, log.read_text().split() if log.exists() else None


@pytest.mark.parametrize("key", [None, ""])
def test_without_a_key_the_key_signature_is_skipped(tmp_path, key):
    proc, args = sign_key(tmp_path, key)
    assert proc.returncode == 0, proc.stderr
    assert "::notice::" in proc.stdout
    assert args is None


@pytest.mark.parametrize("as_function", [False, True])
def test_with_a_key_cosign_attaches_a_sig_signature(tmp_path, as_function):
    proc, args = sign_key(tmp_path, "private-key-value", as_function=as_function)
    assert proc.returncode == 0, proc.stderr
    assert args == ["sign", "--yes", "--key", "env://COSIGN_PRIVATE_KEY",
                    "--new-bundle-format=false", "--use-signing-config=false", REF]
    for secret in ("private-key-value", "pass-word-value"):
        assert secret not in proc.stdout + proc.stderr


def test_a_failed_key_signature_fails_the_job(tmp_path):
    proc, args = sign_key(tmp_path, "private-key-value", status=1)
    assert args is not None
    assert proc.returncode != 0


# Machines require the signature once the owner's public key is committed, so
# a publish that cannot make a matching one must not pass.


def own_ref() -> str:
    return record()["image"] + "@sha256:" + "0" * 64


def test_the_owner_of_the_image_has_a_committed_public_key():
    pub = (ROOT / f"icefish/keys/{owner()}.pub").read_text().split()
    assert pub[:3] == ["-----BEGIN", "PUBLIC", "KEY-----"]
    assert "PRIVATE" not in pub


@pytest.mark.parametrize("key", [None, ""])
def test_without_a_key_an_image_that_machines_check_fails(tmp_path, key):
    proc, args = sign_key(tmp_path, key, ref=own_ref())
    assert proc.returncode != 0
    assert "::error::" in proc.stdout
    assert args is None


def test_the_signature_is_checked_against_the_committed_public_key(tmp_path):
    log = tmp_path / "cosign.calls"
    (tmp_path / "cosign").write_text(f'#!/bin/sh\necho "$*" >>"{log}"\n[ "$1" != verify ]\n')
    (tmp_path / "cosign").chmod(0o755)
    proc = subprocess.run(
        ["bash", str(SIGN_KEY), own_ref()],
        env={"PATH": f"{tmp_path}:/usr/bin:/bin", "COSIGN_PRIVATE_KEY": "another-key"},
        capture_output=True, text=True, check=False)
    sign, verify = log.read_text().splitlines()
    assert sign.startswith("sign ")
    assert verify == (f"verify --key {SIGN_KEY.parent}/../keys/{owner()}.pub"
                      f" --new-bundle-format=false {own_ref()}")
    # A private key that does not match the public one fails the publish.
    assert proc.returncode != 0


def test_the_image_root_carries_what_its_policy_names():
    """`podman run IMAGE bootc install` reads policy.json from the image root."""
    patch = (ROOT / "icefish/patches/nixos-bootc-image-policy.patch").read_text()
    added = "\n".join(line[1:] for line in patch.splitlines() if line.startswith("+"))
    for prefix in ("pki/containers/", "containers/registries.d/"):
        assert prefix in added


def test_the_hosted_publish_path_adds_the_key_signature():
    steps = workflow()["jobs"]["build"]["steps"]
    publish = next(s for s in steps if s.get("name") == "Publish")
    assert 'bash icefish/ci/publish.sh "${IMAGE}" "${FLAVOR}"' in publish["run"]
    # publish.sh needs both logins, and cosign installed before it.
    assert "skopeo login" in publish["run"] and "cosign login" in publish["run"]
    installer = next(i for i, s in enumerate(steps) if "cosign-installer" in str(s.get("uses", "")))
    assert installer < steps.index(publish)
    for name in ("COSIGN_PRIVATE_KEY", "COSIGN_PASSWORD"):
        assert publish["env"][name] == "${{ secrets.%s }}" % name
        assert [s.get("name") for s in steps if name in (s.get("env") or {})] == ["Publish"]


def test_the_gpu_publish_path_adds_the_key_signature():
    step = next(s for s in workflow()["jobs"]["niri-gpu"]["steps"] if "PUSH" in (s.get("env") or {}))
    push = step["env"]["PUSH"].removeprefix("${{ ").removesuffix(" && '1' || '0' }}")
    for name in ("COSIGN_PRIVATE_KEY", "COSIGN_PASSWORD"):
        assert step["env"][name] == "${{ %s && secrets.%s || '' }}" % (push, name)
        # By name only: a value on the command line shows in the process list.
        assert re.search(rf"-e {name}(?![=\w])", step["run"])
    script = (ROOT / "icefish/ci/niri-gpu.sh").read_text()
    assert script.index("export -f skopeo cosign") < script.index('icefish/ci/publish.sh "${IMAGE}" niri')


def test_the_publish_paths_push_and_sign_only_through_publish_sh():
    """A push or a signature outside publish.sh can move a tag before it is signed."""
    for text in (steps_text("build"), steps_text("niri-gpu"),
                 (ROOT / "icefish/ci/niri-gpu.sh").read_text()):
        assert not re.search(r"skopeo copy|cosign (sign|verify)\b", text)


def test_every_cosign_call_of_the_publish_scripts_is_retried():
    for name in ("publish.sh", "sign-key.sh"):
        lines = (ROOT / "icefish/ci" / name).read_text().splitlines()
        calls = [line for line in lines
                 if re.search(r"cosign (sign|verify)\b", line) and not line.lstrip().startswith("#")]
        assert calls
        for line in calls:
            assert "cosign_retry cosign " in line, line


# ── publish order: the flavor tag moves only to a signed digest ────────────


PUBLISH = ROOT / "icefish/ci/publish.sh"
DIGEST = "sha256:" + "a" * 64
OUTAGE = "Post https://rekor.sigstore.dev/api/v1/log/entries: status 502 Bad Gateway"

SKOPEO_STUB = r"""
echo "skopeo $*" >>"$CALLS"
[ -z "${SKOPEO_ERROR:-}" ] || { echo "$SKOPEO_ERROR" >&2; exit 1; }
digest="$DIGEST"
case "$*" in *"docker://$IMAGE@"*) digest="${PROMOTED:-$DIGEST}" ;; esac
while [ $# -gt 0 ]; do
    [ "$1" != --digestfile ] || printf '%s' "$digest" >"$2"
    shift
done
"""

# FAIL_ON names a call (keyless-sign, key-sign, verify, attest); it fails FAIL_TIMES
# times with FAIL_TEXT and then succeeds.
COSIGN_STUB = r"""
echo "cosign $*" >>"$CALLS"
case "$1 $*" in
    verify\ *) call=verify ;;
    attest\ *) call=attest ;;
    sign\ *--key*) call=key-sign ;;
    *) call=keyless-sign ;;
esac
[ "$call" = "${FAIL_ON:-}" ] || exit 0
n=$(cat "$CALLS.failed" 2>/dev/null || echo 0)
[ "$n" -lt "${FAIL_TIMES:-99}" ] || exit 0
echo $((n + 1)) >"$CALLS.failed"
echo "$FAIL_TEXT" >&2
exit 10
"""


def publish(tmp_path, as_function=False, functions=None, **env):
    """Run publish.sh with stub skopeo and cosign; return the process and the calls.

    With as_function, skopeo, cosign and every stub in `functions` are exported
    shell functions and not binaries, as in niri-gpu.sh.
    """
    calls = tmp_path / "calls"
    image = record()["image"]
    env = {"PATH": f"{tmp_path}:/usr/bin:/bin", "CALLS": str(calls), "DIGEST": DIGEST,
           "IMAGE": image, "COSIGN_PRIVATE_KEY": "private-key-value",
           "SIGN_VERIFY_LAG_SECONDS": "0", **env}
    (tmp_path / "sleep").write_text("#!/bin/sh\n")
    (tmp_path / "sleep").chmod(0o755)
    command = ["bash", str(PUBLISH), image, "gnome"]
    if as_function:
        # niri-gpu.sh has no binaries, only shell functions around nix run.
        stubs = {"skopeo": SKOPEO_STUB, "cosign": COSIGN_STUB, **(functions or {})}
        defined = "".join(f"{name}() (\n{stub}\n)\n" for name, stub in stubs.items())
        command = ["bash", "-c", f'{defined}export -f {" ".join(stubs)}; bash "$0" "$@"',
                   *command[1:]]
    else:
        for name, stub in (("skopeo", SKOPEO_STUB), ("cosign", COSIGN_STUB)):
            (tmp_path / name).write_text(f"#!/bin/bash\n{stub}\n")
            (tmp_path / name).chmod(0o755)
    # The timeout turns an unbounded step into a failure, not a hung test run.
    proc = subprocess.run(command, env=env, capture_output=True, text=True, check=False,
                          timeout=60)
    return proc, calls.read_text().splitlines() if calls.exists() else []


def moved_flavor_tag(calls) -> bool:
    return any(c.startswith("skopeo ") and c.endswith(f"docker://{record()['image']}:gnome")
               for c in calls)


@pytest.mark.parametrize("as_function", [False, True])
def test_the_flavor_tag_moves_to_the_digest_after_it_is_signed(tmp_path, as_function):
    proc, calls = publish(tmp_path, as_function=as_function)
    assert proc.returncode == 0, proc.stderr
    image = record()["image"]
    push, keyless, keyed, verify, promote = calls
    assert re.search(rf"oci:image:latest docker://{image}:gnome-\d{{8}}$", push)
    assert keyless == f"cosign sign --yes {image}@{DIGEST}"
    assert keyed.startswith("cosign sign --yes --key ") and keyed.endswith(f"{image}@{DIGEST}")
    assert verify.startswith("cosign verify --key ")
    assert "--preserve-digests" in promote
    assert promote.endswith(f"docker://{image}@{DIGEST} docker://{image}:gnome")


@pytest.mark.parametrize("env", [
    {"COSIGN_PRIVATE_KEY": ""},
    {"FAIL_ON": "keyless-sign", "FAIL_TEXT": "denied"},
    {"FAIL_ON": "key-sign", "FAIL_TEXT": "decryption failed"},
    {"FAIL_ON": "verify", "FAIL_TEXT": "Error: no matching signatures"},
], ids=["no-key", "keyless-sign", "key-sign", "wrong-key"])
def test_a_failed_signature_leaves_the_flavor_tag_alone(tmp_path, env):
    proc, calls = publish(tmp_path, **env)
    assert proc.returncode != 0
    assert calls and not moved_flavor_tag(calls)


@pytest.mark.parametrize("as_function", [False, True])
@pytest.mark.parametrize("call,text", [
    ("keyless-sign", OUTAGE),
    ("key-sign", OUTAGE),
    ("verify", OUTAGE),
    # ghcr.io can serve the read before the pushed signature is visible (#5811).
    ("verify", "Error: no signatures found"),
])
def test_a_passing_sigstore_or_registry_error_is_retried(tmp_path, call, text, as_function):
    proc, calls = publish(tmp_path, as_function=as_function, FAIL_ON=call, FAIL_TEXT=text,
                          FAIL_TIMES="1", SIGN_VERIFY_LAG_SECONDS="300")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert len(calls) == 6
    assert moved_flavor_tag(calls)


# ── the SBOM: attested to the signed digest, never able to fail a publish ──


# /usr/bin/sleep: publish() stubs the `sleep` on PATH.
SYFT_STUB = r"""#!/bin/bash
echo "syft $*" >>"$CALLS"
env >"$CALLS.syft-env"
[ -z "${SYFT_HANG:-}" ] || exec /usr/bin/sleep 120
[ -z "${SYFT_FAIL:-}" ] || exit 1
for arg in "$@"; do
    case "$arg" in
        spdx-json=*) echo "${SYFT_JSON}" >"${arg#spdx-json=}" ;;
    esac
done
"""

# Only for the function path, where generate-sbom.sh does not call jq itself.
JQ_STUB = r"""
env >"$CALLS.jq-env"
[ -z "${JQ_HANG:-}" ] || exec /usr/bin/sleep 120
exec /usr/bin/jq "$@"
"""

SPDX = ('{"spdxVersion":"SPDX-2.3","packages":[{"SPDXID":"SPDXRef-a","name":"a"}],'
        '"files":[],"relationships":[]}')

# What the signing and the logins need, and nothing after them does.
RELEASE_SECRETS = ("COSIGN_PRIVATE_KEY", "COSIGN_PASSWORD", "REGISTRY_TOKEN")
OIDC = ("ACTIONS_ID_TOKEN_REQUEST_TOKEN", "ACTIONS_ID_TOKEN_REQUEST_URL")


def executable(path, text):
    path.write_text(text)
    path.chmod(0o755)
    return path


def publish_with_syft(tmp_path, as_function=False, **env):
    """publish() with a stub syft: SYFT_CMD (hosted) or an exported function (niri)."""
    # No passwordless sudo, so that a CI runner's real systemd-run stays out.
    if not (tmp_path / "sudo").exists():
        executable(tmp_path / "sudo", "#!/bin/sh\nexit 1\n")
    env = {"SYFT_JSON": SPDX, **env}
    if as_function:
        return publish(tmp_path, as_function=True,
                       functions={"syft": SYFT_STUB, "jq": JQ_STUB}, **env)
    syft = executable(tmp_path / "the-syft", SYFT_STUB)
    return publish(tmp_path, **{"SYFT_CMD": str(syft), **env})


@pytest.mark.parametrize("as_function", [False, True])
def test_the_sbom_is_attested_to_the_signed_digest_after_the_tag_moves(tmp_path, as_function):
    proc, calls = publish_with_syft(tmp_path, as_function=as_function)
    assert proc.returncode == 0, proc.stderr
    image = record()["image"]
    *_, promote, scan, attest = calls
    assert promote.endswith(f"docker://{image}:gnome")
    assert scan.startswith("syft ") and " oci-dir:image " in scan
    assert "--scope squashed" in scan
    assert attest.startswith("cosign attest --yes --type spdxjson --predicate ")
    assert attest.endswith(f" {image}@{DIGEST}")
    assert "--key" not in attest
    assert "no SBOM attestation" not in proc.stdout


@pytest.mark.parametrize("env", [
    {"SYFT_CMD": "/nonexistent/syft"},
    {"SYFT_FAIL": "1"},
    {"SYFT_JSON": "not json"},
    {"FAIL_ON": "attest", "FAIL_TEXT": "denied"},
], ids=["missing-syft", "scan", "trim", "attest"])
def test_a_failed_sbom_does_not_fail_the_publish(tmp_path, env):
    proc, calls = publish_with_syft(tmp_path, **env)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert moved_flavor_tag(calls)
    assert "::warning::" in proc.stdout


@pytest.mark.parametrize("as_function,hang", [
    (False, "SYFT_HANG"), (True, "SYFT_HANG"), (True, "JQ_HANG"),
], ids=["hosted-scan", "niri-scan", "niri-trim"])
def test_a_hung_sbom_step_is_killed_and_does_not_fail_the_publish(tmp_path, as_function, hang):
    proc, calls = publish_with_syft(tmp_path, as_function=as_function, SYFT_TIMEOUT="1s",
                                    SYFT_KILL_AFTER="1s", SBOM_TRIM_TIMEOUT="1s", **{hang: "1"})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert moved_flavor_tag(calls)
    assert "no SBOM attestation" in proc.stdout
    assert not any(c.startswith("cosign attest ") for c in calls)


def test_the_hosted_scan_is_bounded_by_memory(tmp_path):
    executable(tmp_path / "sudo", '#!/bin/sh\n[ "$1" != -n ] || shift\nexec "$@"\n')
    executable(tmp_path / "systemd-run", '#!/bin/sh\necho "$@" >>"$CALLS.scope"\n'
               'while [ "$1" != -- ]; do shift; done\nshift\nexec "$@"\n')
    proc, calls = publish_with_syft(tmp_path)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert any(c.startswith("cosign attest ") for c in calls)
    scope = (tmp_path / "calls.scope").read_text()
    assert "MemoryMax=" in scope and "MemorySwapMax=0" in scope


def test_the_niri_scan_has_a_go_memory_limit(tmp_path):
    proc, _ = publish_with_syft(tmp_path, as_function=True)
    assert proc.returncode == 0, proc.stderr
    assert "GOMEMLIMIT=3GiB" in (tmp_path / "calls.syft-env").read_text().splitlines()


@pytest.mark.parametrize("as_function", [False, True])
def test_the_sbom_tools_see_no_signing_or_registry_credential(tmp_path, as_function):
    secrets = {name: f"value-of-{name}" for name in RELEASE_SECRETS + OIDC}
    proc, calls = publish_with_syft(tmp_path, as_function=as_function, **secrets)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert any(c.startswith("cosign attest ") for c in calls)
    for tool in ("syft", "jq") if as_function else ("syft",):
        seen = (tmp_path / f"calls.{tool}-env").read_text()
        for name in secrets:
            assert f"value-of-{name}" not in seen, f"{tool} sees {name}"


def test_the_keyless_attest_keeps_the_oidc_request_and_not_the_release_key(tmp_path):
    stub = 'case "$1" in attest) env >"$CALLS.attest-env" ;; esac\n' + COSIGN_STUB
    secrets = {name: f"value-of-{name}" for name in RELEASE_SECRETS + OIDC}
    proc, _ = publish(tmp_path, as_function=True,
                      functions={"cosign": stub, "syft": SYFT_STUB}, SYFT_JSON=SPDX, **secrets)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    seen = (tmp_path / "calls.attest-env").read_text()
    assert all(f"value-of-{name}" in seen for name in OIDC)
    assert not any(f"value-of-{name}" in seen for name in RELEASE_SECRETS)


def test_a_failed_signature_is_fatal_and_attests_nothing(tmp_path):
    proc, calls = publish_with_syft(tmp_path, FAIL_ON="keyless-sign", FAIL_TEXT="denied")
    assert proc.returncode != 0
    assert not moved_flavor_tag(calls)
    assert not any(c.startswith(("syft ", "cosign attest ")) for c in calls)


def test_both_publish_paths_provide_syft():
    steps = workflow()["jobs"]["build"]["steps"]
    publish_step = next(s for s in steps if s.get("name") == "Publish")
    setup = next(s for s in steps if "download-syft" in str(s.get("uses", "")))
    assert steps.index(setup) < steps.index(publish_step)
    assert setup["if"] == publish_step["if"]
    assert setup["continue-on-error"] is True
    assert publish_step["env"]["SYFT_CMD"] == "${{ steps.%s.outputs.cmd }}" % setup["id"]
    # The nixos/nix container has neither syft nor the jq that the trim needs.
    script = (ROOT / "icefish/ci/niri-gpu.sh").read_text()
    exported = re.search(r"export -f (.+)", script).group(1).split()
    flake = (ROOT / "flake.nix").read_text()
    inherited = re.search(r"inherit \(pkgs\)\s+(mesa\s[^;]+);", flake).group(1).split()
    for tool in ("syft", "jq"):
        assert f'{tool}() {{ nix run .#{tool} -- "$@"; }}' in script
        assert tool in exported
        assert tool in inherited


def test_a_promotion_that_changes_the_digest_fails(tmp_path):
    proc, _ = publish(tmp_path, PROMOTED="sha256:" + "b" * 64)
    assert proc.returncode != 0
    assert "::error::" in proc.stdout


def test_a_package_that_refuses_the_push_says_how_to_grant_access(tmp_path):
    proc, calls = publish(tmp_path, SKOPEO_ERROR="denied: permission_denied: write_package")
    assert proc.returncode != 0
    assert "Manage Actions access" in proc.stdout
    assert len(calls) == 1


def test_the_gpu_job_never_runs_pull_request_code_and_survives_other_flavors():
    job = workflow()["jobs"]["niri-gpu"]
    assert job["runs-on"] == "tuna-iso-gpu"
    condition = " ".join(job["if"].split())
    assert "!cancelled()" in condition
    assert "github.event_name != 'pull_request'" in condition
    run = steps_text("niri-gpu")
    command = "\n".join(line for line in run.splitlines() if not line.lstrip().startswith("#"))
    assert "icefish/ci/niri-gpu.sh" in command and (ROOT / "icefish/ci/niri-gpu.sh").is_file()
    # --privileged makes crun mount a new sysfs, which the runner pod forbids.
    assert "--privileged" not in command
    for flag in ("--cap-add=all", "--network host", "seccomp=unconfined"):
        assert flag in command, flag


def test_a_gpu_only_dispatch_skips_the_matrix_and_never_publishes():
    jobs = workflow()["jobs"]
    assert triggers()["workflow_dispatch"]["inputs"]["gpu_only"]["type"] == "boolean"
    for job in ("eval", "packages", "build"):
        assert "!inputs.gpu_only" in jobs[job]["if"], job
    push = next(s for s in jobs["niri-gpu"]["steps"] if "PUSH" in (s.get("env") or {}))["env"]["PUSH"]
    assert "!inputs.gpu_only" in push


# ── the brand comes from tunaos.toml ───────────────────────────────────────


BRAND_LITERAL = re.compile(r"TunaOS|tunaOS|tunaos\.org|Icefish|\"icefish\"|tuna-os/")


@pytest.mark.parametrize("module", sorted((ROOT / "icefish/modules").rglob("*.nix")), ids=lambda p: p.name)
def test_no_module_names_the_brand(module):
    """Name, URLs, image and assets come from the brand option (flake.nix brandOf)."""
    code = [line.split("#", 1)[0] for line in module.read_text().splitlines()]
    hits = [line.strip() for line in code if BRAND_LITERAL.search(line)]
    assert not hits, f"{module.name}: brand literal in code: {hits}"


def test_the_brand_check_changes_the_project_and_the_image():
    flake = FLAKE.read_text()
    check = flake[flake.index("brand-follows-config ="):]
    check = check[:check.index("pkgs.runCommand")]
    for field in ("project", "id = ", "image = "):
        assert field in check
    for fact in ("NAME", "HOME_URL", "hostname", "image-ref", "first-boot greeting"):
        assert f'"{fact}"' in check, fact
    assert "brand-follows-config" in str(workflow()["jobs"]["eval"]["steps"])


def test_the_update_signature_check_runs_in_eval():
    """#5491: the signature policy is proven on every eval, with no key of ours."""
    assert "update-signature-policy =" in FLAKE.read_text()
    assert ".#checks.x86_64-linux.update-signature-policy" in steps_text("eval")


def test_the_workflow_runs_the_update_signature_upgrade_test():
    """#5491: an installed machine accepts a signed update and refuses an unsigned one."""
    assert "base-update-signature =" in FLAKE.read_text()
    assert (ROOT / "icefish/tests/update-signature.nix").is_file()
    check = ".#checks.x86_64-linux.base-update-signature"
    assert f"{check}.drvPath" in steps_text("eval")
    job = workflow()["jobs"]["update-signature"]
    text = steps_text("update-signature")
    assert f"{check}.driver" in text and "bin/nixos-test-driver" in text
    # Queue entries and main pushes alike, whichever flavors changed. A pull
    # request runs it in the queue (merge-queue-builds.yml).
    assert "github.event_name != 'pull_request'" in job["if"] and "changed" not in job["needs"]
    # Throwaway keys only: no secret and no write permission.
    assert "secrets." not in json.dumps(job)
    assert "write" not in json.dumps(job.get("permissions", {}))
    assert any("upload-artifact" in str(s.get("uses", "")) for s in job["steps"])


def test_the_workflow_runs_the_tpm2_unlock_test_in_a_kvm_job():
    """#5486: eval only evaluates the VM test; a KVM job runs its driver.

    A runNixOSTest derivation built inside `eval` has no kvm system feature
    and no log upload, as the other VM tests' jobs have.
    """
    assert "icefish-tpm2-unlock =" in FLAKE.read_text()
    assert (ROOT / "icefish/tests/tpm2-unlock.nix").is_file()
    check = ".#checks.x86_64-linux.icefish-tpm2-unlock"
    eval_text = steps_text("eval")
    assert f"{check}.drvPath" in eval_text
    assert f"nix build -L {check}\n" not in eval_text + "\n"
    job = workflow()["jobs"]["tpm2-unlock"]
    text = steps_text("tpm2-unlock")
    assert f"{check}.driver" in text and "bin/nixos-test-driver" in text
    assert "system-features = nixos-test benchmark big-parallel kvm" in json.dumps(job)
    assert "/dev/kvm" in text
    # Queue entries and main pushes alike, as the update-signature job.
    assert job["if"] == workflow()["jobs"]["update-signature"]["if"]
    assert "secrets." not in json.dumps(job)
    assert "write" not in json.dumps(job.get("permissions", {}))
    assert any("upload-artifact" in str(s.get("uses", "")) for s in job["steps"])


def test_the_tpm2_unlock_test_runs_the_initrd_of_the_published_image():
    """#5486: the VM's initrd settings are read from a published flavor, not copied.

    And the LUKS root is named on the kernel command line, not in
    boot.initrd.luks.devices: a declared device turns LUKS support on by
    itself and hides forceLuksSupportInInitrd, which published images rely on.
    """
    test = (ROOT / "icefish/tests/tpm2-unlock.nix").read_text()
    code = "\n".join(line.split("#", 1)[0] for line in test.splitlines())
    assert "luks.devices" not in code
    assert "rd.luks.name=" in code and "tpm2-device=auto" in code
    assert "forceLuksSupportInInitrd" in code and "availableKernelModules" in code
    flake = FLAKE.read_text()
    check = flake[flake.index("icefish-tpm2-unlock ="):]
    check = check[:check.index(");")]
    assert "self.nixosConfigurations.gnome" in check


def test_the_record_carries_a_branding_row():
    branding = record()["branding"]
    assert set(branding) == {"accent", "gnome_accent", "base", "homage", "plymouth"}
    assert (ROOT / "system_files/usr/share/plymouth/themes" / branding["plymouth"]).is_dir()


def flake_inputs():
    """Every path outside the flake's own file that flake.nix reads."""
    code = "\n".join(line.split("#", 1)[0] for line in FLAKE.read_text().splitlines())
    found = {p.rstrip("/") for p in re.findall(r"(?<![\w.])\./([\w][\w./-]*)", code)}
    return sorted(found)


def filter_covers(path, paths):
    """A `paths:` list covers a file by name, and a file or directory through `<dir>/**`."""
    return path in paths or any(
        f.endswith("/**") and (path + "/").startswith(f[:-2]) for f in paths
    )


def test_the_workflow_runs_on_every_input_the_flake_reads():
    on = triggers()
    inputs = flake_inputs()
    assert inputs, "found no ./ path in flake.nix"
    for event in ("push", "pull_request"):
        missing = [p for p in inputs if not filter_covers(p, on[event]["paths"])]
        assert not missing, f"{event} paths miss flake inputs: {missing}"


# ── the FlatPark remote and its apps (#5243) ───────────────────────────────


def test_the_default_apps_follow_the_remotes_tunaos_toml_declares():
    flake = FLAKE.read_text()
    remotes = flake[flake.index("flatparkOf ="):flake.index("# The installer pins are")]
    assert "config.flatpak_remotes.flatpark" in remotes
    assert "config.flatpak_preinstall" in remotes
    assert "policy.common" in remotes and "policy.desktop_additions" in remotes
    # FlatPark apps are kept when the flavor registers FlatPark.
    assert 'optional (flatparkOf flavor != null) "flatpark"' in remotes
    assert 'app.remote or "flathub" == "flathub"' not in remotes
    # No app list is copied into Nix.
    for name in ("flake.nix", "icefish/modules/icefish-base.nix"):
        assert "org.tunaos." not in (ROOT / name).read_text(), name
    for target in ("icefish.flatparkRemote = flatparkOf flavor;",
                   "flatparkRemote = flatparkOf name;", 'flatparkRemote = flatparkOf "niri";'):
        assert target in flake, target


def test_the_flatpark_remote_is_registered_with_its_pinned_key():
    module = (ROOT / "icefish/modules/icefish-base.nix").read_text()
    assert '"flatpak/remotes.d/flatpark.flatpakrepo"' in module
    assert "cfg.flatparkRemote.url" in module
    assert "cfg.flatparkRemote.gpg_fingerprint" in module
    # The check is the one the other bases run, not a second copy of it.
    assert "cfg.flatpakrepoPin" in module
    assert "./build_scripts/lib/flatpakrepo-pin.sh" in FLAKE.read_text()
    pinned = config.load()["flatpak_remotes"]["flatpark"]["gpg_fingerprint"]
    assert pinned not in module + FLAKE.read_text()


def test_the_vm_test_checks_the_flatpark_remote():
    text = (ROOT / "icefish/tests/install-boot.nix").read_text()
    assert "grep -qx flatpark" in text


@pytest.mark.parametrize("remotes", [["flathub"], ["flathub", "flatpark"]], ids=["base", "desktop"])
def test_the_branding_check_accepts_the_remotes_icefish_registers(tmp_path, remotes):
    """The image declares its remotes; without the list the check wants Flathub only."""
    urls = {"flathub": "https://dl.flathub.org/repo/", "flatpark": "https://dl.flatpark.org/"}
    args = []
    for name in remotes:
        repo = tmp_path / f"{name}.flatpakrepo"
        repo.write_text(f"[Flatpak Repo]\nTitle={name}\nUrl={urls[name]}\n")
        args.append(f"{name}={repo}")
    share = tmp_path / "usr/share/tunaos"
    share.mkdir(parents=True)
    script = ROOT / "icefish/modules/flatpak-remotes-expected.sh"
    (share / "flatpak-remotes.expected").write_text(
        subprocess.run(["bash", script, *args], check=True, capture_output=True, text=True).stdout)
    flatpak = tmp_path / "flatpak"
    listing = "".join(f"{name}\\t{urls[name]}\\n" for name in remotes)
    flatpak.write_text(f"#!/bin/sh\nprintf '{listing}'\n")
    flatpak.chmod(0o755)
    check = ROOT / "build_scripts/checks/verify-branding-runtime.sh"
    program = ("BRANDING_ADVISORY_IDS=(); BRANDING_CHECK_IDS=(); "
               "declare -A BRANDING_CHECK_STATUS BRANDING_CHECK_DETAIL; "
               f"source {check}; check_flatpak_remotes")
    out = subprocess.run(
        ["bash", "-c", program],
        env={"PATH": f"{tmp_path}:/usr/bin:/bin", "TUNAOS_BRANDING_ROOT": str(tmp_path)},
        check=True, capture_output=True, text=True)
    assert "ok: [flatpak.remotes]" in out.stdout, out.stdout + out.stderr


def test_the_image_installs_the_expected_remotes_and_the_vm_test_checks_them():
    module = (ROOT / "icefish/modules/icefish-base.nix").read_text()
    assert '"${brand.projectId}/flatpak-remotes.expected"' in module
    assert "./flatpak-remotes-expected.sh" in module
    assert "ok: [flatpak.remotes]" in (ROOT / "icefish/tests/install-boot.nix").read_text()


def test_the_module_source_holds_every_file_a_module_reads_outside_icefish():
    """A module is imported from the `ice` store source, so a `../../` path must stay inside it (#5496)."""
    flake = FLAKE.read_text()
    source = flake[flake.index("iceSource = lib.fileset.toSource"):flake.index('ice = "${iceSource}/icefish";')]
    assert "root = ./.;" in source
    outside = set()
    for module in (ROOT / "icefish/modules").rglob("*.nix"):
        code = "\n".join(line.split("#")[0] for line in module.read_text().splitlines())
        for literal in re.findall(r"(?<![\w.])(?:\.\./)+[\w./-]+", code):
            target = (module.parent / literal).resolve()
            if not target.is_relative_to(ROOT / "icefish"):
                outside.add(target.relative_to(ROOT).as_posix())
    assert "build_scripts/lib/flathub.flatpakrepo" in outside
    for path in outside:
        assert f"./{path}\n" in source, path
