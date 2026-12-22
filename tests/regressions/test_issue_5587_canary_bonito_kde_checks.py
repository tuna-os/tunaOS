"""tunaOS#5587: canary bonito:kde failed build-dep lookup, user unit verify, and PR evidence upload.

Three shared defects surfaced on canary bonito:kde (and other PR canary cells,
runs 150876188622, 151015341066, 151015341096):
1. build_scripts/desktop/kcm-ublue.sh named `gcc-g++` and unprefixed `kf6-*`
   headers (`kf6-config-devel`, `kf6-i18n-devel`, ...), which match no package
   in Fedora or EPEL10 (`gcc-c++`, `kf6-kconfig-devel`, `kf6-ki18n-devel`).
2. build_scripts/checks/verify-desktop-experience.sh ran `systemd-analyze
   verify --user` without XDG_RUNTIME_DIR (failing before reading units with
   `Failed to lookup RuntimeDirectory path: No such device or address`) and
   without `--man=no` / `--recursive-errors=no` gating.
3. .github/workflows/reusable-build-image.yml ran `Upload PR verification
   evidence` unconditionally with `if: always()`, emitting `No files were found
   with the provided path: verify-out/serial.log` whenever the build failed
   before boot-verify or when a flavor skipped the PR boot gate.

Falsification: behavioural — running the extracted systemd-analyze block from
verify-desktop-experience.sh with a stub `systemd-analyze` that rejects missing
XDG_RUNTIME_DIR, missing `--man=no`, or `--recursive-errors=yes` on the gate
fails on the unfixed script; running `kcm-ublue.sh`'s `BUILD_DEPS` array check
fails when `gcc-g++` or unprefixed `kf6-*` names are restored; running the
evidence-ownership check from reusable-build-image.yml and asserting the step
gate on `pr_boot_verify.outcome` and `has_files` fails if the `if:` guard is
reverted.
"""

from __future__ import annotations

import getpass
import os
import re
import subprocess
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
KCM_SCRIPT = ROOT / "build_scripts" / "desktop" / "kcm-ublue.sh"
VERIFY_SCRIPT = ROOT / "build_scripts" / "checks" / "verify-desktop-experience.sh"
REUSABLE_WORKFLOW = ROOT / ".github" / "workflows" / "reusable-build-image.yml"


def _extract_systemd_verify_block() -> str:
    text = VERIFY_SCRIPT.read_text(encoding="utf-8")
    m = re.search(
        r"(\tif command -v systemd-analyze >/dev/null 2>&1; then\n.*?\n\tfi)",
        text,
        re.S,
    )
    assert m, "could not locate systemd-analyze verify block in verify-desktop-experience.sh"
    return m.group(1)


def test_kcm_ublue_build_deps_use_fedora_and_epel_package_names():
    out = subprocess.run(
        [
            "bash",
            "-c",
            f'eval "$(sed -n "/^BUILD_DEPS=(/,/^)/p" "{KCM_SCRIPT}")"; printf "%s\\n" "${{BUILD_DEPS[@]}}"',
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()

    assert "gcc-c++" in out
    assert "gcc-g++" not in out

    kf6_pkgs = [p for p in out if p.startswith("kf6-")]
    assert kf6_pkgs, "expected kf6-*-devel packages in BUILD_DEPS"
    bad_kf6 = [p for p in kf6_pkgs if not p.startswith("kf6-k")]
    assert not bad_kf6, f"KF6 packages on Fedora/EPEL10 require kf6-k* prefix, got: {bad_kf6}"


def test_kcm_ublue_cleanup_keeps_packages_the_image_already_had(tmp_path):
    """The base image's gcc-c++ and git survive; the headers this build added go."""
    text = KCM_SCRIPT.read_text(encoding="utf-8")
    block = text[text.index("BUILD_DEPS=(") : text.index("# ---- Bazaar:")]
    log = tmp_path / "removed"
    stubs = f"""
KCM_UBLUE_REF=ref
rpm() {{ [[ "$2" == gcc-c++ || "$2" == git ]]; }}
dnf() {{
  case "$*" in
    *repoquery*) echo "${{!#}}" ;;
    "-y remove"*) shift 2; printf '%s\\n' "$@" >"{log}" ;;
  esac
}}
dnf_retry() {{ :; }}
curl() {{ :; }}
tar() {{ :; }}
cmake() {{ :; }}
"""
    res = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", stubs + block], capture_output=True, text=True, check=False
    )
    assert res.returncode == 0, res.stderr
    removed = log.read_text(encoding="utf-8").split()
    assert "kf6-kconfig-devel" in removed and "cmake" in removed
    assert not {"gcc-c++", "git"} & set(removed)


def test_verify_desktop_experience_supplies_xdg_runtime_dir_and_man_no():
    block = _extract_systemd_verify_block()
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        bin_dir = tmp / "bin"
        bin_dir.mkdir()
        log_file = tmp / "calls.log"
        stub = bin_dir / "systemd-analyze"
        stub.write_text(
            f"""#!/usr/bin/env bash
set -euo pipefail
echo "ARGS=$* XDG_RUNTIME_DIR=${{XDG_RUNTIME_DIR:-}}" >> "{log_file}"
has_user=0
has_man_no=0
has_rec_no=0
for a in "$@"; do
  case "$a" in
    --user) has_user=1 ;;
    --man=no) has_man_no=1 ;;
    --recursive-errors=no) has_rec_no=1 ;;
  esac
done
if ((has_man_no == 0)); then
  echo "graphical.target: Can't show systemd.special(7): Protocol error" >&2
  exit 1
fi
if ((has_user == 1)) && [[ -z "${{XDG_RUNTIME_DIR:-}}" || ! -d "${{XDG_RUNTIME_DIR:-}}" ]]; then
  echo "Failed to lookup RuntimeDirectory path: No such device or address" >&2
  exit 1
fi
if ((has_rec_no == 0)); then
  echo "upstream.service: Unknown key 'ExecCondition'" >&2
  exit 1
fi
exit 0
""",
            encoding="utf-8",
        )
        stub.chmod(0o755)

        env = {k: v for k, v in os.environ.items() if k != "XDG_RUNTIME_DIR"}
        env["PATH"] = f"{bin_dir}:{env.get('PATH', '')}"
        res = subprocess.run(
            ["bash", "-euo", "pipefail", "-c", f"desktop=kde\n{block}"],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 0, res.stderr + res.stdout
        assert "::warning::" not in res.stdout
        calls = log_file.read_text(encoding="utf-8").splitlines()
        user_calls = [c for c in calls if "--user" in c]
        assert user_calls, f"expected --user call, got: {calls}"
        # Temporary runtime dir created by the script must not leak after it finishes.
        for line in user_calls:
            xdg = line.split("XDG_RUNTIME_DIR=", 1)[1]
            assert xdg, line
            assert not Path(xdg).exists(), f"temp XDG_RUNTIME_DIR {xdg} was not cleaned up"

        # Verify SYSTEMD_VERIFY_FATAL=1 still fails loudly on a real unit error.
        stub.write_text(
            "#!/usr/bin/env bash\necho 'broken.service: Failed' >&2\nexit 1\n",
            encoding="utf-8",
        )
        stub.chmod(0o755)
        fatal_res = subprocess.run(
            ["bash", "-euo", "pipefail", "-c", f"desktop=kde SYSTEMD_VERIFY_FATAL=1\n{block}"],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert fatal_res.returncode == 1
        assert "SYSTEMD_VERIFY_FATAL=1" in fatal_res.stderr


def test_pr_evidence_upload_is_gated_on_boot_step_and_existing_files():
    wf = yaml.safe_load(REUSABLE_WORKFLOW.read_text(encoding="utf-8"))
    steps = {s["name"]: s for s in wf["jobs"]["build_push"]["steps"] if "name" in s}

    boot = steps["Boot-verify image (PR gate)"]
    norm = steps["Normalize PR verification evidence ownership"]
    upload = steps["Upload PR verification evidence"]

    boot_id = boot.get("id")
    norm_id = norm.get("id")
    assert boot_id, "Boot-verify image (PR gate) must define an id"
    assert norm_id, "Normalize PR verification evidence ownership must define an id"

    for step in (norm, upload):
        cond = str(step.get("if", ""))
        assert f"steps.{boot_id}.outcome" in cond, f"{step['name']} must check {boot_id}.outcome"
    assert f"steps.{norm_id}.outputs.has_files == 'true'" in str(upload.get("if", ""))

    # Drive the real Normalize script to verify has_files is false when empty
    # and true when serial.log or diagnostics files exist.
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        gh_out = tmp / "github_output"
        script = norm["run"]
        wrapped = (
            "sudo() { \"$@\"; }\n"
            f"{script}"
        )
        run_env = {**os.environ, "GITHUB_OUTPUT": str(gh_out), "USER": os.environ.get("USER") or getpass.getuser()}

        # Case 1: verify-out missing -> has_files=false
        subprocess.run(
            ["bash", "-euo", "pipefail", "-c", wrapped],
            cwd=tmp,
            env=run_env,
            check=True,
        )
        assert gh_out.read_text(encoding="utf-8").strip().endswith("has_files=false")

        # Case 2: empty verify-out/corral/diagnostics directory -> has_files=false
        (tmp / "verify-out/corral/diagnostics").mkdir(parents=True)
        gh_out.write_text("", encoding="utf-8")
        subprocess.run(
            ["bash", "-euo", "pipefail", "-c", wrapped],
            cwd=tmp,
            env=run_env,
            check=True,
        )
        assert gh_out.read_text(encoding="utf-8").strip().endswith("has_files=false")

        # Case 3: verify-out/serial.log present -> has_files=true
        (tmp / "verify-out/serial.log").write_text("ok\n", encoding="utf-8")
        gh_out.write_text("", encoding="utf-8")
        subprocess.run(
            ["bash", "-euo", "pipefail", "-c", wrapped],
            cwd=tmp,
            env=run_env,
            check=True,
        )
        assert gh_out.read_text(encoding="utf-8").strip().endswith("has_files=true")
