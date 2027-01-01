"""tunaOS#6085: variants shipped the 30 to 40 day old packages of their base.

The pins of skipjack, grouper and stingray were the newest image of their tag,
so no pin update could help, and their builds only installed packages.

Falsification: the Containerfile tests are structural: move or drop the
upgrade, let it fail silently, or drop the weekly cache key, and one fails. The
rest is behavioural: the skipjack block runs against stub dnf and rpm, the
cache key is evaluated from the build engine's own lines, and the report is
made from a fake registry's answers.
"""

from __future__ import annotations

import importlib.util
import os
import re
import subprocess
import tomllib
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("base_image_age", ROOT / "scripts/check-base-image-age.py")
age = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(age)
PIN = "3.10-2.el10"
APT_UPGRADE = re.compile(r"apt-get upgrade\b[^;&|\n]*")


def base_stage(containerfile: str) -> str:
    """The base-no-de stage as instructions, without comments."""
    text = (ROOT / containerfile).read_text(encoding="utf-8")
    stage = re.split(r"(?m)^FROM ", text.split(" AS base-no-de\n", 1)[1], maxsplit=1)[0]
    return re.sub(r"(?m)^\s*#.*\n", "", stage)


def test_ubuntu_upgrades_after_the_sources_and_before_the_toolchain():
    stage = base_stage("Containerfile.ubuntu")
    (upgrade,) = APT_UPGRADE.finditer(stage)
    assert "-y" in upgrade[0].split() and "--with-new-pkgs" in upgrade[0].split()
    assert "DEBIAN_FRONTEND=noninteractive" in stage[:upgrade.start()]
    sources = stage.index("main restricted universe multiverse")
    assert stage.index("LC_MESSAGES") < sources < stage.index("apt-get update") < upgrade.start()
    assert upgrade.end() < stage.index("COPY --from=bootc-builder /output /")


def test_a_failed_ubuntu_upgrade_fails_the_build():
    stage = base_stage("Containerfile.ubuntu")
    (run,) = [text for text in re.split(r"(?m)^(?=[A-Z]+ )", stage) if APT_UPGRADE.search(text)]
    assert run.startswith("RUN set -e")
    assert "||" not in run


@pytest.mark.parametrize("containerfile,upgrade", [
    ("Containerfile.ubuntu", "apt-get upgrade"),
    ("Containerfile.el10", "/build_scripts/10-base-packages.sh"),
])
def test_the_week_is_part_of_the_cache_key_of_the_upgrade(containerfile, upgrade):
    stage = base_stage(containerfile)
    assert (stage.index("ARG PACKAGE_REFRESH_WEEK") < stage.index("${PACKAGE_REFRESH_WEEK}")
            < stage.index(upgrade))


@pytest.mark.parametrize("day,week", [("2026-12-24", "2026-52"), ("2027-01-01", "2026-53"), ("2027-01-04", "2027-01")])
def test_the_build_engine_passes_the_iso_week(tmp_path, day, week):
    engine = (ROOT / "scripts/build-image-inner.sh").read_text(encoding="utf-8")
    (line,) = [line for line in engine.splitlines() if "PACKAGE_REFRESH_WEEK=" in line]
    real = subprocess.check_output(["bash", "-c", "type -P date"], text=True).strip()
    fake = tmp_path / "date"
    fake.write_text(f'#!/bin/bash\nexec {real} -d "{day} 12:00 UTC" "$@"\n')
    fake.chmod(0o755)
    result = subprocess.run(["bash", "-euc", f'BUILD_ARGS=()\n{line}\nprintf "%s\\n" "${{BUILD_ARGS[@]}}"'],
                            env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"},
                            text=True, capture_output=True, check=True)
    assert result.stdout.splitlines() == ["--build-arg", f"PACKAGE_REFRESH_WEEK={week}"]


# The pinned base's compose edits that the upgrade of 2026-12-24 undid:
# path: (the package, the base's content, the newer package's content). None means no file.
SUBS = "etc/selinux/targeted/contexts/files/file_contexts.subs_dist"
COMPOSE_EDITS = {
    SUBS: ("setup", "/var/run /run\n/home /var/home\n", "/var/run /run\n/new /usr\n"),
    "usr/lib/kernel/install.conf": ("systemd-udev", "layout=ostree\n", "#layout=bls\n"),
    "usr/lib/tmpfiles.d/provision.conf": ("systemd", "d /var/roothome/.ssh\n", "d /root/.ssh\n"),
    "usr/lib/tmpfiles.d/home.conf": ("systemd", None, "q /home\n"),
    "usr/lib/systemd/user/removed.timer": ("systemd", None, "[Timer]\n"),
}
# The installed packages. The repositories have a newer build of each one.
PACKAGES = ["kernel-core", "systemd", "grub2-common", "grub2-efi-x64", "grub2-tools",
            "shim-x64", "selinux-policy", "selinux-policy-targeted", "container-selinux"]
# A link that the compose removed, and the upgrade makes again.
WANTS = "usr/lib/systemd/system/multi-user.target.wants/grub-boot-indeterminate.service"
# Edited by the compose, and changed again by a scriptlet of the upgrade.
PASSWD = "etc/passwd"
# A directory whose mode the compose changed.
DIRECTORY = "usr/share/empty"
# Only the mode differs here. The upgrade's new content must stay.
TOOL = "usr/bin/newuidmap"
# The compose regenerates these. An old one must not go over a new module.
PYC = "usr/lib64/python3.12/__pycache__/ast.cpython-312.pyc"


def compose_root(tmp_path):
    """A root with the compose edits, and the package's content of each file."""
    root, packaged, upgraded = (tmp_path / name for name in ("root", "packaged", "upgraded"))
    contents = {**COMPOSE_EDITS, PASSWD: ("setup", "root:x\nbase:x\n", None)}  # rpm keeps it: noreplace
    for name, (_package, base, new) in contents.items():
        for tree, text in ((root, base), (packaged, "old package\n"), (upgraded, new)):
            if text is not None:
                (tree / name).parent.mkdir(parents=True, exist_ok=True)
                (tree / name).write_text(text)
    link = upgraded / WANTS
    link.parent.mkdir(parents=True)
    link.symlink_to("../grub-boot-indeterminate.service")
    (packaged / WANTS).parent.mkdir(parents=True)
    (packaged / WANTS).symlink_to("../grub-boot-indeterminate.service")
    for tree, mode in ((root, 0o755), (packaged, 0o555), (upgraded, 0o555)):
        (tree / DIRECTORY).mkdir(parents=True)
        (tree / DIRECTORY).chmod(mode)
    for tree, text in ((root, "compose\n"), (packaged, "old package\n"), (upgraded, "new\n")):
        (tree / PYC).parent.mkdir(parents=True)
        (tree / PYC).write_text(text)
    for tree, text, mode in ((root, "tool\n", 0o700), (packaged, "tool\n", 0o755),
                             (upgraded, "new tool\n", 0o755)):
        (tree / TOOL).parent.mkdir(parents=True, exist_ok=True)
        (tree / TOOL).write_text(text)
        (tree / TOOL).chmod(mode)
    files = root / "etc/selinux/targeted/contexts/files"
    (files / "file_contexts.homedirs").write_text(
        "/var/home/[^/]+/.+ unconfined_u:object_r:user_home_t:s0\n")
    (root / "etc/default").mkdir()
    (root / "etc/default/useradd").write_text("HOME=/var/home\n")


KERNEL_STEP = "update-kernel-and-boot-files.sh"


def run_ceiling_and_upgrade(tmp_path, image, moves="", status=0, kernel_status=0):
    """Run the real blocks. `moves` names a package that the upgrade changes
    although it is locked. The kernel step has its own tests (tunaOS#6068): here
    it notes whether the compose edits are still undone, and writes one again."""
    script = (ROOT / "build_scripts/10-base-packages.sh").read_text(encoding="utf-8")
    block = script.split("# tunaOS#2485:", 1)[1].split("if [[ $IS_HUMMINGBIRD == true ]]", 1)[0]
    state = tmp_path / "state"
    state.mkdir()
    for package in PACKAGES:
        (state / package).write_text("1-1.el10")
    (state / "libselinux").write_text(PIN)
    (tmp_path / "image-versions.yaml").write_text(f'  el10_rolling_libselinux: "{PIN}"\n')
    (tmp_path / "build_scripts").symlink_to(ROOT / "build_scripts")
    compose_root(tmp_path)
    stubs = f'''set -euo pipefail
IMAGE_NAME={image}
export TUNAOS_SELINUX_ROOT={tmp_path}/root
# `rpm -Va`: each file of a package that differs from the package.
verify_all() {{
  local path name
  while read -r path; do
    name="{tmp_path}/root/${{path#"{tmp_path}/packaged/"}}"
    if [[ ! -e "$name" && ! -L "$name" ]]; then
      echo "missing     $name"
    elif [[ "$path" == */{TOOL} ]]; then
      [[ "$(stat -c %a "$path")" == "$(stat -c %a "$name")" ]] || echo ".M.......    $name"
    elif [[ -L "$path" ]]; then
      [[ "$(readlink "$path")" == "$(readlink "$name")" ]] || echo "....L....    $name"
    else
      cmp -s "$path" "$name" || echo "S.5....T.  c $name"
    fi
  done < <(find {tmp_path}/packaged ! -type d)
  path="{tmp_path}/packaged/{DIRECTORY}" name="{tmp_path}/root/{DIRECTORY}"
  [[ "$(stat -c %a "$path")" == "$(stat -c %a "$name")" ]] || echo ".M.......    $name"
  return 1
}}
dnf() {{
  echo "dnf $*" >>{tmp_path}/log
  if [[ "$1" == versionlock && "$2" == add ]]; then
    [[ " $* " != *" libselinux-"* ]] || touch {tmp_path}/locked
  fi
  [[ " $* " == *" upgrade "* ]] || return 0
  # The real base: newer libsemanage and policycoreutils need a newer libselinux
  # than the lock allows, and best=True makes that an error.
  if [[ -f {tmp_path}/locked && " $* " != *" --nobest "* ]]; then
    echo "Problem: package libsemanage-3.11 requires libselinux >= 3.11"
    return 1
  fi
  local package arg excluded
  for package in {" ".join(PACKAGES)}; do
    excluded=0
    for arg in "$@"; do
      [[ "$arg" == --exclude=* && "$package" == ${{arg#--exclude=}} ]] && excluded=1
    done
    (( excluded )) || echo 2-1.el10 >"{state}/$package"
  done
  [[ -z "{moves}" ]] || echo 9-9.el10 >"{state}/{moves}"
  cp -a {tmp_path}/upgraded/. {tmp_path}/root/
  cp -a {tmp_path}/upgraded/. {tmp_path}/packaged/
  echo "new:x" >>{tmp_path}/root/{PASSWD}
  return {status}
}}
dnf_retry() {{ dnf "$@"; }}
kernel_step() {{
  echo "kernel-step $(<"{tmp_path}/root/usr/lib/kernel/install.conf")" >>{tmp_path}/log
  cp -a {tmp_path}/upgraded/. {tmp_path}/root/
  return {kernel_status}
}}
chown() {{ echo "chown $*" >>{tmp_path}/log; }}
rpm() {{
  if [[ "$1" == -Va ]]; then verify_all; return; fi
  if [[ "$1" == -qa ]]; then
    local file pattern
    for file in {state}/*; do
      for pattern in "${{@:2}}"; do
        [[ "${{file##*/}}" != $pattern ]] || echo "${{file##*/}}-$(<"$file")"
      done
    done
    return
  fi
  local package="${{@: -1}}"
  [[ -f "{state}/$package" ]] || return 1
  [[ " $* " == *" --quiet "* ]] || cat "{state}/$package"
}}
'''
    block = block.replace(f"/run/context/build_scripts/{KERNEL_STEP}", "kernel_step")
    body = block.replace("/run/context/", f"{tmp_path}/")
    result = subprocess.run(["bash", "-c", f"{stubs}# {body}\necho reached-the-end"],
                            check=False, text=True, capture_output=True)
    upgrades = [line.split() for line in (tmp_path / "log").read_text().splitlines() if " upgrade" in line]
    return result, upgrades


def test_skipjack_upgrades_every_package_the_kernel_included(tmp_path):
    result, upgrades = run_ceiling_and_upgrade(tmp_path, "skipjack")
    assert result.returncode == 0 and "reached-the-end" in result.stdout, result.stderr
    (upgrade,) = upgrades
    assert upgrade == ["dnf", "-y", "upgrade", "--nobest"]
    versions = {name: (tmp_path / "state" / name).read_text().strip() for name in PACKAGES}
    assert set(versions.values()) == {"2-1.el10"}, versions


def test_the_kernel_step_runs_after_the_upgrade_and_before_the_compose_edits_return(tmp_path):
    """It reinstalls packages, which writes over the compose edits again."""
    result, _ = run_ceiling_and_upgrade(tmp_path, "skipjack")
    assert result.returncode == 0, result.stderr
    assert "kernel-step #layout=bls" in (tmp_path / "log").read_text()
    assert (tmp_path / "root/usr/lib/kernel/install.conf").read_text() == "layout=ostree\n"


def test_skipjack_does_not_lock_the_old_kernel_before_the_upgrade():
    script = (ROOT / "build_scripts/10-base-packages.sh").read_text(encoding="utf-8")
    lock = script[:script.index("dnf versionlock add kernel ")].rsplit("\nif ", 1)[1]
    assert '"$IMAGE_NAME" != "skipjack"' in lock


def test_the_upgrade_keeps_the_compose_edits_of_the_base(tmp_path):
    result, _ = run_ceiling_and_upgrade(tmp_path, "skipjack")
    assert result.returncode == 0 and "reached-the-end" in result.stdout, result.stderr
    root = tmp_path / "root"
    for name, (_package, base, _new) in COMPOSE_EDITS.items():
        if base is None:
            assert not (root / name).exists(), name
        else:
            assert (root / name).read_text() == base, name
    assert not (root / WANTS).is_symlink()
    assert (root / DIRECTORY).stat().st_mode & 0o777 == 0o755
    assert (root / PYC).read_text() == "new\n"
    assert (root / TOOL).read_text() == "new tool\n"
    assert (root / TOOL).stat().st_mode & 0o777 == 0o700
    # A change by a scriptlet stays: only a file that went back to the package's
    # content gets the base's content again.
    assert (root / PASSWD).read_text() == "root:x\nbase:x\nnew:x\n"


def test_home_directories_keep_a_label_after_the_upgrade(tmp_path):
    """The new package has no home alias at all: the base flavor has no later gate."""
    result, _ = run_ceiling_and_upgrade(tmp_path, "skipjack")
    assert "selinux-home: /home/tunaos-check/.ssh/authorized_keys" in result.stdout, result.stderr
    assert "default_t" not in result.stdout


def test_the_skipjack_upgrade_compiles_the_policy_before_the_home_labels():
    """tunaOS#6079: the upgraded selinux-policy reaches the store in use."""
    script = (ROOT / "build_scripts/10-base-packages.sh").read_text(encoding="utf-8")
    block = script.split('if [[ "$IMAGE_NAME" == "skipjack" ]]; then', 1)[1].split("\nfi\n", 1)[0]
    steps = ["base_edits_restore ", "/build_scripts/selinux-policy-store.sh",
             "/build_scripts/checks/verify-selinux-policy-store.sh", "/build_scripts/selinux-home-labels.sh"]
    lines = [line.strip() for line in block.splitlines() if not line.strip().startswith("#")]
    positions = [next(i for i, line in enumerate(lines) if step in line) for step in steps]
    assert positions == sorted(positions)
    assert not any(line.startswith("exit 0") for line in lines[:positions[-1]])


@pytest.mark.parametrize("linked", [False, True], ids=["two-directories", "var-lib-is-a-link"])
def test_the_restore_leaves_the_policy_store_of_the_upgrade(tmp_path, linked):
    """tunaOS#6079: `rpm -Va` reports store files as removed or changed by the
    compose. Making those edits again would delete new modules or put an old
    policy over the new one."""
    root = tmp_path / "root"
    (root / "etc/selinux").mkdir(parents=True)
    (root / "var/lib").mkdir(parents=True)
    if linked:
        (root / "var/lib/selinux").symlink_to(root / "etc/selinux")
    missing = ["var/lib/selinux/targeted/active/modules/100/kmscon/cil",
               "etc/selinux/targeted/active/modules/100/tlp/cil"]
    changed = ["var/lib/selinux/targeted/active/commit_num",
               "etc/selinux/targeted/active/modules/100/base/cil",
               "etc/selinux/targeted/policy/policy.33"]
    for name in changed:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text("compose\n")
    saved = tmp_path / "saved"
    saved.mkdir()
    rows = "".join([f"echo 'missing     {root}/{n}'\n" for n in missing]
                   + [f"echo 'S.5....T.    {root}/{n}'\n" for n in changed])
    upgrade = "".join(f"mkdir -p {(root / n).parent}; echo new >{root / n}\n" for n in missing + changed)
    script = f"""set -euo pipefail
export TUNAOS_SELINUX_ROOT={root}
source {ROOT}/build_scripts/lib/base-edits.sh
phase=before
# After the upgrade each path equals its package again.
rpm() {{ [[ $phase == after ]] || {{
{rows}}}; }}
base_edits_save {saved}
{upgrade}phase=after
base_edits_restore {saved}
"""
    subprocess.run(["bash", "-c", script], check=True, capture_output=True, text=True)
    for name in missing + changed:
        assert (root / name).is_file() and (root / name).read_text() == "new\n", name


def test_the_restore_keeps_the_modules_when_the_upgrade_makes_the_link(tmp_path):
    """tunaOS#6079: the base has no /var/lib/selinux, so `rpm -Va` lists the
    package's module files there as missing. The systemd upgrade then links
    /var/lib/selinux to /etc/selinux, and removing those paths "again" deleted
    the modules in use, although the policy package did not change."""
    root = tmp_path / "root"
    modules = [f"selinux/targeted/active/modules/100/{name}/cil" for name in ("base", "kmscon")]
    for name in modules:
        (root / "etc" / name).parent.mkdir(parents=True)
        (root / "etc" / name).write_text("in use\n")
    (root / "var/lib").mkdir(parents=True)
    saved = tmp_path / "saved"
    saved.mkdir()
    rows = "".join(f"echo 'missing     {root}/var/lib/{name}'\n" for name in modules)
    script = f"""set -euo pipefail
export TUNAOS_SELINUX_ROOT={root}
source {ROOT}/build_scripts/lib/base-edits.sh
rpm() {{
{rows}}}
base_edits_save {saved}
ln -s ../../etc/selinux {root}/var/lib/selinux
rpm() {{ :; }}
base_edits_restore {saved}
"""
    subprocess.run(["bash", "-c", script], check=True, capture_output=True, text=True)
    for name in modules:
        assert (root / "etc" / name).is_file(), name


def test_an_owner_that_did_not_change_is_not_set_again(tmp_path):
    """chown drops the file capabilities of a file, also when the owner stays."""
    result, _ = run_ceiling_and_upgrade(tmp_path, "skipjack")
    assert result.returncode == 0, result.stderr
    assert "chown" not in (tmp_path / "log").read_text()


def test_an_owner_that_changed_comes_back(tmp_path):
    saved = tmp_path / "saved"
    target = tmp_path / "tool"
    target.write_text("tool\n")
    (saved / "meta").joinpath(*target.parts[1:-1]).mkdir(parents=True)
    Path(f"{saved}/meta{target}.stat").write_text("4242:4243 750\n")
    (saved / "list").write_text(f"m {target}\n")
    script = f"""set -euo pipefail
source {ROOT}/build_scripts/lib/base-edits.sh
rpm() {{ :; }}
chown() {{ echo "chown $*"; }}
base_edits_restore {saved}
"""
    output = subprocess.check_output(["bash", "-c", script], text=True)
    assert f"chown 4242:4243 {target}" in output
    assert target.stat().st_mode & 0o777 == 0o750


@pytest.mark.parametrize("moves,status,kernel_status", [("libselinux", 0, 0), ("", 1, 0), ("", 0, 1)])
def test_a_moved_ceiling_or_a_failed_step_fails_the_build(tmp_path, moves, status, kernel_status):
    result, upgrades = run_ceiling_and_upgrade(tmp_path, "skipjack", moves, status, kernel_status)
    assert upgrades
    assert result.returncode != 0 and "reached-the-end" not in result.stdout


@pytest.mark.parametrize("image", ["yellowfin", "albacore"])
def test_no_other_el10_variant_upgrades(tmp_path, image):
    (tmp_path / "log").touch()
    result, upgrades = run_ceiling_and_upgrade(tmp_path, image)
    assert result.returncode == 0, result.stderr
    assert not upgrades


def classify(monkeypatch, variant, current, built="2026-11-13"):
    """The report on one variant that pins sha256:pin."""
    dates = {"sha256:pin": built, "t": "2026-12-18"}
    monkeypatch.setattr(age, "created", lambda _client, _registry, _repo, reference, _architectures:
                        datetime.fromisoformat(f"{dates[reference]}T00:00:00+00:00"))

    class Registry:
        def get(self, *_):
            return {"Docker-Content-Digest": current}, b""

    variants = {variant: {"base_image": "q.example/a/b:t@sha256:pin", "platforms": ["linux/amd64"]}}
    rows = age.measure(variants, Registry(), datetime(2026, 12, 23, tzinfo=UTC))
    text, old, unknown = age.report(rows, 14)
    assert not unknown
    assert re.search(rf"(?m)^\| {variant} \|.*\| {rows[0]['days']} \|", text)
    return [row["variant"] for row in old]


@pytest.mark.parametrize("variant,current,counts", [
    ("grouper", "sha256:pin", False),
    ("stingray", "sha256:pin", False),
    ("skipjack", "sha256:pin", False),
    ("grouper", "sha256:new", True),
    ("stingray", "sha256:new", True),
    ("skipjack", "sha256:new", True),
    # The registry did not say which image is the newest.
    ("grouper", "", True),
])
def test_only_an_updated_base_with_the_newest_pin_is_not_old(monkeypatch, variant, current, counts):
    assert classify(monkeypatch, variant, current) == ([variant] if counts else [])


def test_a_recent_image_of_an_updating_variant_is_recent(monkeypatch):
    assert classify(monkeypatch, "grouper", "sha256:pin", built="2026-12-20") == []


def test_every_variant_that_the_report_excuses_has_the_upgrade():
    variants = tomllib.loads((ROOT / "tunaos.toml").read_text(encoding="utf-8"))["variants"]
    assert age.BUILD_UPDATES_BASE
    for variant in age.BUILD_UPDATES_BASE:
        assert variant in variants
        resolved = subprocess.check_output(["bash", "scripts/resolve-flavor.sh", variant, "gnome"], cwd=ROOT, text=True)
        containerfile = re.search(r"Containerfile\.\w+", resolved)[0]
        if variant == "skipjack":
            assert "build_scripts/10-base-packages.sh" in base_stage(containerfile)
        else:
            assert APT_UPGRADE.search(base_stage(containerfile)), variant
