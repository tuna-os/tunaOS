"""Issue #4698: the package-source gate must see repositories added in scripts.

PACKAGE-SOURCING.md says an https repository must stay signed, but the gate
read only manifests and tunaos.toml. sailfin (`zypper addrepo -fG`) and the
CachyOS overlay (`SigLevel = Never`) turned signature checks off in places
the gate never looked. A change that ADDS such a line must now fail.

Falsification: on the unfixed tree `unsigned_source_errors` does not exist, so
every test here fails with AttributeError; with a pattern removed, its case
in the first test reports no error.
"""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).parents[2]
SPEC = importlib.util.spec_from_file_location(
    "check_package_sources", ROOT / "scripts" / "check-package-sources.py"
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def diff(path, *added):
    body = "".join(f"+{line}\n" for line in added)
    return f"+++ b/{path}\n@@ -0,0 +10,{len(added)} @@\n{body}"


def test_the_sailfin_and_cachyos_shapes_are_rejected():
    cases = [
        ("Containerfile.opensuse", "    retry_zypper --non-interactive addrepo -fG \\"),
        ("Containerfile.opensuse", "    zypper addrepo --no-gpgcheck https://x/ y"),
        ("Containerfile.opensuse", "    zypper --gpg-auto-import-keys refresh && \\"),
        ("build_scripts/overlay/cachyos.sh", "sed -i 's/SigLevel *=.*/SigLevel = Never/' \"$c\""),
        ("build_scripts/overlay/x.sh", "echo 'SigLevel = Optional TrustAll' >> /etc/pacman.conf"),
        ("build_scripts/x.sh", "echo gpgcheck=0"),
        ("build_scripts/x.sh", "dnf install --nogpgcheck foo"),
        ("build_scripts/x.sh", "rpm -ivh --nosignature a.rpm"),
    ]
    for path, line in cases:
        assert MODULE.unsigned_source_errors(diff(path, line)), (path, line)


def test_signed_repositories_and_other_files_pass():
    assert MODULE.unsigned_source_errors(diff(
        "Containerfile.opensuse", "zypper --non-interactive addrepo -f https://x/ y")) == []
    assert MODULE.unsigned_source_errors(diff("docs/x.md", "use SigLevel = Never")) == []
    assert MODULE.unsigned_source_errors(diff("build_scripts/x.sh", "# never SigLevel = Never")) == []


def test_an_explicit_exemption_with_a_reason_is_allowed():
    line = "rpm -ivh --nosignature /mnt/k.rpm  # package-source-exempt: digest-pinned file:// mount"
    assert MODULE.unsigned_source_errors(diff("build_scripts/x.sh", line)) == []


def test_the_error_names_file_and_line():
    errors = MODULE.unsigned_source_errors(diff("build_scripts/x.sh", "ok", "echo gpgcheck=0"))
    assert errors and errors[0].startswith("build_scripts/x.sh:11:")
