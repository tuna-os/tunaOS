"""The arm64 marlin images get an install-and-boot probe, and it can fail.

Every boot gate and installer lane is x86-only, so the published
linux/arm64 marlin desktops have never been installed by CI (#5425).
`arm64-boot-probe.yml` runs weekly, by hand, and on a pull request that changes
the workflow or its script; `scripts/arm64-boot-probe.sh` installs one
image with `bootc install to-disk` and boots the disk on QEMU's `virt` machine.

Falsification: change the triggers, add a write permission to the workflow,
drop an input default, hand-write its flavor list, accept an unknown flavor or ring, read the stable ring by
default, or make the script accept an
unknown backend or a QEMU that exits without a login prompt, let a required
desktop contract pass as `fail` or `absent`, or require it on a pull request,
and a test below fails.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import textwrap
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")
tomllib = pytest.importorskip("tomllib")

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/arm64-boot-probe.yml"
SCRIPT = ROOT / "scripts/arm64-boot-probe.sh"
INDEX_DIGEST = "sha256:" + "a" * 64
AMD64_DIGEST = "sha256:" + "b" * 64
ARM64_DIGEST = "sha256:" + "c" * 64


def _stub(path: Path, body: str) -> None:
    path.write_text("#!/usr/bin/env bash\n" + textwrap.dedent(body))
    path.chmod(0o755)


# ── workflow ─────────────────────────────────────────────────────────────────

def _workflow() -> dict:
    return yaml.safe_load(WORKFLOW.read_text())


def _step(job: str, step_id: str) -> dict:
    return next(s for s in _workflow()["jobs"][job]["steps"] if s.get("id") == step_id)


def _marlin() -> dict:
    return tomllib.loads((ROOT / "tunaos.toml").read_text())["variants"]["marlin"]


def _marlin_arm64_flavors() -> set[str]:
    marlin = _marlin()
    return {f["id"] for f in marlin["flavors"]
            if f.get("build_image") and f["id"] != "base"
            and "linux/arm64" in f.get("platforms", marlin["platforms"])}


def _run_matrix(tmp_path: Path, flavor: str, marlin: dict | None = None):
    """Run the workflow's own matrix step; yq is a stub that prints the config."""
    config = {"variants": [{"id": "marlin", **(marlin or _marlin())}]}
    (tmp_path / "config.json").write_text(json.dumps(config, default=str))
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _stub(bin_dir / "yq", f'cat "{tmp_path}/config.json"\n')
    output = tmp_path / "output"
    output.touch()
    proc = subprocess.run(
        ["bash", "-c", _step("matrix", "gen")["run"]], cwd=ROOT, text=True, capture_output=True,
        env=os.environ | {"PATH": f"{bin_dir}:{os.environ['PATH']}", "FLAVOR": flavor,
                          "GITHUB_OUTPUT": str(output)})
    outputs = dict(line.split("=", 1) for line in output.read_text().splitlines())
    return proc, json.loads(outputs["flavors"]) if "flavors" in outputs else None


def _triggers() -> dict:
    doc = _workflow()
    return doc.get("on", doc.get(True))


def _env_without_inputs(job: str, step_id: str, name: str) -> str:
    """The value of a step's env entry on an event that has no inputs."""
    expression = _step(job, step_id)["env"][name]
    match = re.fullmatch(r"\$\{\{ inputs\.(\w+) \|\| '([^']*)' \}\}", expression)
    return match.group(2) if match else ""


def test_the_probe_runs_by_hand_weekly_and_on_its_own_changes():
    triggers = _triggers()
    assert set(triggers) == {"workflow_dispatch", "schedule", "pull_request"}
    assert set(triggers["workflow_dispatch"]["inputs"]) == {"flavor", "ring"}
    assert set(triggers["pull_request"]) == {"paths"}
    assert set(triggers["pull_request"]["paths"]) == {
        str(WORKFLOW.relative_to(ROOT)), str(SCRIPT.relative_to(ROOT))}
    [schedule] = triggers["schedule"]
    minute, hour, day, month, weekday = schedule["cron"].split()
    assert minute.isdigit() and int(minute) % 5 != 0, "off-peak minute"
    assert hour.isdigit() and weekday.isdigit() and (day, month) == ("*", "*"), "weekly"


def test_the_workflow_is_read_only():
    doc = _workflow()
    assert doc["permissions"] == {"contents": "read", "packages": "read"}
    for name, job in doc["jobs"].items():
        assert "permissions" not in job, name


def test_the_default_ring_is_testing():
    """New images land in :<flavor>-testing; the bare tag moves only after a soak."""
    ring = _triggers()["workflow_dispatch"]["inputs"]["ring"]
    assert ring["type"] == "choice"
    assert ring["options"] == ["testing", "stable"]
    assert ring["default"] == "testing"


def test_without_inputs_every_arm64_flavor_is_selected(tmp_path):
    proc, flavors = _run_matrix(tmp_path, _env_without_inputs("matrix", "gen", "FLAVOR"))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert sorted(flavors) == sorted(_marlin_arm64_flavors())


def test_without_inputs_the_testing_ring_is_read(tmp_path):
    proc, _ = _run_resolve(tmp_path, BOTH_PLATFORMS, _env_without_inputs("probe", "resolve", "RING"))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert (tmp_path / "env").read_text() == "IMAGE_TAG=kde-testing\n"


def test_no_run_block_interpolates_an_expression():
    for job in _workflow()["jobs"].values():
        for step in job["steps"]:
            assert "${{" not in step.get("run", ""), step.get("name")


def test_the_default_matrix_is_the_marlin_arm64_cells(tmp_path):
    expected = _marlin_arm64_flavors()
    assert {"gnome", "kde", "cosmic", "niri", "xfce", "tuna"} <= expected
    proc, flavors = _run_matrix(tmp_path, "all")
    assert proc.returncode == 0, proc.stderr
    assert sorted(flavors) == sorted(expected)


def test_one_flavor_can_be_selected(tmp_path):
    proc, flavors = _run_matrix(tmp_path, "niri")
    assert proc.returncode == 0, proc.stderr
    assert flavors == ["niri"]


@pytest.mark.parametrize("flavor", ["nope", "base", "gnome-nvidia", "", 'x" or true or "'])
def test_an_unknown_flavor_fails(tmp_path, flavor):
    proc, flavors = _run_matrix(tmp_path, flavor)
    assert proc.returncode != 0
    assert flavors is None


def test_an_empty_matrix_fails(tmp_path):
    amd64_only = {"platforms": ["linux/amd64"], "flavors": [{"id": "gnome", "build_image": True}]}
    proc, flavors = _run_matrix(tmp_path, "all", amd64_only)
    assert proc.returncode != 0
    assert flavors is None


BOTH_PLATFORMS = {"manifests": [
    {"digest": AMD64_DIGEST, "platform": {"os": "linux", "architecture": "amd64"}},
    {"digest": ARM64_DIGEST, "platform": {"os": "linux", "architecture": "arm64"}}]}


def _run_resolve(tmp_path: Path, index: dict, ring: str = "testing"):
    """Run the workflow's own resolve step; skopeo is a stub that logs its arguments."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (tmp_path / "index.json").write_text(json.dumps(index))
    _stub(bin_dir / "sudo", 'exec "$@"\n')
    _stub(bin_dir / "skopeo", f'printf "%s\\n" "$*" >>"{tmp_path}/skopeo.log"\ncat "{tmp_path}/index.json"\n')
    output = tmp_path / "output"
    output.touch()
    proc = subprocess.run(
        ["bash", "-c", _step("probe", "resolve")["run"]], cwd=ROOT, text=True, capture_output=True,
        env=os.environ | {"PATH": f"{bin_dir}:{os.environ['PATH']}", "FLAVOR": "kde",
                          "RING": ring, "PUBLISH_DEST": "registry.example/ns",
                          "GITHUB_OUTPUT": str(output), "GITHUB_ENV": str(tmp_path / "env")})
    return proc, output.read_text()


def test_the_probe_tests_the_arm64_digest_not_the_index(tmp_path):
    proc, output = _run_resolve(tmp_path, BOTH_PLATFORMS)
    assert proc.returncode == 0, proc.stderr
    assert output.strip() == f"image=registry.example/ns/marlin@{ARM64_DIGEST}"


def test_an_index_without_arm64_fails(tmp_path):
    proc, output = _run_resolve(tmp_path, {"manifests": [
        {"digest": AMD64_DIGEST, "platform": {"os": "linux", "architecture": "amd64"}}]})
    assert proc.returncode != 0
    assert output == ""
    assert "marlin:kde-testing" in proc.stdout


@pytest.mark.parametrize("ring,tag", [("testing", "kde-testing"), ("stable", "kde")])
def test_the_ring_selects_the_tag(tmp_path, ring, tag):
    proc, output = _run_resolve(tmp_path, BOTH_PLATFORMS, ring)
    assert proc.returncode == 0, proc.stderr
    assert output.strip() == f"image=registry.example/ns/marlin@{ARM64_DIGEST}"
    calls = (tmp_path / "skopeo.log").read_text().splitlines()
    assert calls == [f"inspect --raw docker://registry.example/ns/marlin:{tag}"]
    assert (tmp_path / "env").read_text() == f"IMAGE_TAG={tag}\n"


@pytest.mark.parametrize("ring", ["", "nope", "Testing", "testing stable"])
def test_an_unknown_ring_fails_before_the_registry_read(tmp_path, ring):
    proc, output = _run_resolve(tmp_path, BOTH_PLATFORMS, ring)
    assert proc.returncode != 0
    assert "::error::" in proc.stdout
    assert output == ""
    assert not (tmp_path / "skopeo.log").exists()


@pytest.mark.parametrize("tag,expected", [
    ({"IMAGE_TAG": "kde-testing"}, "marlin:kde-testing"), ({}, "not resolved")])
def test_the_summary_names_the_resolved_tag(tmp_path, tag, expected):
    step = next(s for s in _workflow()["jobs"]["probe"]["steps"]
                if "GITHUB_STEP_SUMMARY" in s.get("run", ""))
    summary = tmp_path / "summary"
    proc = subprocess.run(
        ["bash", "-c", step["run"]], text=True, capture_output=True,
        env=os.environ | {"FLAVOR": "kde", "IMAGE": "", "RUNNER_TEMP": str(tmp_path),
                          "GITHUB_STEP_SUMMARY": str(summary)} | tag)
    assert proc.returncode == 0, proc.stderr
    assert expected in summary.read_text().splitlines()[0]


@pytest.mark.parametrize("event,required", [
    ("schedule", "1"), ("workflow_dispatch", "1"), ("pull_request", "0")])
def test_the_event_decides_whether_the_contract_is_required(tmp_path, event, required):
    """A pull request run reads published images, not the diff, so it only reports."""
    step = next(s for s in _workflow()["jobs"]["probe"]["steps"]
                if "arm64-boot-probe.sh" in s.get("run", ""))
    match = re.fullmatch(
        r"\$\{\{ github\.event_name == '(\w+)' && '(\d)' \|\| '(\d)' \}\}",
        step["env"]["REQUIRE_CONTRACT"])
    assert match
    name, then, otherwise = match.groups()
    value = then if event == name else otherwise
    assert value == required
    # sudo drops the environment, so run the step with a sudo that does too.
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _stub(bin_dir / "sudo", 'exec env -i PATH="$PATH" "$@"\n')
    # Not _stub: its `env bash` line would find this stub again.
    (bin_dir / "bash").write_text('#!/bin/sh\nprintf "%s" "${REQUIRE_CONTRACT-unset}"\n')
    (bin_dir / "bash").chmod(0o755)
    proc = subprocess.run(
        ["/bin/bash", "-c", step["run"]], text=True, capture_output=True, check=False,
        env=os.environ | {"PATH": f"{bin_dir}:{os.environ['PATH']}", "IMAGE": "example",
                          "RUNNER_TEMP": str(tmp_path), "REQUIRE_CONTRACT": value})
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == required


def test_the_evidence_is_uploaded_on_failure_without_the_disk():
    job = _workflow()["jobs"]["probe"]
    assert job["runs-on"] == "ubuntu-24.04-arm"
    assert job["strategy"]["fail-fast"] is False
    upload = next(s for s in job["steps"] if "upload-artifact" in s.get("uses", ""))
    assert upload["if"] == "always()"
    names = {Path(line).name for line in upload["with"]["path"].splitlines()}
    assert names == {"install.log", "serial.log", "verdict.json"}


# ── script ───────────────────────────────────────────────────────────────────

def _run_probe(tmp_path: Path, *, machine: str = "aarch64", backend: str = "ostree", sealed: int = 0,
               qemu: str = "exit 0", install_rc: int = 0, args: list[str] | None = None, **env: str):
    """Run the probe with stub podman, uname and QEMU.

    `qemu` is shell run by the fake QEMU, with $serial set to its serial log.
    """
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _stub(bin_dir / "uname", f"echo {machine}\n")
    _stub(bin_dir / "podman", f"""\
        printf '%s\\n' "$*" >>"{tmp_path}/podman.log"
        case "$*" in
        *"install to-disk"*) echo "stub install"; exit {install_rc} ;;
        run*) printf 'BACKEND={backend}\\nSEALED={sealed}\\n' ;;
        esac
    """)
    _stub(bin_dir / "losetup", "exit 0\n")
    _stub(bin_dir / "qemu-system-aarch64", f"""\
        echo $$ >"{tmp_path}/qemu.pid"
        for arg in "$@"; do [[ "$arg" == file:* ]] && serial="${{arg#file:}}"; done
        {qemu}
    """)
    (tmp_path / "code.fd").write_text("code")
    (tmp_path / "vars.fd").write_text("vars")
    work = tmp_path / "work"
    proc = subprocess.run(
        ["bash", str(SCRIPT), *(args if args is not None else ["example/marlin:kde", str(work)])],
        text=True, capture_output=True, timeout=60,
        env=os.environ | {"PATH": f"{bin_dir}:{os.environ['PATH']}",
                          "FIRMWARE_CODE": str(tmp_path / "code.fd"),
                          "FIRMWARE_VARS": str(tmp_path / "vars.fd"),
                          "BOOT_TIMEOUT": "20", "MARKER_TIMEOUT": "1", "POLL_INTERVAL": "0.1"} | env)
    verdict = work / "verdict.json"
    calls = tmp_path / "podman.log"
    return (proc, json.loads(verdict.read_text()) if verdict.exists() else None,
            calls.read_text() if calls.exists() else "")


def _install_call(calls: str) -> str:
    return next(line for line in calls.splitlines() if "install to-disk" in line)


LOGIN = r"""printf 'Arch Linux\r\n\r\nmarlin login: ' >>"$serial";"""


def test_a_host_that_is_not_aarch64_is_refused(tmp_path):
    proc, verdict, calls = _run_probe(tmp_path, machine="x86_64")
    assert proc.returncode == 2
    assert verdict is None
    assert calls == ""


@pytest.mark.parametrize("args", [[], ["", "work"], ["example/marlin:kde"], ["example/marlin:kde", ""]])
def test_an_empty_argument_is_refused(tmp_path, args):
    proc, _, calls = _run_probe(tmp_path, args=args)
    assert proc.returncode == 2
    assert calls == ""


def test_an_unknown_backend_fails_before_the_install(tmp_path):
    proc, verdict, calls = _run_probe(tmp_path, backend="unknown")
    assert proc.returncode == 1
    assert "install to-disk" not in calls
    assert (verdict["stage"], verdict["backend"], verdict["result"]) == ("probe", "unknown", "fail")


def test_a_failed_install_fails(tmp_path):
    proc, verdict, _ = _run_probe(tmp_path, install_rc=3)
    assert proc.returncode != 0
    assert (verdict["stage"], verdict["login"], verdict["result"]) == ("install", False, "fail")
    assert "stub install" in (tmp_path / "work/install.log").read_text()


def test_qemu_that_exits_without_a_login_prompt_fails(tmp_path):
    # A PAM service name is not a prompt.
    proc, verdict, _ = _run_probe(
        tmp_path, qemu="""echo 'su[1]: pam_unix(login:session): opened' >>"$serial"; exit 0""")
    assert proc.returncode == 1
    assert (verdict["stage"], verdict["login"], verdict["result"]) == ("boot", False, "fail")


def test_no_login_prompt_in_time_fails_and_stops_qemu(tmp_path):
    proc, verdict, _ = _run_probe(tmp_path, qemu="exec sleep 60", BOOT_TIMEOUT="1")
    assert proc.returncode == 1
    assert (verdict["stage"], verdict["login"], verdict["result"]) == ("boot", False, "fail")
    with pytest.raises(ProcessLookupError):
        os.kill(int((tmp_path / "qemu.pid").read_text()), 0)


@pytest.mark.parametrize("console,marker", [
    ("", "absent"),
    ("TUNAOS_DESKTOP_CONTRACT_OK desktop=kde", "ok"),
    ("TUNAOS_DESKTOP_CONTRACT_WAIVED desktop=kde missing=1", "waived"),
    ("TUNAOS_DESKTOP_CONTRACT_FAIL desktop=kde", "fail"),
])
def test_a_login_prompt_passes_whatever_the_contract_says(tmp_path, console, marker):
    proc, verdict, _ = _run_probe(
        tmp_path, qemu=f"""{LOGIN} echo '{console}' >>"$serial"; exec sleep 60""")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert verdict == {"image": "example/marlin:kde", "stage": "boot", "backend": "ostree", "sealed": False,
                       "accel": verdict["accel"], "login": True, "contract_marker": marker, "result": "pass"}
    assert verdict["accel"] in {"kvm", "tcg"}


@pytest.mark.parametrize("console,marker,passes", [
    ("", "absent", False),
    ("TUNAOS_DESKTOP_CONTRACT_OK desktop=kde", "ok", True),
    ("TUNAOS_DESKTOP_CONTRACT_WAIVED desktop=kde missing=1", "waived", True),
    ("TUNAOS_DESKTOP_CONTRACT_FAIL desktop=kde", "fail", False),
])
def test_a_required_contract_is_judged(tmp_path, console, marker, passes):
    proc, verdict, _ = _run_probe(
        tmp_path, qemu=f"""{LOGIN} echo '{console}' >>"$serial"; exec sleep 60""",
        REQUIRE_CONTRACT="1")
    assert proc.returncode == (0 if passes else 1), proc.stdout + proc.stderr
    assert (verdict["stage"], verdict["login"], verdict["contract_marker"], verdict["result"]) == (
        "boot" if passes else "contract", True, marker, "pass" if passes else "fail")
    assert ("FAIL contract:" in proc.stderr) is not passes
    assert "marlin login:" in (tmp_path / "work/serial.log").read_text()
    assert (tmp_path / "work/install.log").exists()


def test_the_marker_wait_outlasts_the_contract_unit():
    """A shorter wait reads a slow unit as absent."""
    wait = int(re.search(r"MARKER_TIMEOUT:-(\d+)", SCRIPT.read_text()).group(1))
    unit = (ROOT / "build_scripts/desktop/install-desktop.sh").read_text()
    limits = [int(v) for v in re.findall(r"^TimeoutStartSec=(\d+)$", unit, re.MULTILINE)]
    assert limits and wait > max(limits)


@pytest.mark.parametrize("backend,sealed,present,absent", [
    ("ostree", 0, [], ["--composefs-backend", "--filesystem"]),
    ("ostree", 1, ["--filesystem ext4"], ["--composefs-backend"]),
    ("composefs-native", 0, ["--composefs-backend"], ["--filesystem"]),
    ("composefs-native", 1, ["--composefs-backend", "--filesystem ext4"], []),
])
def test_the_install_follows_the_probed_backend(tmp_path, backend, sealed, present, absent):
    proc, verdict, calls = _run_probe(
        tmp_path, backend=backend, sealed=sealed, qemu=f"{LOGIN} exec sleep 60")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert (verdict["backend"], verdict["sealed"]) == (backend, bool(sealed))
    call = _install_call(calls)
    for flag in ["--via-loopback", "--generic-image", "--wipe", "console=ttyAMA0,115200",
                 "tunaos.countme=0", *present]:
        assert flag in call
    for flag in absent:
        assert flag not in call
    assert re.search(r"-v \S*/00-tunaos\.toml:/usr/lib/bootc/install/00-tunaos\.toml:ro", call)
