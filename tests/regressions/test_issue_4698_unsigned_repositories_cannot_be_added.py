"""Issue #4698: the package-source gate must see repositories added in scripts.

PACKAGE-SOURCING.md says an https repository must stay signed, but the gate
read only manifests and tunaos.toml. sailfin (`zypper addrepo -fG`) and the
CachyOS overlay (`SigLevel = Never`) turned signature checks off in places
the gate never looked. A change that ADDS such a line must now fail, and
Containerfile.opensuse and build_scripts/overlay/cachyos.sh must import
committed keys and verify signatures instead of disabling checks.

Falsification: behavioural and structural. On the unfixed tree
`unsigned_source_errors` and `unsigned_script_file_errors` reject
`Containerfile.opensuse` (`addrepo -fG`, `--gpg-auto-import-keys`) and
`build_scripts/overlay/cachyos.sh` (`SigLevel = Never`), and reverting
either site fix or removing a key from `config/package-keys/` fails the
tree-scan and site assertions below.
"""

import hashlib
import importlib.util
import shutil
import subprocess
from pathlib import Path

import pytest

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
        ("Containerfile.opensuse", "    zypper ar -fG https://x/ y"),
        ("Containerfile.opensuse", "    zypper modifyrepo -G virtualization-containers"),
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


def test_an_exemption_without_a_reason_is_rejected():
    line = "rpm -ivh --nosignature /mnt/k.rpm  # package-source-exempt:"
    assert MODULE.unsigned_source_errors(diff("build_scripts/x.sh", line))


def test_the_error_names_file_and_line():
    errors = MODULE.unsigned_source_errors(diff("build_scripts/x.sh", "ok", "echo gpgcheck=0"))
    assert errors and errors[0].startswith("build_scripts/x.sh:11:")


def test_containerfiles_and_build_scripts_outside_inventory_have_no_unsigned_switches():
    script_files = sorted(ROOT.glob("Containerfile*")) + sorted((ROOT / "build_scripts").rglob("*"))
    errors = MODULE.unsigned_script_file_errors(
        script_files, root=ROOT, exempt_paths=MODULE.EXEMPT_SCRIPT_INVENTORY
    )
    assert errors == [], "\n".join(errors)


def test_sailfin_imports_committed_obs_and_packman_keys_without_disabling_checks():
    text = (ROOT / "Containerfile.opensuse").read_text(encoding="utf-8")
    assert "COPY config/package-keys /config/package-keys" in text
    assert "rpm --import /run/context/config/package-keys/opensuse-virtualization-containers.asc" in text
    assert "rpm --import /run/context/config/package-keys/packman.asc" in text
    assert text.index("rpm --import /run/context/config/package-keys/opensuse-virtualization-containers.asc") < text.index(
        "addrepo -f"
    )
    assert text.index("rpm --import /run/context/config/package-keys/packman.asc") < text.index(
        "addrepo --check --refresh --priority 90 --name packman-essentials"
    )
    assert MODULE.unsigned_script_file_errors([ROOT / "Containerfile.opensuse"], root=ROOT) == []


def test_cachyos_overlay_verifies_bootstrap_packages_with_committed_key():
    text = (ROOT / "build_scripts" / "overlay" / "cachyos.sh").read_text(encoding="utf-8")
    overlay = (ROOT / "Containerfile.overlay").read_text(encoding="utf-8")
    assert "COPY config/package-keys /config/package-keys" in overlay
    assert MODULE.unsigned_script_file_errors(
        [ROOT / "build_scripts" / "overlay" / "cachyos.sh"], root=ROOT
    ) == []
    assert "pacman-key --add" in text
    assert "/run/context/config/package-keys/cachyos.asc" in text
    assert "pacman-key --lsign-key" in text
    assert "882DCFE48E2051D48E2562ABF3B607488DB35A47" in text
    assert "|| true" not in "\n".join(
        line for line in text.splitlines() if "pacman-key --add" in line or "pacman-key --lsign-key" in line
    )
    assert "sha256sum -c" in text
    assert "pacman-key --verify" in text
    assert text.index("sha256sum -c") < text.index("pacman -U")
    assert text.index("pacman-key --verify") < text.index("pacman -U")


@pytest.mark.parametrize(
    ("filename", "expected_sha256", "expected_fpr"),
    [
        (
            "opensuse-virtualization-containers.asc",
            "391771f2f708b53ec9fd458f60ffab5ceec4dc142a5fb556d413cecf95e712db",
            "55A0B34D49501BB7CA474F5AA193FBB572174FC2",
        ),
        (
            "packman.asc",
            "9ad00d51db9644a12945ce780f5e013eaa1d72d5d212b040d296925b9aec50c7",
            "F8875B880D518B6B8C530D1345A1D0671ABD1AFB",
        ),
        (
            "cachyos.asc",
            "5a6d85ea666bca391d85827ff5e2016406c77e7b6e055690dbd76c2bac089a8c",
            "882DCFE48E2051D48E2562ABF3B607488DB35A47",
        ),
    ],
)
def test_committed_package_keys_match_pinned_digests_and_fingerprints(filename, expected_sha256, expected_fpr):
    key_path = ROOT / "config" / "package-keys" / filename
    assert key_path.is_file(), f"missing key file: {key_path}"
    digest = hashlib.sha256(key_path.read_bytes()).hexdigest()
    assert digest == expected_sha256
    gpg = shutil.which("gpg")
    if gpg:
        proc = subprocess.run(
            [gpg, "--show-keys", "--with-colons", str(key_path)],
            check=True,
            capture_output=True,
            text=True,
        )
        fingerprints = [
            line.split(":")[9]
            for line in proc.stdout.splitlines()
            if line.startswith("fpr:")
        ]
        assert expected_fpr in fingerprints
