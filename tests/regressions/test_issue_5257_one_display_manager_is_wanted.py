"""tunaOS#5257: install-desktop.sh must not wire a second display manager.

The installed bonito:xfce started gdm.service and lightdm.service at 6.6 s;
lightdm exited with status 1 at 60.6 s and the desktop-status stage failed
(image-installer run 46703632252). Build job 141910005064 (run 46431703143,
rev 97bb797) shows why: the Fedora XFCE profile fell back to the profile-wide
display_manager = "gdm", `systemctl enable gdm.service` failed because
display-manager.service already pointed at lightdm, and the DM block then ran
`ln -sf .../gdm.service .../graphical.target.wants/gdm.service` anyway. The
published ghcr.io/tuna-os/bonito:xfce (version 97bb797) carries that link.
#5169 disabled gdm in 40-services.sh, but that runs in base-no-de, before the
xfce stage installs gdm; install-desktop.sh is the last writer.

The test runs the shipped display-manager block of install-desktop.sh, as the
last writer of graphical.target.wants, against a scratch unit tree and the
manifest that scripts/lib/tunaos_packages.py projects from tunaos.toml.

Falsification: behavioural. test_a_manifest_dm_that_is_not_the_alias_fails
feeds the pre-fix manifest shape (no Fedora display_manager, so gdm) to the
real block; remove the tunaos_dm_alias_holder guard from install-desktop.sh
and the block exits 0 with gdm.service in graphical.target.wants (test fails).
Put gdm back as the Fedora XFCE display manager in tunaos.toml and
test_bonito_xfce_wants_only_lightdm fails.
"""

from __future__ import annotations

import copy
import json
import stat
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "build_scripts" / "desktop" / "install-desktop.sh"
POLICY = ROOT / "build_scripts" / "lib" / "service-policy.sh"
sys.path.insert(0, str(ROOT / "scripts"))
from lib import tunaos_config, tunaos_packages  # noqa: E402

# Enough of yq for the two lookups the DM block makes.
FAKE_YQ = r"""#!/usr/bin/env python3
import json, re, sys
expr, path = sys.argv[2], sys.argv[3]
doc = json.load(open(path))
m = re.fullmatch(r"\.packages\.(\w+) \| type", expr)
if m:
    v = doc.get("packages", {}).get(m.group(1))
    print("!!map" if isinstance(v, dict) else "!!seq" if isinstance(v, list) else "!!null")
    sys.exit(0)
m = re.fullmatch(r'\.packages\.(\w+)\.display_manager // ""', expr)
if m:
    print(doc["packages"][m.group(1)].get("display_manager") or "")
    sys.exit(0)
if expr == '.display_manager // ""':
    print(doc.get("display_manager") or "")
    sys.exit(0)
sys.exit(1)
"""

# systemctl as it behaved in build job 141910005064: enable cannot replace an
# alias that already points at another unit.
FAKE_SYSTEMCTL = r"""systemctl() {
	case "$1" in
	list-unit-files) [[ -f "${_TD_DM_ROOT}/usr/lib/systemd/system/$2" ]] ;;
	enable)
		local alias="${_TD_DM_ROOT}/etc/systemd/system/display-manager.service"
		if [[ -L "$alias" && "$(basename "$(readlink "$alias")")" != "$2" ]]; then
			echo "Failed to enable unit: File '/etc/systemd/system/display-manager.service' already exists" >&2
			return 1
		fi
		ln -sf "/usr/lib/systemd/system/$2" "$alias"
		;;
	*) return 0 ;;
	esac
}
"""


def _profile(name: str) -> dict:
    document = tunaos_config.load()
    return tunaos_packages.legacy_profiles(
        {k: document[k] for k in ("package_groups", "desktops")}
    )[name]


def _dm_block() -> str:
    src = SCRIPT.read_text()
    start = src.index("# ── Display manager (all OSes)")
    end = src.index("# ── Every language", start)
    return src[start:end]


def _run(tmp_path: Path, manifest: dict, os_family: str, units: list[str], alias: str | None,
         links: dict | None = None):
    root = tmp_path / "root"
    lib = root / "usr/lib/systemd/system"
    etc = root / "etc/systemd/system"
    lib.mkdir(parents=True)
    etc.mkdir(parents=True)
    for unit in units:
        (lib / unit).write_text("[Unit]\n")
    for link, unit in (links or {}).items():
        (lib / link).symlink_to(unit)
    if alias:
        (etc / "display-manager.service").symlink_to(f"/usr/lib/systemd/system/{alias}")
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    yq = tmp_path / "yq"
    yq.write_text(FAKE_YQ)
    yq.chmod(yq.stat().st_mode | stat.S_IEXEC)
    body = (_dm_block()
            .replace("/etc/systemd/system", f"{root}/etc/systemd/system")
            .replace("/usr/lib/systemd/system", f"{root}/usr/lib/systemd/system"))
    harness = tmp_path / "harness.sh"
    harness.write_text(
        "#!/usr/bin/env bash\nset -euo pipefail\n"
        f'export _TD_DM_ROOT="{root}"\nsource "{POLICY}"\n{FAKE_SYSTEMCTL}\n'
        f'YQ="{yq}"\n_TD_OS={os_family}\n_TD_MANIFEST="{tmp_path / "manifest.json"}"\n'
        + body
    )
    proc = subprocess.run(["bash", str(harness)], capture_output=True, text=True)
    wants = etc / "graphical.target.wants"
    linked = sorted(p.name for p in wants.iterdir()) if wants.is_dir() else []
    return proc, linked, etc / "display-manager.service"


def test_bonito_xfce_wants_only_lightdm(tmp_path):
    """The published bonito:xfce has gdm and lightdm installed and the alias
    at lightdm (podman run of version 97bb797)."""
    proc, linked, _ = _run(tmp_path, _profile("xfce"), "fedora",
                           ["gdm.service", "lightdm.service"], "lightdm.service")
    assert proc.returncode == 0, proc.stderr
    assert linked == ["lightdm.service"]


def test_a_manifest_dm_that_is_not_the_alias_fails(tmp_path):
    manifest = copy.deepcopy(_profile("xfce"))
    manifest["display_manager"] = "gdm"
    manifest["packages"]["fedora"].pop("display_manager", None)
    proc, linked, alias = _run(tmp_path, manifest, "fedora",
                               ["gdm.service", "lightdm.service"], "lightdm.service")
    assert proc.returncode != 0, "a second display manager was wired without an error"
    assert "gdm.service" not in linked
    assert Path(alias.readlink()).name == "lightdm.service"


def test_el10_xfce_keeps_greetd(tmp_path):
    """yellowfin/albacore/skipjack xfce: greetd + xfwl4, alias at greetd
    (build jobs 141444026196, 141840389422, 142293266999)."""
    proc, linked, _ = _run(tmp_path, _profile("xfce"), "el10",
                           ["greetd.service"], "greetd.service")
    assert proc.returncode == 0, proc.stderr
    assert linked == ["greetd.service"]


def test_opensuse_legacy_alias_is_still_claimed(tmp_path):
    """display-manager-legacy.service is a sysconfig shim, not a display
    manager: the block still takes the alias over (sailfin)."""
    manifest = {"display_manager": "gdm", "packages": {"zypper": ["gdm"]}}
    proc, linked, alias = _run(tmp_path, manifest, "zypper",
                               ["gdm.service", "display-manager-legacy.service"],
                               "display-manager-legacy.service")
    assert proc.returncode == 0, proc.stderr
    assert linked == ["gdm.service"]
    assert Path(alias.readlink()).name == "gdm.service"


def test_no_alias_yet_is_not_a_conflict(tmp_path):
    proc, linked, alias = _run(tmp_path, _profile("xfce"), "fedora",
                               ["lightdm.service"], None)
    assert proc.returncode == 0, proc.stderr
    assert linked == ["lightdm.service"]
    assert Path(alias.readlink()).name == "lightdm.service"


def test_debian_gdm_is_gdm3_under_another_name(tmp_path):
    """Debian and Ubuntu: the gdm3 package ships gdm.service and
    gdm3.service -> gdm.service (dpkg -c gdm3, trixie), and the alias points
    at gdm3.service. One display manager, so the build goes on
    (grouper:tuna, flounder:tuna, gurnard:tuna, stingray:tuna PR builds after
    #5263 failed with "already points at gdm3.service")."""
    manifest = {"display_manager": "gdm", "packages": {"apt": ["gdm3"]}}
    proc, linked, alias = _run(tmp_path, manifest, "debian",
                               ["gdm.service"], "gdm3.service",
                               links={"gdm3.service": "gdm.service"})
    assert proc.returncode == 0, proc.stderr
    assert "already points at" not in proc.stderr
