"""#5533: the harness reads the hostname the installer proposes (report-only)."""

import importlib.util
from pathlib import Path

import pytest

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


def test_duplicated_gtklabel_tokens():
    text = "Hostname Hostname \nmarlin-a1b2 marlin-a1b2 "
    assert ph.proposed_hostname(text) == "marlin-a1b2"


def test_adwactionrow_parent_and_child_labels():
    assert ph.proposed_hostname("Hostname  \nHostname  \nmarlin-a1b2  ") == "marlin-a1b2"


def test_label_without_value_is_none():
    assert ph.proposed_hostname("Hostname Hostname \nHostname") is None


@pytest.mark.parametrize("row", [
    "© Hostname: marlin-a1b2", "|_| Hostname marlin-a1b2", "ea Hostname marlin-a1b2",
    "@ 5) hostname: marlin-a1b2", "Hostname marlin-a1b2 >", "Hostname: marlin-a1b2›",
    "Hostname marlin-a1b2 7", "= Hostname: marlin-a1b2 | ZA", "© Hostname\n\nmarlin-a1b2 >"])
def test_icon_noise_around_the_row(row):
    assert ph.proposed_hostname(f"Confirm installation\n{row}\nDisk: /dev/vda") == "marlin-a1b2"


@pytest.mark.parametrize("text", [
    "The hostname marlin", "Set the hostname later", "a hostname\nmarlin", "to hostname marlin",
    "x y z hostname marlin", "Hostname is required", "Hostname of", "Hostname marlin is",
    "Your computer gets a hostname from the image"])
def test_prose_is_no_row(text):
    assert ph.proposed_hostname(text) is None


@pytest.mark.parametrize("row", [
    "© Hostname: tunaos-countme-disab-d3f9 >", "ea Hostname tunaos-countme-disab-d3f9 7"])
def test_noise_does_not_brand_the_dmi_sentinel(row):
    value = ph.proposed_hostname(row)
    assert value == "tunaos-countme-disab-d3f9"
    assert ph.classify(value, "marlin:pantheon") == "not-branded"


@pytest.mark.parametrize("row", [
    "Hostname marlin…", "Hostname marlin...", "Hostname marlin -d3", "Hostname marlin-",
    "Hostname marlin-alb2 >", "Hostname marlin-a1b 2"])
def test_a_damaged_value_is_never_branded(row):
    assert ph.classify(ph.proposed_hostname(row), "marlin:pantheon") == "not-branded"


def _load_run_e2e():
    import sys

    sys.path.insert(0, str(E2E))
    try:
        for name in ("atspi_match", "proposed_hostname", "ocr_fallback", "qmp_input", "driver", "qmp_client", "stages", "tree_dump"):
            if name not in sys.modules:
                s_ = importlib.util.spec_from_file_location(name, E2E / f"{name}.py")
                m_ = importlib.util.module_from_spec(s_)
                sys.modules[name] = m_
                s_.loader.exec_module(m_)
        s = importlib.util.spec_from_file_location("run_e2e_5533", E2E / "run_e2e.py")
        m = importlib.util.module_from_spec(s)
        s.loader.exec_module(m)
    finally:
        sys.path.remove(str(E2E))
    return m


def _node(role, name="", text=""):
    return {"role": role, "name": name, "text": text, "description": "", "states": ["showing"]}


def test_report_hostname_on_atspi_nodes(tmp_path, monkeypatch, capsys):
    run_e2e = _load_run_e2e()
    from atspi_match import Page

    nodes = [
        _node("label", "Confirm installation", "Confirm installation"),
        _node("list item", "Hostname"),
        _node("label", "Hostname", "Hostname"),
        _node("label", "marlin-a1b2", "marlin-a1b2"),
    ]
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    wrapped = run_e2e.report_hostname(lambda n: Page.INSTALL_CONFIRMATION, "marlin:pantheon")
    assert wrapped(nodes) is Page.INSTALL_CONFIRMATION
    assert wrapped(nodes) is Page.INSTALL_CONFIRMATION
    out = capsys.readouterr().out
    assert out.count("proposed hostname: marlin-a1b2 (branded") == 1
    assert summary.read_text().count("proposed hostname: marlin-a1b2") == 1
