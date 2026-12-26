"""Text the checkpoint script writes carries no harness secret (#3475)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "install-checkpoints.py"

SECRET = "Made-Up-Passphrase-42"
KEY_BLOCK = (
    "-----BEGIN OPENSSH PRIVATE KEY-----\n"
    "bWFkZXVwa2V5Ym9keQ\n"
    "-----END OPENSSH PRIVATE KEY-----"
)

# Measures every frame as not blank, and "converts" by copying. The pixels do
# not matter here, and with the real tool these tests would be skipped wherever
# it is missing, as in CI.
FAKE_MAGICK = """#!/bin/sh
for last; do :; done
case "$last" in
    info:) echo 0.3 ;;
    *) cp "$1" "$last" ;;
esac
"""


def run(tmp_path, screen, secrets, *extra):
    """One checkpoint over one frame that a fake tesseract reads as `screen`."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    (tmp_path / "screen.txt").write_text(screen)
    for name, body in (
        ("tesseract", f'#!/bin/sh\ncat "{tmp_path}/screen.txt"\n'),
        ("magick", FAKE_MAGICK),
    ):
        (bin_dir / name).write_text(body)
        (bin_dir / name).chmod(0o755)
    frame = tmp_path / "frame.png"
    if not frame.exists():
        frame.write_bytes(b"not a real picture")
    contract = tmp_path / "contract.yaml"
    contract.write_text(
        "schema_version: 1\n"
        "checkpoints:\n"
        "  - id: ready\n"
        "    phase: live\n"
        "    frames: [frame]\n"
        "    required: true\n"
        "    match: all\n"
        f"    keywords: ['welcome', '{SECRET.lower()}']\n"
        "    forbid: ['kernel panic']\n"
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("TUNAOS_")}
    env["PATH"] = f"{bin_dir}{os.pathsep}{env['PATH']}"
    env.update(secrets)
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(tmp_path), "--spec", str(contract),
         "--flavor", "gnome", *extra],
        capture_output=True, text=True, env=env, check=False,
    )
    summary = json.loads((tmp_path / "install-checkpoints-gnome.json").read_text())
    return result, summary


def verdict(result, summary):
    return result.returncode, [
        (row["id"], row["outcome"], row["reason"]) for row in summary["checkpoints"]
    ]


def written_text(tmp_path):
    return [*tmp_path.glob("*.ocr.txt"), *tmp_path.glob("install-checkpoints-*.json")]


SCREEN = f"Welcome {SECRET}\nkernel panic\n{KEY_BLOCK}\n"
ENV = {"TUNAOS_E2E_INSTALL_PASSWORD": SECRET}


@pytest.mark.parametrize("variable",
                         ["TUNAOS_E2E_INSTALL_PASSWORD", "TUNAOS_E2E_LUKS_PASS"])
def test_all_four_outputs_are_redacted(tmp_path, variable):
    result, summary = run(tmp_path, SCREEN, {variable: SECRET})
    transcript = tmp_path / "frame.ocr.txt"
    kept = tmp_path / "attempt-1-frame.ocr.txt"
    assert transcript.exists() and kept.exists()
    outputs = {path.name: path.read_text() for path in written_text(tmp_path)}
    outputs["TAP"] = result.stdout + result.stderr
    for name, text in outputs.items():
        assert SECRET.lower() not in text.lower(), name
        assert "bwfkzxvwa2v5ym9kes" not in text.lower(), name
        assert "bwfkzxvwa2v5ym9keq" not in text.lower(), name
        assert "[redacted]" in text, name
    assert summary["checkpoints"][0]["matched"] == ["welcome", "[redacted]"]


def test_verdict_is_the_same_with_and_without_redaction_and_on_retry(tmp_path):
    screen = f"Welcome {SECRET}\n"
    for name in ("plain", "redacted"):
        (tmp_path / name).mkdir()
    plain = verdict(*run(tmp_path / "plain", screen, {}))
    first = verdict(*run(tmp_path / "redacted", screen, ENV))
    cached = tmp_path / "redacted" / "frame.ocr.txt"
    assert SECRET not in cached.read_text()
    retry = verdict(*run(tmp_path / "redacted", screen, ENV, "--retry"))
    assert plain == first == retry == (0, [("ready", "passed", "checks-held")])


def test_a_repeated_failure_is_still_kept_only_once(tmp_path):
    # The forbidden text is itself the secret, so the earlier summary holds
    # the redacted form of what this run reads.
    secrets = {"TUNAOS_E2E_LUKS_PASS": "kernel panic"}
    run(tmp_path, "welcome kernel panic\n", secrets)
    assert list(tmp_path.glob("attempt-1-*"))
    run(tmp_path, "welcome kernel panic\n", secrets, "--retry")
    assert not list(tmp_path.glob("attempt-2-*"))


@pytest.mark.parametrize("value", ["", "a", "come"])
def test_short_values_do_not_destroy_screen_text(tmp_path, value):
    run(tmp_path, "Welcome kernel panic\n", {"TUNAOS_E2E_LUKS_PASS": value})
    assert "Welcome kernel panic" in (tmp_path / "frame.ocr.txt").read_text()


def redact_logs(root, secrets):
    env = {k: v for k, v in os.environ.items() if not k.startswith("TUNAOS_")}
    env.update(secrets)
    return subprocess.run([sys.executable, str(SCRIPT), str(root), "--redact-logs"],
                          capture_output=True, text=True, env=env, check=False)


def test_uploaded_logs_are_redacted_and_other_bytes_kept(tmp_path):
    journey = tmp_path / "visual-journey.abc123"
    journey.mkdir()
    before = f"\x1b[0m ok\r\nlogin {SECRET}\r\n{KEY_BLOCK}\r\ntail".encode() + b"\xff\xfe\x00"
    after = b"\x1b[0m ok\r\nlogin [redacted]\r\n[redacted]\r\ntail\xff\xfe\x00"
    logs = [tmp_path / name for name in
            ("serial.log", "live-serial.log", "installed-serial.log",
             "luks-evidence.log")]
    logs += [journey / "serial.log", journey / "tpm.log"]
    for path in logs:
        path.write_bytes(before)
    result = redact_logs(tmp_path, {"TUNAOS_E2E_LUKS_PASS": SECRET})
    assert result.returncode == 0, result.stderr
    for path in logs:
        assert path.read_bytes() == after, path


def test_redacting_logs_skips_absent_files_and_symlinks(tmp_path):
    root = tmp_path / "out"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "x.log").write_text(SECRET)
    (root / "serial.log").symlink_to(outside / "x.log")
    (root / "visual-journey.link").symlink_to(outside)
    result = redact_logs(root, {"TUNAOS_E2E_LUKS_PASS": SECRET})
    assert result.returncode == 0, result.stderr
    assert (outside / "x.log").read_text() == SECRET


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write a read-only file")
def test_a_log_that_cannot_be_rewritten_is_removed(tmp_path):
    log = tmp_path / "serial.log"
    log.write_text(SECRET)
    log.chmod(0o400)
    result = redact_logs(tmp_path, {"TUNAOS_E2E_LUKS_PASS": SECRET})
    assert result.returncode == 0, result.stderr
    assert not log.exists()


def test_the_workflow_redacts_before_it_bundles_and_uploads():
    text = (ROOT / ".github/workflows/luks-e2e.yml").read_text()
    step = text[text.index("- name: Collect evidence"):
                text.index("- name: Upload LUKS evidence")]
    chown = step.index("sudo chown -R")
    redaction = step.index("install-checkpoints.py luks-out --redact-logs")
    assert chown < redaction < step.index("scripts/evidence-bundle.sh")
    # The step must hold the values iso-e2e.sh types; its exports end with it.
    harness = (ROOT / "scripts/iso-e2e.sh").read_text()
    password = re.search(r"TUNAOS_E2E_INSTALL_PASSWORD:-([^}]+)\}\"", harness)[1]
    luks = re.search(r'^E2E_LUKS_PASS="([^"]+)"', harness, re.MULTILINE)[1]
    assert f"TUNAOS_E2E_INSTALL_PASSWORD: {password}\n" in step
    assert f"TUNAOS_E2E_LUKS_PASS: {luks}\n" in step


def test_the_harness_hashes_the_iso_it_boots(tmp_path):
    harness = (ROOT / "scripts/iso-e2e.sh").read_text()
    start = harness.index('TUNAOS_E2E_MEDIA_SHA256="')
    block = harness[start:harness.index("export TUNAOS_E2E_MEDIA_SHA256\n", start)]
    iso = tmp_path / "a b.iso"
    iso.write_bytes(b"media")
    result = subprocess.run(
        ["bash", "-euo", "pipefail", "-c",
         block + 'printf %s "$TUNAOS_E2E_MEDIA_SHA256"'],
        capture_output=True, text=True, check=True, env={**os.environ, "ISO_PATH": str(iso)})
    assert result.stdout == hashlib.sha256(b"media").hexdigest()
