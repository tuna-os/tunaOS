"""tunaOS#4831: every index digest Promote publishes carries a signature.

Build Marlin run 44720498099 (2026-11-20) published ``marlin:tuna`` as
``sha256:b2b4e5b9...`` with no signature. In job 136371550103, Promote copied
every tag and then failed in ``Sign the promoted index`` with ``signing
digest: user declined the prompt``. The ``sign`` job sets ``COSIGN_YES``. The
``tag-image`` job did not, and cosign v3 reads the confirmation from a stdin
that answers no. Build Bonito run 44730012078 failed in the same way. In the
same run, the Manifest job read back ``:tuna-testing``. Only Promote writes
that tag, so the read-back returned the previous promotion
(``sha256:f99f966b...``). Sign signed that index again, and the candidate
(``sha256:cc3ed762...``) remained unsigned.

These tests run the real workflow steps against stub ``skopeo``, ``podman``
and ``cosign``. The stub cosign prompts like cosign v3 and declines when the
step does not set COSIGN_YES. The tests check four things:

* the Manifest job outputs the digest of the ``-candidate`` tag it pushed;
* Promote records every ``<repo>@<digest>`` that its copies write;
* no consumer tag is written before that reference is signed (#4695);
* the signing step signs and verifies each of those references without a
  prompt;
* in every workflow, a ``cosign`` upload runs without a prompt and cannot
  fail with the step still green.

Falsification: behavioural — on the tree that shipped the incident, the
Promote signing step gets no COSIGN_YES, the stub cosign declines, and
``test_promote_signs_and_verifies_every_published_ref`` fails. The Manifest
step outputs the stub's ``-testing`` (previous) digest, and
``test_manifest_outputs_the_candidate_it_pushed`` fails. Structural — remove
``COSIGN_YES`` from any job that runs ``cosign sign`` and
``test_every_cosign_upload_is_non_interactive`` names that job.
"""

from __future__ import annotations

import os
import re
import subprocess
import textwrap
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.y*ml"))
REUSABLE = ROOT / ".github/workflows/reusable-build-image.yml"

PREVIOUS = "sha256:" + "0" * 64
LOCAL = "sha256:" + "1" * 64
CANDIDATE = "sha256:" + "2" * 64
PROMOTED = "sha256:" + "3" * 64
ALIAS_PROMOTED = "sha256:" + "4" * 64
IDENTITY = "https://github.com/tuna-os/tunaOS/.github/workflows/reusable-build-image.yml@refs/heads/main"

COSIGN_UPLOAD = re.compile(r"\bcosign\s+(sign|sign-blob|attest)\b")


def _workflow(path: Path = REUSABLE) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _step(job: dict, name: str) -> dict:
    return next(s for s in job["steps"] if s.get("name") == name)


def _host_env() -> dict[str, str]:
    """The test host's env, minus anything that would answer cosign's prompt."""
    return {k: v for k, v in os.environ.items() if k != "COSIGN_YES"}


def _literal_env(*blocks: dict | None) -> dict[str, str]:
    """The env a step really gets, minus the ${{ }} values a test must supply."""
    env: dict[str, str] = {}
    for block in blocks:
        for key, value in (block or {}).items():
            if "${{" not in str(value):
                env[key] = str(value)
    return env


def _stub(bindir: Path, name: str, body: str) -> None:
    bindir.mkdir(parents=True, exist_ok=True)
    path = bindir / name
    path.write_text("#!/usr/bin/env bash\n" + textwrap.dedent(body))
    path.chmod(0o755)


def _outputs(text: str) -> dict[str, str]:
    """Parse $GITHUB_OUTPUT, including name<<DELIM multi-line values."""
    out: dict[str, str] = {}
    lines = iter(text.splitlines())
    for line in lines:
        if "<<" in line and "=" not in line.split("<<", 1)[0]:
            name, delim = line.split("<<", 1)
            value = []
            for body in lines:
                if body == delim:
                    break
                value.append(body)
            out[name] = "\n".join(value)
        elif "=" in line:
            name, value = line.split("=", 1)
            out[name] = value
    return out


# ── Manifest: Sign gets the candidate this run pushed ────────────────────────

def test_manifest_outputs_the_candidate_it_pushed(tmp_path):
    step = _step(_workflow()["jobs"]["manifest"], "Push Manifest")
    assert step["run"] == "scripts/push-candidate-manifest.sh"
    bindir = tmp_path / "bin"
    _stub(bindir, "podman", f"""\
        if [[ "$1 $2" == "manifest push" ]]; then
          printf '%s' '{LOCAL}' > /tmp/digestfile
          exit 0
        fi
        exit 99
    """)
    # :tuna-testing still names the previous promotion until Promote runs.
    # The step reads the raw index (inspect --raw) and digests it
    # (manifest-digest); the stub's "index" is the tag it was read from.
    _stub(bindir, "skopeo", f"""\
        if [ "$1" = manifest-digest ]; then
          case "$(cat "$2")" in
            *:tuna-candidate) echo '{CANDIDATE}' ;;
            *:tuna-testing) echo '{PREVIOUS}' ;;
            *) exit 1 ;;
          esac
          exit 0
        fi
        [ "$2" = --raw ] || exit 1
        printf '%s' "${{@: -1}}"
    """)
    output = tmp_path / "github_output"
    env = os.environ | {
        "PATH": f"{bindir}:{os.environ['PATH']}",
        "MANIFEST": "m", "TAGS": "tuna", "DEFAULT_TAG": "tuna",
        "IMAGE_REGISTRY": "ghcr.io/tuna-os", "IMAGE_NAME": "marlin",
        "GITHUB_OUTPUT": str(output),
    }
    digestfile = Path("/tmp/digestfile")
    digestfile.unlink(missing_ok=True)
    try:
        proc = subprocess.run([str(ROOT / step["run"])], env=env,
                              capture_output=True, text=True, timeout=60)
    finally:
        digestfile.unlink(missing_ok=True)
    assert proc.returncode == 0, proc.stderr
    assert _outputs(output.read_text())["DIGEST"] == CANDIDATE, (
        "Sign would sign a digest other than the -candidate index this run pushed"
    )


# ── Promote: record every copy, then sign and verify each one ────────────────

def _run_tag_script(tmp_path: Path, step_name: str, bare_exists: bool = False,
                    staged: str = "") -> tuple[dict[str, str], list[str]]:
    """Run one of Promote's two script steps: outputs and destinations written."""
    job = _workflow()["jobs"]["tag-image"]
    step = _step(job, step_name)
    bindir = tmp_path / "bin"
    log = tmp_path / "copies"
    _stub(bindir, "sudo", 'exec "$@"\n')
    inspect_cmd = "echo '{}'; exit 0" if bare_exists else "echo 'manifest unknown' >&2; exit 1"
    # Each repository gets its own rewritten index, so each must be recorded.
    # A digest-preserving copy writes the digest of its source.
    _stub(bindir, "skopeo", f"""\
        if [[ "$1" == inspect ]]; then
          {inspect_cmd}
        fi
        digestfile="" preserve=0 src="${{@: -2:1}}" dest="${{@: -1}}"
        while (($#)); do
          [[ "$1" == --digestfile ]] && digestfile="$2"
          [[ "$1" == --preserve-digests ]] && preserve=1
          shift
        done
        case "$dest" in
          docker://ghcr.io/tuna-os/tuna:*) d='{ALIAS_PROMOTED}' ;;
          *) d='{PROMOTED}' ;;
        esac
        ((preserve)) && d="${{src##*@}}"
        [[ -n "$digestfile" ]] && printf '%s' "$d" > "$digestfile"
        echo "${{dest#docker://}}" >> '{log}'
        exit 0
    """)
    output = tmp_path / "github_output"
    output.write_text("")
    env = os.environ | _literal_env(job.get("env"), step.get("env")) | {
        "PATH": f"{bindir}:{os.environ['PATH']}",
        "GITHUB_OUTPUT": str(output),
        "IMAGE_NAME": "marlin", "IMAGE_ALIASES": "tuna", "IMAGE_REGISTRY": "ghcr.io/tuna-os",
        "DEFAULT_TAG": "tuna", "MAJOR_VERSION": "", "ALL_PLATFORMS_BUILT": "true",
        "INPUT_PLATFORMS": "linux/amd64", "MAX_RETRIES": "1",
        "CANDIDATE_DIGEST": "sha256:" + "9" * 64,
        "STAGED_REFS": staged,
    }
    script, *args = step["run"].split()
    assert script == "scripts/promote-tags.sh"
    proc = subprocess.run(["bash", "-e", str(ROOT / script), *args], env=env,
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    return _outputs(output.read_text()), log.read_text().split()


def _stage(tmp_path: Path) -> str:
    outputs, copies = _run_tag_script(tmp_path, "Stage the index for signing")
    assert sorted(copies) == ["ghcr.io/tuna-os/marlin:tuna-signing",
                              "ghcr.io/tuna-os/tuna:tuna-signing"]
    assert "testing_promoted" not in outputs
    return outputs["published_refs"]


def test_promote_records_every_index_it_wrote(tmp_path):
    expected = sorted([
        f"ghcr.io/tuna-os/marlin@{PROMOTED}",
        f"ghcr.io/tuna-os/tuna@{ALIAS_PROMOTED}",
    ])
    staged = _stage(tmp_path / "stage")
    assert sorted(staged.splitlines()) == expected
    outputs, _ = _run_tag_script(tmp_path / "bootstrap", "Pull Image and Apply Tags",
                                 bare_exists=False, staged=staged)
    assert outputs["index_digest"] == PROMOTED
    assert outputs["testing_promoted"] == "true"
    assert outputs["testing_index_digest"] == PROMOTED
    assert sorted(outputs["published_refs"].splitlines()) == expected

    testing_only, _ = _run_tag_script(tmp_path / "existing", "Pull Image and Apply Tags",
                                      bare_exists=True, staged=staged)
    assert "index_digest" not in testing_only
    assert testing_only["testing_promoted"] == "true"
    assert testing_only["testing_index_digest"] == PROMOTED
    assert sorted(testing_only["published_refs"].splitlines()) == expected


COSIGN_V3 = """\
    echo "cosign $*" >> "$STUB_DIR/calls"
    case "$1" in
      login) cat >/dev/null; exit 0 ;;
      sign)
        ref="${@: -1}" yes=0
        for a in "$@"; do [[ "$a" == --yes || "$a" == -y || "$a" == --yes=true ]] && yes=1; done
        [[ "${COSIGN_YES:-}" == true || "${COSIGN_YES:-}" == 1 ]] && yes=1
        if ((!yes)); then
          printf 'Are you sure you would like to continue? [y/N] '
          read -r answer || answer=""
          if [[ "$answer" != [yY]* ]]; then
            echo "Error: signing [$ref]: signing digest: user declined the prompt" >&2
            exit 1
          fi
        fi
        if [[ " $* " == *" --key "* ]]; then
          [[ -z "${KEY_SIGN_FAILS:-}" ]] || { echo "Error: decrypt: encrypted: decryption failed" >&2; exit 1; }
          # Without it an alias repository has no platform signatures.
          [[ " $* " == *" --recursive "* ]] || { echo "Error: key signature without --recursive" >&2; exit 1; }
          echo "$ref" >> "$STUB_DIR/key_signed"
        else
          echo "$ref" >> "$STUB_DIR/signed"
        fi
        ;;
      verify)
        if [[ "$2" == --key ]]; then
          grep -qxF "${@: -1}" "$STUB_DIR/key_signed" || exit 1
          exit 0
        fi
        ref="$2"
        args=" $* "
        [[ "$args" == *" --certificate-identity $EXPECT_IDENTITY "* ]] || { echo "Error: none of the expected identities matched" >&2; exit 1; }
        grep -qxF "$ref" "$STUB_DIR/signed" 2>/dev/null || { echo "Error: no signatures found" >&2; exit 1; }
        ;;
      *) exit 99 ;;
    esac
"""


def _sign_promoted(tmp_path, **extra):
    published = _stage(tmp_path / "promote")
    job = _workflow()["jobs"]["tag-image"]
    step = _step(job, "Sign the promoted index")
    assert not step.get("continue-on-error"), "a failed signature must fail Promote"
    bindir = tmp_path / "bin"
    _stub(bindir, "cosign", COSIGN_V3)
    summary = tmp_path / "summary"
    env = _host_env() | _literal_env(job.get("env"), step.get("env")) | {
        "PATH": f"{bindir}:{os.environ['PATH']}",
        "STUB_DIR": str(tmp_path),
        "EXPECT_IDENTITY": IDENTITY,
        "GITHUB_TOKEN": "t", "GHCR_ACTOR": "a",
        "GITHUB_REPOSITORY": "tuna-os/tunaOS", "GITHUB_REF": "refs/heads/main",
        "GITHUB_WORKSPACE": str(ROOT), "GITHUB_STEP_SUMMARY": str(summary),
        "PUBLISHED_REFS": published,
        "COSIGN_PRIVATE_KEY": "stub-key",
        "SIGN_DEADLINE_MINUTES": "1",
    } | extra
    proc = subprocess.run(["bash", "-e", "-c", step["run"]], env=env, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=120)
    return published, proc


@pytest.mark.parametrize("broken", [{"COSIGN_PRIVATE_KEY": ""}, {"KEY_SIGN_FAILS": "1"}])
def test_a_release_key_failure_fails_the_signing_step(tmp_path, broken):
    """The tag step needs this step to succeed, so no consumer tag moves."""
    _, proc = _sign_promoted(tmp_path, SIGN_DEADLINE_MINUTES="0", **broken)
    assert proc.returncode != 0


def test_promote_signs_and_verifies_every_published_ref(tmp_path):
    published, proc = _sign_promoted(tmp_path)
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    signed = (tmp_path / "signed").read_text().split()
    assert sorted(signed) == sorted(published.splitlines())
    # And the release-key signature devices can check (#4695).
    assert (tmp_path / "key_signed").read_text().split() == signed
    calls = (tmp_path / "calls").read_text()
    for ref in published.splitlines():
        assert f"cosign verify {ref} --certificate-identity {IDENTITY}" in calls, calls


def test_promote_fails_when_promotion_recorded_nothing(tmp_path):
    job = _workflow()["jobs"]["tag-image"]
    step = _step(job, "Sign the promoted index")
    bindir = tmp_path / "bin"
    _stub(bindir, "cosign", COSIGN_V3)
    env = _host_env() | _literal_env(job.get("env"), step.get("env")) | {
        "PATH": f"{bindir}:{os.environ['PATH']}", "STUB_DIR": str(tmp_path),
        "PUBLISHED_REFS": "", "GITHUB_WORKSPACE": str(ROOT),
    }
    proc = subprocess.run(["bash", "-e", "-c", step["run"]], env=env, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode != 0
    assert not (tmp_path / "signed").exists()


def test_promote_signs_before_it_writes_a_consumer_tag():
    steps = _workflow()["jobs"]["tag-image"]["steps"]
    # The copies are written by scripts/promote-tags.sh (tunaOS#3061).
    runs = [s.get("run", "").strip() for s in steps]
    stage = runs.index("scripts/promote-tags.sh stage")
    tag = runs.index("scripts/promote-tags.sh")
    signs = [i for i, s in enumerate(steps) if COSIGN_UPLOAD.search(s.get("run", ""))]
    assert signs and stage < min(signs) and max(signs) < tag
    assert "steps.stage.outputs.published_refs" in str(steps[min(signs)].get("env", {})), (
        "Promote's signing step must sign the references the staging copies recorded"
    )
    assert "steps.stage.outputs.published_refs" in str(steps[tag].get("env", {})), (
        "the consumer tags must be copies of the signed references"
    )


# ── Every workflow: a cosign upload never waits on a prompt ──────────────────

def _uploads():
    for path in WORKFLOWS:
        for job_id, job in (_workflow(path).get("jobs") or {}).items():
            for step in job.get("steps") or []:
                code = "\n".join(line for line in step.get("run", "").splitlines()
                                 if not line.strip().startswith("#"))
                if COSIGN_UPLOAD.search(code):
                    yield pytest.param(job, step, code, id=f"{path.name}:{job_id}:{step.get('name')}")


@pytest.mark.parametrize(("job", "step", "code"), list(_uploads()))
def test_every_cosign_upload_is_non_interactive(job, step, code):
    env = _literal_env(job.get("env"), step.get("env"))
    yes = env.get("COSIGN_YES", "").lower() in {"true", "1"} or re.search(r"\s--yes\b|\s-y\b", code)
    assert yes, (
        "cosign v3 asks for confirmation before it uploads to the transparency "
        "log and a runner's stdin answers no; set COSIGN_YES: \"true\" on the "
        "job or step (tunaOS#4831)"
    )
    assert not step.get("continue-on-error"), (
        "a signing step that cannot fail its job publishes unsigned images green"
    )
