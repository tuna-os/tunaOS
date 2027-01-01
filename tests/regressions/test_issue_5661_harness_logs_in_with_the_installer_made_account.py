"""tunaOS#5661: the harness logs in with the installer-made account on snapper:gnome.

Snapper GNOME makes the account in the installer (pages-snapper.conf with the
user page), like a native frontend, even though its app id is org.gnome.Setup.
Stage 5 must log in as that account instead of driving a first-boot wizard
that never runs (the account exists). installer_made_account names the cells;
other GNOME cells still drive gnome-initial-setup.

Falsification: behavioral. Revert installer_made_account to the native-prefix
check and test_snapper_gnome_with_gnome_setup_logs_in fails; return True for
every cell and test_gnome_cells_drive_the_wizard fails.
"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
E2E = ROOT / "scripts/installer-e2e"


def load():
    sys.path.insert(0, str(E2E))
    spec = importlib.util.spec_from_file_location("run_e2e_5661_login", E2E / "run_e2e.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_snapper_gnome_with_gnome_setup_logs_in():
    run_e2e = load()
    assert run_e2e.installer_made_account("org.gnome.Setup", "snapper:gnome")


def test_icefish_with_gnome_setup_logs_in():
    """NixOS's GDM never starts GNOME Initial Setup (#5291)."""
    run_e2e = load()
    assert run_e2e.installer_made_account("org.gnome.Setup", "icefish:gnome")


def test_native_frontends_log_in():
    run_e2e = load()
    assert run_e2e.installer_made_account("org.tunaos.InstallerKde", "bonito:kde")


def test_gnome_cells_drive_the_wizard():
    run_e2e = load()
    assert not run_e2e.installer_made_account("org.gnome.Setup", "bonito:gnome")
    assert not run_e2e.installer_made_account("org.gnome.Setup", "yellowfin:gnome")
