"""#5533: the harness reads the hostname the installer proposes (report-only)."""

import importlib.util
from pathlib import Path

E2E = Path(__file__).resolve().parents[1] / "scripts" / "installer-e2e"
spec = importlib.util.spec_from_file_location("proposed_hostname", E2E / "proposed_hostname.py")
ph = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ph)


def summary(host):
    return f"Confirm installation\nImage: ghcr.io/tuna-os/marlin:pantheon\nHostname: {host}\nDisk: /dev/vda"


def test_not_branded_dmi_sentinel():
    value = ph.proposed_hostname(summary("tunaos-countme-disab-d3f9"))
    assert value == "tunaos-countme-disab-d3f9"
    assert ph.classify(value, "marlin:pantheon") == "not-branded"


def test_branded():
    value = ph.proposed_hostname(summary("marlin-a1b2"))
    assert ph.classify(value, "marlin:pantheon") == "branded"
    assert ph.classify("marlin", "marlin:pantheon") == "branded"


def test_not_branded_hardware_model():
    value = ph.proposed_hostname(summary("framework-13-a7c3"))
    assert ph.classify(value, "marlin:pantheon") == "not-branded"


def test_value_on_next_line():
    assert ph.proposed_hostname("Hostname\nmarlin-a1b2\nDisk") == "marlin-a1b2"


def test_no_hostname_row():
    assert ph.proposed_hostname("Confirm installation\nDisk: /dev/vda") is None
    assert ph.report_line("Confirm installation", "marlin:pantheon") is None


def test_report_line_names_value_and_class():
    line = ph.report_line(summary("marlin-a1b2"), "marlin:pantheon")
    assert "marlin-a1b2" in line and "branded" in line and "#5533" in line
