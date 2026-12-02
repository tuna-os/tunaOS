"""tunaOS#5325: a failed KDE group transaction must not ship an image without plasmashell.

Build Wahoo run 46876505745 failed wahoo:kde on amd64 and arm64 with
`missing required command: plasmashell`. The ELN profile installed the shell
only through the `kde-desktop` group. That group pulls PackageKit, which needs
libdnf5-plugin-appstream at the repository's libdnf5 build (5.4.8.0-2.eln160),
while eln-bootc@sha256:65c0502a had libdnf5 5.4.8.0-2.eln159. The group
transaction failed to resolve, install-desktop.sh logged a warning, and the
strict `required` install succeeded without plasma-workspace.

The test runs the group and package block of install-desktop.sh against the
manifest that scripts/lib/tunaos_packages.py projects from tunaos.toml. A fake
dnf models the measured skew: a group transaction that does not exclude
PackageKit fails. A second fake dnf has no plasma-workspace at all.

Falsification: behavioural. Remove the ELN `group_exclude` from tunaos.toml and
test_eln_group_resolves_despite_the_libdnf5_skew fails. Remove
plasma-workspace from the ELN or Fedora `required` list and
test_a_failed_group_still_requests_the_shell fails, and
test_a_repo_without_the_shell_fails_the_build exits 0.
"""

from __future__ import annotations

import json
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "build_scripts" / "desktop" / "install-desktop.sh"
sys.path.insert(0, str(ROOT / "scripts"))
from lib import tunaos_config, tunaos_packages  # noqa: E402

# The rpm that owns /usr/bin/plasmashell in Fedora and ELN
# (`dnf repoquery --whatprovides /usr/bin/plasmashell` in eln-bootc).
SHELL_RPM = "plasma-workspace"

FAKE_YQ = r"""#!/usr/bin/env python3
import json, re, sys
args = [a for a in sys.argv[1:] if a != "-r"]
expr, path = args[0], args[1]
doc = json.load(open(path))
m = re.fullmatch(r'\.packages\.(\w+)\.group_options // ""', expr)
if m:
    print(doc["packages"][m.group(1)].get("group_options") or "")
    sys.exit(0)
m = re.fullmatch(r"\.packages\.(\w+)\.(\w+)\[\]", expr)
if m:
    for item in doc["packages"][m.group(1)].get(m.group(2)) or []:
        print(item)
    sys.exit(0)
sys.exit(1)
"""

# dnf5 as measured in eln-bootc@sha256:65c0502a on 2026-12-02. `group install`
# fails unless PackageKit is excluded; a package named in UNAVAILABLE is absent.
FAKE_DNF = r"""#!/usr/bin/env bash
log="${FAKE_DNF_LOG:?}"
[[ "$1" == "--version" ]] && { echo "dnf5 version 5.4.8.0"; exit 0; }
args=("$@")
excluded=" "
for ((i = 0; i < ${#args[@]}; i++)); do
	[[ "${args[i]}" == "-x" ]] && excluded+="${args[i + 1]} "
done
if [[ "$1" == "group" ]]; then
	if [[ "$excluded" != *" PackageKit "* ]]; then
		echo "Problem: package libdnf5-plugin-appstream-5.4.8.0-2.eln160 requires libdnf5 = 5.4.8.0-2.eln160" >&2
		exit 1
	fi
	echo "group plasma-workspace plasma-desktop" >>"$log"
	exit 0
fi
pkgs=()
for ((i = 0; i < ${#args[@]}; i++)); do
	case "${args[i]}" in
	-x) ((i++)) ;;
	-*|install) ;;
	*) pkgs+=("${args[i]}") ;;
	esac
done
for p in "${pkgs[@]}"; do
	if [[ " ${FAKE_DNF_UNAVAILABLE:-} " == *" $p "* ]]; then
		echo "No match for argument: $p" >&2
		exit 1
	fi
done
echo "install ${pkgs[*]}" >>"$log"
"""


def _profile() -> dict:
    document = tunaos_config.load()
    return tunaos_packages.legacy_profiles(
        {k: document[k] for k in ("package_groups", "desktops")}
    )["kde"]


def _block() -> str:
    src = SCRIPT.read_text()
    start = src.index("\t# Install groups\n")
    end = src.index("\t# COPR packages", start)
    return src[start:end]


def _run(tmp_path: Path, os_family: str, unavailable: str = ""):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name, body in (("yq", FAKE_YQ), ("dnf", FAKE_DNF)):
        exe = bindir / name
        exe.write_text(body)
        exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    manifest = tmp_path / "kde.json"
    manifest.write_text(json.dumps(_profile()))
    log = tmp_path / "dnf.log"
    log.touch()
    harness = tmp_path / "harness.sh"
    harness.write_text(
        "#!/usr/bin/env bash\nset -euo pipefail\n"
        f'export PATH="{bindir}:$PATH" FAKE_DNF_LOG="{log}" FAKE_DNF_UNAVAILABLE="{unavailable}"\n'
        f'YQ="{bindir / "yq"}"\n_TD_OS={os_family}\n_TD_DESKTOP=kde\n'
        f'_TD_MANIFEST="{manifest}"\nIS_HUMMINGBIRD=false\n'
        '_yq_array() { local n="$1"; shift; readarray -t "$n" < <($YQ "$@" 2>/dev/null || true); }\n'
        'dnf_retry() { dnf "$@"; }\n'
        + _block()
    )
    proc = subprocess.run(["bash", str(harness)], capture_output=True, text=True)
    lines = log.read_text().splitlines()
    return proc, lines


def test_eln_group_resolves_despite_the_libdnf5_skew(tmp_path):
    proc, lines = _run(tmp_path, "eln")
    assert proc.returncode == 0, proc.stderr
    assert "dnf group install failed" not in proc.stderr, proc.stderr
    assert any(line.startswith("group ") for line in lines), lines


@pytest.mark.parametrize("os_family", ["eln", "fedora"])
def test_a_failed_group_still_requests_the_shell(tmp_path, os_family):
    """Whatever breaks the group transaction, the strict install names the shell."""
    profile = _profile()
    section = profile["packages"][os_family]
    assert SHELL_RPM in section["packages"], (
        f"kde {os_family}: {SHELL_RPM} is installed only through a group whose "
        "failure is a warning"
    )
    excluded = set(section.get("exclude", [])) | set(section.get("group_exclude", []))
    assert SHELL_RPM not in excluded


def test_a_repo_without_the_shell_fails_the_build(tmp_path):
    proc, lines = _run(tmp_path, "eln", unavailable=SHELL_RPM)
    assert proc.returncode != 0, "the install continued without plasma-workspace"
    assert f"No match for argument: {SHELL_RPM}" in proc.stderr
