"""Fixture corpus for the schema_version 1 screen-checkpoint contract.

Every case in tests/fixtures/install-checkpoints-v1/cases.json runs the real
scripts/install-checkpoints.py as a subprocess over an evidence directory
built here. Pillow draws the frames; the two tools the script shells out to
are replaced on PATH by stubs — `tesseract` prints the case's transcript (or
exits non-zero, as a timed-out run does) and `magick` measures the frame's
grayscale standard deviation from its real pixels. Nothing inside the script
is patched, so each case exercises the production path from frame lookup to
outcome, TAP and exit code, without needing tesseract or ImageMagick on the
host.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("yaml", reason="the script reads its contract with PyYAML")
Image = pytest.importorskip("PIL.Image", reason="frames are drawn with Pillow")

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "install-checkpoints.py"
CORPUS = ROOT / "tests" / "fixtures" / "install-checkpoints-v1"
CASES = json.loads((CORPUS / "cases.json").read_text())
OUTCOMES = {"passed", "failed", "blocked", "not-run", "unsupported", "flaky"}
# Fields the summary carried before outcomes existed; consumers may read them.
LEGACY_RECORD_FIELDS = {"id", "phase", "required", "frames", "matched", "forbidden", "rendered"}

# `magick <frame> -colorspace Gray -format %[fx:standard_deviation] info:` is
# the only ImageMagick call whose result the verdict depends on; the dark-UI
# conversion and the contact sheet fail here, which the script already treats
# as "no extra pass" and "no sheet". The frames are pure grayscale, so
# Pillow's L conversion and ImageMagick's Gray colorspace agree on them.
STUB_MAGICK = """\
import sys
from PIL import Image, ImageStat

argv = sys.argv[1:]
if argv[-1:] == ["info:"] and "-format" in argv:
    with Image.open(argv[0]) as img:
        print(f"{ImageStat.Stat(img.convert('L')).stddev[0] / 255:.6f}")
    sys.exit(0)
sys.exit(1)
"""

STUB_TESSERACT = """\
import json, os, sys

with open({stub!r}) as f:
    entry = json.load(f).get(os.path.basename(sys.argv[1]))
if entry is None:
    sys.exit(1)
if entry.get("ocr_exit"):
    sys.exit(entry["ocr_exit"])
sys.stdout.write(entry["ocr"])
"""


def _load_module():
    spec = importlib.util.spec_from_file_location("install_checkpoints_corpus", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def draw(path: Path, pixels: str) -> None:
    if pixels == "content":
        img = Image.new("L", (320, 200), 0)
        img.paste(255, (0, 0, 160, 200))  # stddev 0.5
    elif pixels == "blank":
        img = Image.new("L", (320, 200), 0)  # stddev 0
    elif pixels == "dim":
        # Nearly uniform, not uniform: stddev ~0.005, under the 0.02 floor.
        img = Image.new("L", (320, 200), 20)
        img.paste(40, (0, 0, 16, 16))
    else:
        raise ValueError(f"unknown pixels kind {pixels!r}")
    img.save(path)


def stub(bindir: Path, name: str, source: str) -> None:
    tool = bindir / name
    tool.write_text(f"#!{sys.executable}\n{source}")
    tool.chmod(0o755)


def run_script(tmp_path: Path, spec: Path, args: list[str], tools: list[str],
               frames: dict, *, env_extra: dict | None = None, earlier: tuple = (),
               retry: bool = False, old_summary: str | None = None
               ) -> tuple[int, str, Path, Path]:
    evidence = tmp_path / "evidence"
    bindir = tmp_path / "bin"
    evidence.mkdir()
    bindir.mkdir()
    ocr_stub = tmp_path / "ocr-stub.json"
    if "magick" in tools:
        stub(bindir, "magick", STUB_MAGICK)
    if "tesseract" in tools:
        stub(bindir, "tesseract", STUB_TESSERACT.format(stub=str(ocr_stub)))
    env = {k: v for k, v in os.environ.items()
           if k not in ("FLAVOR", "VARIANT", "TUNAOS_CHECKPOINT_NO_GPU",
                        "TUNAOS_EVIDENCE_CLASS", "TUNAOS_E2E_MEDIA_SHA256",
                        "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT")}
    env["PATH"] = str(bindir)  # only the stubs: a host tesseract must not leak in
    env.update(env_extra or {})
    summary = tmp_path / "summary.json"
    if old_summary is not None:
        summary.write_text(old_summary)
    for index, overrides in enumerate([*earlier, {}]):
        current = {**frames, **overrides}
        ocr_stub.write_text(json.dumps({f"{n}.png": f for n, f in current.items()}))
        # A cache no older than its frame is reused; runs here are too close
        # together for mtimes to tell them apart.
        for name in current:
            (evidence / f"{name}.ocr.txt").unlink(missing_ok=True)
        for name, frame in current.items():
            draw(evidence / f"{name}.png", frame["pixels"])
        r = subprocess.run(
            [sys.executable, str(SCRIPT), str(evidence), "--spec", str(spec),
             "--json", str(summary), *args,
             # a retry case with no earlier run is itself the retry
             *(["--retry"] if retry and (index or not earlier) else [])],
            capture_output=True, text=True, env=env, check=False)
    return r.returncode, r.stdout + r.stderr, summary, evidence


def _run_case(case: dict) -> dict:
    base = CASES["baseline"]
    frames = dict(base["frames"])
    for name, frame in case.get("frames", {}).items():
        if frame is None:
            frames.pop(name, None)
        else:
            frames[name] = frame
    return {
        "spec": CORPUS / case.get("spec", base["spec"]),
        "args": case.get("args", base["args"]),
        "tools": case.get("tools", base["tools"]),
        "frames": frames,
    }


@pytest.mark.parametrize("case", CASES["runs"], ids=[c["name"] for c in CASES["runs"]])
def test_run_case(tmp_path, case):
    setup = _run_case(case)
    rc, log, summary_path, _ = run_script(
        tmp_path, setup["spec"], setup["args"], setup["tools"], setup["frames"],
        env_extra=case.get("env"), earlier=tuple(case.get("earlier", ())),
        retry=case.get("retry", False), old_summary=case.get("old_summary"))
    expect = case["expect"]
    assert rc == expect["exit"], log

    summary = json.loads(summary_path.read_text())
    got = {r["id"]: [r["outcome"], r["reason"]] for r in summary["checkpoints"]}
    assert got == expect["checkpoints"], log
    assert summary["spec_schema_version"] == 1
    for field in ("evidence_class", "image_digest", "attempts", "outcome"):
        if field in expect:
            got_field = summary[field]
            if field == "attempts":
                # "detail" is prose for a reader; the facts are compared.
                for entry in got_field:
                    for row in entry["checkpoints"]:
                        assert isinstance(row.pop("detail"), str), log
                        if row["reason"] != "keyword-missing":
                            row.pop("matched")
            assert got_field == expect[field], log
    if "first_failure" in expect:
        want = expect["first_failure"]
        assert {k: summary["first_failure"].get(k) for k in want} == want, log

    if "binding" in expect:
        want = expect["binding"]
        assert {k: summary["binding"][k] for k in want} == want, log

    lines = log.splitlines()
    for line in expect.get("tap", []):
        assert line in lines, log
    for record in summary["checkpoints"]:
        assert LEGACY_RECORD_FIELDS <= set(record), record
        assert record["outcome"] in OUTCOMES, record
        assert f"  # [{record['id']}] outcome: {record['outcome']} ({record['reason']})" in lines
        # The invariant the outcomes exist for: a required checkpoint that was
        # not judged "passed" can never leave the run exiting as a pass.
        if record["required"] and record["outcome"] != "passed" \
                and record["outcome"] != "unsupported":
            assert rc != 0, log
    # TAP plan still closes the stream.
    assert f"1..{len(summary['assertions'])}" in lines


def test_binding_hashes_the_harness_and_each_judged_frame(tmp_path):
    case = next(c for c in CASES["runs"] if c["name"] == "media-digest-absent")
    setup = _run_case(case)
    _, log, summary_path, evidence = run_script(
        tmp_path, setup["spec"], setup["args"], setup["tools"], setup["frames"])
    binding = json.loads(summary_path.read_text())["binding"]

    def sha(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    assert binding["frame_sha256"] == {
        f"{name}.png": sha(evidence / f"{name}.png") for name in setup["frames"]}, log
    for field, path in (("harness_sha256", SCRIPT), ("contract_sha256", setup["spec"]),
                        ("iso_e2e_sha256", ROOT / "scripts" / "iso-e2e.sh"),
                        ("config_sha256", ROOT / "tunaos.toml")):
        assert binding[field] == sha(path), field
    # The stub PATH holds no git: an unknown value is null, not invented.
    assert binding["source"] is None
    head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                          capture_output=True, text=True, check=False)
    module = _load_module()
    assert module.run_binding(str(setup["spec"]), None)["source"] == (
        head.stdout.strip() or None)


BOOTED_RECEIPT = {
    "boot_id": "boot-1",
    "iso_sha256": "c" * 64,
    "first_failure": None,
    "assertions": [
        {"id": "authenticated-gnome-session", "outcome": "passed"},
        {"id": "owned-process-cleanup", "outcome": "failed"},
    ],
}
BOOTED_STATE = {"boot": "boot-1", "session": "passed", "cleanup": "failed"}


@pytest.mark.parametrize("supplied, expected", [(None, "c" * 64), ("d" * 64, "d" * 64)])
def test_binding_takes_boot_and_media_from_a_journey_receipt(
        tmp_path, monkeypatch, supplied, expected):
    module = _load_module()
    monkeypatch.delenv("TUNAOS_E2E_MEDIA_SHA256", raising=False)
    if supplied:
        monkeypatch.setenv("TUNAOS_E2E_MEDIA_SHA256", supplied)
    binding = module.run_binding(str(tmp_path / "absent.yaml"), BOOTED_RECEIPT)
    assert {k: binding[k] for k in BOOTED_STATE} == BOOTED_STATE
    assert binding["media_sha256"] == expected
    assert binding["contract_sha256"] is None


def test_collected_evidence_updates_the_journey_fields_of_the_binding(tmp_path):
    module = _load_module()
    kept = {"media_sha256": "e" * 64, "frame_sha256": {"10-ready.png": "f" * 64}}
    summary_path = tmp_path / "install-checkpoints-gnome.json"
    summary_path.write_text(json.dumps({
        "binding": {**kept, "boot": "not-run", "session": "not-run",
                    "cleanup": "not-run"},
        "assertions": [], "failures": 0, "checkpoints": []}))
    journey = object.__new__(module.InstalledJourney)  # no VM to observe
    journey.args = SimpleNamespace(flavor="gnome")
    journey.root = str(tmp_path)
    journey.path = str(tmp_path / "visual-journey.json")
    journey.receipt = BOOTED_RECEIPT
    journey.collect_evidence()
    assert json.loads(summary_path.read_text())["binding"] == {**kept, **BOOTED_STATE}


@pytest.mark.parametrize("supplied", ["d" * 64, ""])
def test_the_journey_receipt_records_the_harness_media_digest(
        tmp_path, monkeypatch, supplied):
    """Runs the identity assertion of pre_auth() against a made-up guest."""
    module = _load_module()
    platform, index_bytes = "sha256:" + "a" * 64, json.dumps({"manifests": [{
        "digest": "sha256:" + "a" * 64,
        "platform": {"os": "linux", "architecture": "amd64"}}]}).encode()
    index = "sha256:" + hashlib.sha256(index_bytes).hexdigest()
    iso = tmp_path / "x.iso"
    iso.write_bytes(b"media")
    for name, value in (("TUNAOS_E2E_MEDIA_SHA256", supplied),
                        ("TUNAOS_VISUAL_ISO", str(iso)),
                        ("TUNAOS_VISUAL_PLATFORM_DIGEST", platform),
                        ("TUNAOS_VISUAL_INDEX_DIGEST", index),
                        ("TUNAOS_VISUAL_IMAGE_REPOSITORY", "example.invalid/x")):
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(module.subprocess, "run", lambda *a, **k: SimpleNamespace(
        stdout=index_bytes))
    guest = {
        "cat /etc/os-release": 'VARIANT_ID=yellowfin\nNAME="Yellowfin"',
        "cat /usr/share/tunaos/identity.env": "TUNAOS_VARIANT=yellowfin",
        "cat /proc/sys/kernel/random/boot_id": "boot-1",
        "bootc status --json": json.dumps(
            {"status": {"booted": {"image": {"imageDigest": platform}}}}),
    }
    journey = object.__new__(module.InstalledJourney)  # no VM to observe
    journey.args = SimpleNamespace(variant="yellowfin")
    journey.assets = {"os_variant": "yellowfin", "display_name": "Yellowfin"}
    journey.receipt = {}
    journey.observe_state = guest.__getitem__

    def only_identity(name, operation):
        if name == "exact-installed-identity":
            operation()

    journey.assertion = only_identity
    journey.pre_auth()
    assert journey.receipt["iso_sha256"] == (
        supplied or hashlib.sha256(b"media").hexdigest())


def test_the_failing_frame_survives_the_recapture(tmp_path):
    """The retry photographs over 10-ready; the first failure keeps its copy."""
    case = next(c for c in CASES["runs"]
                if c["name"] == "flaky-survives-a-second-retry")
    setup = _run_case(case)
    _, log, summary_path, evidence = run_script(
        tmp_path, setup["spec"], setup["args"], setup["tools"], setup["frames"],
        earlier=tuple(case["earlier"]), retry=True)
    row = json.loads(summary_path.read_text())["attempts"][0]["checkpoints"][0]
    [kept] = row["kept_frames"]
    draw(tmp_path / "expected.png", "content")
    assert (evidence / kept).read_bytes() == (tmp_path / "expected.png").read_bytes()
    transcript = (evidence / kept).with_suffix(".ocr.txt").read_text()
    assert "Kernel panic" in transcript, log
    assert "kernel panic" in row["detail"]


def test_a_crashed_retry_does_not_leave_the_older_summary(tmp_path):
    """A summary that misses an attempt must not stand in for the history."""
    case = next(c for c in CASES["runs"] if c["name"] == "all-checkpoints-pass")
    setup = _run_case(case)
    _, _, summary_path, evidence = run_script(
        tmp_path, setup["spec"], setup["args"], setup["tools"], setup["frames"])
    assert summary_path.exists()
    (evidence / "walkthrough-kde.json").write_text("[]")  # crashes the script
    env = {**os.environ, "PATH": str(tmp_path / "bin")}
    command = [sys.executable, str(SCRIPT), str(evidence), "--spec",
               str(setup["spec"]), "--json", str(summary_path), *setup["args"],
               "--retry"]
    crashed = subprocess.run(command, capture_output=True, env=env, check=False)
    assert crashed.returncode != 0
    assert not summary_path.exists()
    (evidence / "walkthrough-kde.json").unlink()
    for _ in range(2):  # the unknown history stays unknown
        retried = subprocess.run(command, capture_output=True, text=True,
                                 env=env, check=False)
        assert retried.returncode == 2, retried.stdout
        summary = json.loads(summary_path.read_text())
        assert summary["outcome"] == "failed"
        assert summary["checkpoints"][0]["reason"] == "earlier-attempts-unknown"


@pytest.mark.parametrize("case", CASES["refusals"], ids=[c["name"] for c in CASES["refusals"]])
def test_refused_invocation(tmp_path, case):
    base = CASES["baseline"]
    rc, log, summary_path, _ = run_script(
        tmp_path, CORPUS / base["spec"], case.get("args", base["args"]),
        base["tools"], base["frames"], env_extra=case.get("env"))
    assert rc == 78, log
    assert any(line.startswith("Bail out! ") for line in log.splitlines()), log
    assert not summary_path.exists()


def test_visual_journey_is_always_a_modified_canary(tmp_path):
    _, log, summary_path, _ = run_script(
        tmp_path, ROOT / "tests" / "install-pipeline-screens.yaml",
        ["--visual-journey", "--flavor", "gnome", "--variant", "yellowfin"],
        ["magick", "tesseract"], {})
    assert json.loads(summary_path.read_text())["evidence_class"] == "modified-canary", log


@pytest.mark.parametrize("mode", ["ready", "ssh"])
def test_settle_loop_retries_with_the_retry_flag(tmp_path, mode):
    """The first capture is judged alone; only the reruns carry history."""
    source = (ROOT / "scripts" / "iso-e2e.sh").read_text()
    start = source.index("run_checkpoint_asserts() {")
    function = source[start:source.index("\n}\n", start) + 3]
    calls = tmp_path / "calls"
    script = f"""
set -euo pipefail
sleep() {{ :; }}
screenshot() {{ :; }}
dump_live_debug_sections() {{ :; }}
python3() {{ echo "$*" >>{calls}; echo "verdict of attempt $(wc -l <{calls})"; [[ $(wc -l <{calls}) -ge 3 ]]; }}
MODE={mode} OUTPUT_DIR={tmp_path} SERIAL_LOG={tmp_path}/serial
{function}
run_checkpoint_asserts
"""
    # BASH_SOURCE has no directory under `bash -c`, so run it from a file.
    (tmp_path / "install-checkpoints.py").touch()
    harness = tmp_path / "harness.sh"
    harness.write_text(script)
    subprocess.run(["bash", str(harness)], check=True, capture_output=True)
    lines = calls.read_text().splitlines()
    assert len(lines) == 3
    assert ["--retry" in line.split() for line in lines] == [False, True, True]
    logged = (tmp_path / "serial").read_text().splitlines()
    assert [line for line in logged if line.startswith("verdict")] == [
        f"verdict of attempt {n}" for n in (1, 2, 3)]


@pytest.mark.parametrize("case", CASES["contracts"], ids=[c["name"] for c in CASES["contracts"]])
def test_contract_case(tmp_path, case):
    spec = CORPUS / case["spec"]
    frames = CASES["baseline"]["frames"]
    rc, log, summary, _ = run_script(tmp_path, spec, ["--flavor", "kde"],
                                     ["magick", "tesseract"], frames)
    assert rc == 78, log
    lines = log.splitlines()
    assert len(lines) == 1, log
    prefix = f"Bail out! invalid checkpoint contract {spec}: "
    assert lines[0].startswith(prefix), log
    assert lines[0].removeprefix(prefix).strip(), "a bailout must explain the refusal"
    assert not summary.exists(), "a refused contract must not leave a verdict behind"


@pytest.mark.parametrize("path", [
    ROOT / "tests" / "install-pipeline-screens.yaml",
    CORPUS / "contract.yaml",
    CORPUS / "forbid-only-required.yaml",
    CORPUS / "regions" / "contract.yaml",
    CORPUS / "regions" / "contract-svg.yaml",
], ids=["shipped-contract", "corpus-contract", "forbid-only-contract",
        "regions-contract", "regions-svg-contract"])
def test_valid_contracts_load(path):
    doc = _load_module().load_spec(str(path))
    assert doc["schema_version"] == 1


def test_corpus_exercises_every_outcome():
    seen = {outcome for case in CASES["runs"]
            for outcome, _reason in case["expect"]["checkpoints"].values()}
    assert seen == OUTCOMES
