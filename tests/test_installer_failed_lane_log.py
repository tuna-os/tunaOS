"""A failed installer lane shows its verdict and serial console in the job log.

Falsification: drop the step from image-installer.yml, stop printing a
failed stage's error, its guest report or the serial tail, print a
repeated message more than once or the SSH probe's messages, print a
recovery key, cut a diagnosis before it is masked, print more than one
diagnosis, login or reboot annotation for a lane, leave the login or reboot
summary out of the verdict block, print a group with --verdicts-only, or move the Lane
verdicts step off the end of the job, and a test here fails.
"""
import json
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/installer-e2e/failed_lane_log.py"
KEY = "-".join(["cbdefghi"] * 8)


def test_prints_failed_stage_and_serial_tail_without_keys(tmp_path):
    (tmp_path / "evidence").mkdir()
    (tmp_path / "evidence" / "usb-stages.json").write_text(json.dumps({
        "boot": "usb", "code": 1,
        "stages": [{"id": "live-boot", "status": "fail", "error": "ssh never answered",
                    "guest": f"--- sessions\nnone {KEY}",
                    "steps": ["typed the name"]}]}))
    (tmp_path / "serial-usb.log").write_text("\n".join(f"line {i}" for i in range(300)) + f"\nkey {KEY}\n")
    out = subprocess.run(["python3", "-I", str(SCRIPT), str(tmp_path), "20"],
                         capture_output=True, text=True, check=True).stdout
    assert "usb-stages.json: code 1" in out
    assert "live-boot: fail: ssh never answered" in out
    assert "--- sessions" in out
    assert "--- steps" in out and "typed the name" in out
    assert "line 299" in out and "line 200" not in out
    assert KEY not in out and "<recovery key>" in out


def test_annotations_and_final_verdicts_follow_serial_output(tmp_path):
    (tmp_path / "evidence").mkdir()
    (tmp_path / "evidence" / "usb-stages.json").write_text(json.dumps({
        "code": 1,
        "stages": [
            {"id": "live-boot", "status": "pass"},
            {"id": "desktop-status", "status": "fail", "error": f"login failed {KEY}"},
        ],
    }))
    (tmp_path / "serial-usb.log").write_text("serial output\n")

    out = subprocess.run(
        ["python3", "-I", str(SCRIPT), str(tmp_path)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout

    assert "::notice title=usb-stages live-boot::pass" in out
    assert (
        "::error title=usb-stages desktop-status::fail: "
        "login failed <recovery key>"
    ) in out
    assert KEY not in out
    assert out.index("serial output") < out.index("=== lane verdicts ===")
    assert out.rstrip().endswith("usb-stages desktop-status: fail")
    verdicts = out.split("=== lane verdicts ===", 1)[1]
    assert "usb-stages live-boot: pass" in verdicts
    assert "usb-stages desktop-status: fail" in verdicts


def diagnosis_annotations(tmp_path, *diagnoses):
    (tmp_path / "evidence").mkdir()
    stages = [{"id": "live-boot", "status": "pass", "blank-diagnosis": "a stage that passed"}]
    stages += [{"id": name, "status": "fail", "error": "blank", "blank-diagnosis": text}
               for name, text in zip(("first-boot-setup", "desktop-status"), diagnoses)]
    for lane in ("cdrom", "usb"):
        (tmp_path / "evidence" / f"{lane}-stages.json").write_text(json.dumps({"code": 1, "stages": stages}))
    out = subprocess.run(["python3", "-I", str(SCRIPT), str(tmp_path)],
                         capture_output=True, text=True, check=True).stdout
    assert KEY not in out
    verdicts = subprocess.run(["python3", "-I", str(SCRIPT), "--verdicts-only", str(tmp_path)],
                              capture_output=True, text=True, check=True).stdout
    assert "diagnosis" not in verdicts
    return [line.split("::", 2)[1:] for line in out.splitlines()
            if line.startswith("::error") and " diagnosis::" in line]


def test_the_first_diagnosis_of_each_lane_is_an_annotation(tmp_path):
    found = diagnosis_annotations(
        tmp_path,
        f"--- dri\ncard0\n--- snapper\n== failed\ngdm.service\n{KEY}\n--- cmdline\nquiet\n",
        "--- snapper\nthe second one\n")
    assert found == [
        [f"error title={lane}-stages first-boot-setup diagnosis",
         "--- snapper == failed gdm.service <recovery key>"]
        for lane in ("cdrom", "usb")
    ]


def test_a_long_diagnosis_is_masked_and_then_cut(tmp_path):
    # The limit falls inside the key: a cut before the mask would show half of it.
    found = diagnosis_annotations(tmp_path, "x" * 1470 + f" {KEY} " + "y" * 5000)
    assert len(found) == 2
    for _, text in found:
        assert len(text) == 1500
        assert text.startswith("x" * 1470) and "cbdefghi" not in text


def test_the_login_summary_is_an_annotation_and_a_verdict_line(tmp_path):
    # The limit falls inside the key: a cut before the mask would show half of it.
    summary = "seat0: gdm-greeter\naccount: none\n"
    summary += "x" * (1470 - len(summary)) + f" {KEY} " + "y" * 5000
    (tmp_path / "evidence").mkdir()
    for lane in ("cdrom", "usb"):
        (tmp_path / "evidence" / f"{lane}-stages.json").write_text(json.dumps({"code": 1, "stages": [
            {"id": "live-boot", "status": "pass", "login-summary": "a stage that passed"},
            {"id": "first-boot-setup", "status": "unverified", "error": "no session", "login-summary": summary},
            {"id": "desktop-status", "status": "fail", "error": "no session", "login-summary": "the second one"},
        ]}))
    full, verdicts = (
        subprocess.run(["python3", "-I", str(SCRIPT), *mode, str(tmp_path)],
                       capture_output=True, text=True, check=True).stdout.splitlines()
        for mode in ([], ["--verdicts-only"]))
    for lane in ("cdrom", "usb"):
        prefix = f"::error title={lane}-stages first-boot-setup login::"
        found = [line for line in full if line.startswith(f"::error title={lane}-stages") and " login::" in line]
        assert len(found) == 1 and found[0].startswith(prefix + "seat0: gdm-greeter account: none xxx")
        text = found[0].removeprefix(prefix)
        assert len(text) == 1500 and "cbdefghi" not in text
        lines = [line for line in verdicts if line.startswith(f"{lane}-stages")]
        assert lines == [
            f"{lane}-stages live-boot: pass",
            f"{lane}-stages first-boot-setup: unverified: no session",
            f"{lane}-stages first-boot-setup login: {text}",
            f"{lane}-stages desktop-status: fail: no session",
        ]


def test_the_reboot_summary_is_an_annotation_and_a_verdict_line(tmp_path):
    # The limit falls inside the key: a cut before the mask would show half of it.
    summary = "probe: 5 attempts\nbtrfs: exit 1\n"
    summary += "x" * (1470 - len(summary)) + f" {KEY} " + "y" * 5000
    (tmp_path / "evidence").mkdir()
    (tmp_path / "evidence" / "usb-stages.json").write_text(json.dumps({"code": 1, "stages": [
        {"id": "seed-migrate", "status": "pass", "reboot-summary": "a stage that passed"},
        {"id": "seed-reboot", "status": "fail", "error": "cut short", "reboot-summary": summary},
        {"id": "seed-reboot", "status": "fail", "error": "cut short", "reboot-summary": "the second one"},
    ]}))
    full, verdicts = (
        subprocess.run(["python3", "-I", str(SCRIPT), *mode, str(tmp_path)],
                       capture_output=True, text=True, check=True).stdout
        for mode in ([], ["--verdicts-only"]))
    prefix = "::error title=usb-stages seed-reboot reboot::"
    found = [line for line in full.splitlines() if line.startswith("::") and " reboot::" in line]
    assert len(found) == 1 and found[0].startswith(prefix + "probe: 5 attempts btrfs: exit 1 xxx")
    text = found[0].removeprefix(prefix)
    assert len(text) == 1500
    assert "cbdefghi" not in full + verdicts
    assert [line for line in verdicts.splitlines() if " reboot: " in line] == [f"usb-stages seed-reboot reboot: {text}"]


def test_verdicts_only_prints_no_groups_or_serial_tail(tmp_path):
    (tmp_path / "evidence").mkdir()
    (tmp_path / "evidence" / "usb-stages.json").write_text(json.dumps({
        "code": 1,
        "stages": [
            {"id": "live-boot", "status": "pass"},
            {"id": "first-boot-setup", "status": "unverified", "note": "no\nsteps"},
            {"id": "desktop-status", "status": "fail",
             "error": f"login failed {KEY} " + "x" * 600, "guest": "guest report"},
        ],
    }))
    (tmp_path / "evidence" / "cdrom-stages.json").write_text("{not json")
    (tmp_path / "serial-usb.log").write_text("serial output\n")

    out = subprocess.run(
        ["python3", "-I", str(SCRIPT), "--verdicts-only", str(tmp_path)],
        capture_output=True, text=True, check=True,
    ).stdout

    lines = out.splitlines()
    assert lines[0] == "=== lane verdicts ==="
    assert lines[1].startswith("cdrom-stages.json: unreadable")
    assert lines[2:4] == [
        "usb-stages live-boot: pass",
        "usb-stages first-boot-setup: unverified: no steps",
    ]
    prefix = "usb-stages desktop-status: fail: "
    assert lines[4].startswith(prefix + "login failed <recovery key> x")
    assert len(lines[4]) == len(prefix) + 405  # head, " ... ", end
    assert len(lines) == 5
    assert KEY not in out
    assert "::" not in out and "serial" not in out and "guest report" not in out


def test_verdicts_only_never_fails(tmp_path):
    (tmp_path / "evidence").mkdir()
    for args in ([str(tmp_path)], []):
        result = subprocess.run(["python3", "-I", str(SCRIPT), "--verdicts-only", *args],
                                capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
    (tmp_path / "evidence" / "usb-stages.json").write_text("[]")
    result = subprocess.run(["python3", "-I", str(SCRIPT), "--verdicts-only", str(tmp_path)],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "usb-stages.json: unreadable" in result.stdout


def test_a_repeated_message_is_printed_once(tmp_path):
    log = [f"[  {i}.000001] unique {i}" for i in range(5)]
    log += ["[  6.000001] sddm[900]: Autologin failed for liveuser"]
    log += [f"[  9.{i:06d}] resolved: Failed to open /etc/resolv.conf" for i in range(200)]
    log += [f"[ 10.{i:06d}] sshd[{i}]: Accepted publickey for liveuser port {i}" for i in range(50)]
    (tmp_path / "serial-cdrom.log").write_text("\n".join(log) + "\n")
    out = subprocess.run(["python3", "-I", str(SCRIPT), str(tmp_path), "10"],
                         capture_output=True, text=True, check=True).stdout
    assert out.count("resolv.conf") == 1
    assert "unique 0" in out and "unique 4" in out
    assert "Accepted publickey" not in out
    session = out.split("display manager and session", 1)[1]
    assert "Autologin failed for liveuser" in session and "unique 4" not in session


def test_missing_evidence_is_not_an_error(tmp_path):
    result = subprocess.run(["python3", "-I", str(SCRIPT), str(tmp_path)], capture_output=True, text=True)
    assert result.returncode == 0
    assert "no lane verdicts" in result.stdout


def test_workflow_runs_it_on_failure_before_the_upload():
    steps = yaml.safe_load((ROOT / ".github/workflows/image-installer.yml").read_text())["jobs"]["e2e"]["steps"]
    names = [s.get("name") for s in steps]
    step = steps[names.index("Show the evidence of a failed lane")]
    assert step["if"] == "failure()"
    assert "failed_lane_log.py" in step["run"]
    assert names.index("Show the evidence of a failed lane") < names.index("Upload evidence")


def test_the_verdicts_are_the_last_step_of_the_job():
    steps = yaml.safe_load((ROOT / ".github/workflows/image-installer.yml").read_text())["jobs"]["e2e"]["steps"]
    step = steps[-1]
    assert step["name"] == "Lane verdicts"
    assert step["if"] == "always()"
    assert step["timeout-minutes"] == 1
    assert "failed_lane_log.py --verdicts-only" in step["run"]
