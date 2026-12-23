"""The installer's own hostname function is asked over SSH (#5533)."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "installer-e2e" / "probe_proposed_hostname.py"
WORKFLOW = ROOT / ".github" / "workflows" / "installer-smoke.yml"
sys.path.insert(0, str(SCRIPT.parent))

import check_proposed_hostname as verdict
import probe_proposed_hostname as probe

LAUNCHER = "/app/bin/bootc-installer"


@pytest.mark.parametrize("text", [
    f"{probe.MARKER}marlin-a1b2\n",
    f"product_name: tunaos-countme-disabled\nINFO hostname x\n{probe.MARKER}marlin-a1b2\r\nbye\n"])
def test_the_value_comes_from_the_marker_line(text):
    assert probe.parse(text) == "marlin-a1b2"


@pytest.mark.parametrize("text", [
    "", "marlin-a1b2\n", "hostname: marlin-a1b2\n", probe.MARKER, f"{probe.MARKER}\nmarlin\n",
    f"log: {probe.MARKER}marlin\n", f"{probe.MARKER}two words\n",
    f"{probe.MARKER}marlin-a1b2\n{probe.MARKER}marlin-c3d4\n"])
def test_no_clear_marker_line_is_no_value(text):
    assert probe.parse(text) is None


def _installer(tmp_path, body):
    """A launcher and a package like the ones in the Flatpak; returns the launcher."""
    core = tmp_path / "pkgdata" / "bootc_installer" / "core"
    core.mkdir(parents=True)
    (core.parent / "__init__.py").touch()
    (core / "__init__.py").touch()
    (core / "system.py").write_text(
        "class Systeminfo:\n    @staticmethod\n    def generate_hostname(stem=None):\n"
        f"        {body}\n", encoding="utf-8")
    launcher = tmp_path / "bootc-installer"
    launcher.write_text(f"import os\nVERSION = '1'\npkgdatadir = '{tmp_path / 'pkgdata'}'\n",
                        encoding="utf-8")
    return launcher


def _probe(tmp_path, sshpass):
    """Run the script with a fake `sshpass`; return the result and the output file."""
    fake = tmp_path / "bin" / "sshpass"
    fake.parent.mkdir()
    fake.write_text("#!/bin/bash\n" + sshpass, encoding="utf-8")
    fake.chmod(0o755)
    out = tmp_path / "smoke-out"
    out.mkdir()
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "marlin", "pantheon", str(out)],
        env={**os.environ, "PATH": f"{fake.parent}:{os.environ['PATH']}"},
        capture_output=True, text=True, check=False)
    return result, out / verdict.PROBE_NAME.format(flavor="pantheon")


@pytest.mark.parametrize("value, classification", [
    ("marlin-a1b2", "branded"), ("tunaos-countme-disab-d3f9", "not-branded")])
def test_the_installer_function_is_asked(tmp_path, value, classification):
    """The program sent on stdin runs here against a package shaped like the installer."""
    launcher = _installer(tmp_path, f"print('noise'); return {value!r}")
    result, path = _probe(
        tmp_path, f"echo 'product_name: sentinel'\nsed 's#{LAUNCHER}#{launcher}#' | {sys.executable} -\n")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "product_name: sentinel" in result.stdout
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "variant": "marlin", "value": value, "classification": classification,
        "source": "installer-code"}
    assert not path.match("walkthrough-*.json")


@pytest.mark.parametrize("sshpass", [
    "echo 'reason: refused' >&2; exit 255\n",
    "echo 'reason: no marker' >&2\n",
    f"echo '{probe.MARKER}marlin-a1b2'; echo 'reason: late' >&2; exit 1\n"])
def test_a_failure_writes_no_value_and_says_why(tmp_path, sshpass):
    result, path = _probe(tmp_path, "cat >/dev/null\n" + sshpass)
    assert result.returncode != 0
    assert not path.exists()
    assert "reason:" in result.stdout


def test_a_timeout_writes_no_value(tmp_path, monkeypatch, capsys):
    def hang(*args, **kwargs):
        assert kwargs["timeout"] > 0
        raise subprocess.TimeoutExpired(args[0], kwargs["timeout"], stderr=b"reason: stuck\n")
    monkeypatch.setattr(probe.subprocess, "run", hang)
    assert probe.main("marlin", "pantheon", tmp_path) != 0
    assert not list(tmp_path.iterdir())
    assert "reason: stuck" in capsys.readouterr().out


def test_guest_text_cannot_be_a_workflow_command(tmp_path):
    result, _ = _probe(tmp_path, "cat >/dev/null\necho '::error::injected'\necho '##[error]injected' >&2\n")
    assert "injected" in result.stdout
    assert not [ln for ln in result.stdout.splitlines()
                if ln.lstrip().startswith("::") and "injected" in ln]
    assert "##[" not in result.stdout


def test_the_probe_step_is_opt_in_and_runs_before_the_walkthrough():
    steps = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["smoke"]["steps"]

    def index(text):
        [found] = [i for i, s in enumerate(steps) if text in str(s.get("run", ""))]
        return found

    at = index(SCRIPT.name)
    assert index("tuna-installer-ready 2>/dev/null | head") < at < index("installer-walkthrough.py")
    step = steps[at]
    assert "inputs.require_branded_hostname &&" in step["if"]
    # Only these two flavors run org.bootcinstaller.Installer.
    assert "gnome" in step["if"] and "pantheon" in step["if"]
    assert not [f for f in ("kde", "cosmic", "niri", "xfce") if f in step["if"]]
    # A failed probe must not stop the walkthrough.
    assert step["continue-on-error"] is True
    assert "${{" not in step["run"]
