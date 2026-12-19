"""tunaOS#5319: a later copy of system_files must not undo the variant's splash.

system_files carried usr/share/plymouth/themes/default.plymouth ->
tunaos/tunaos.plymouth. Containerfile.arch, .debian, .gentoo and .opensuse
select the variant's theme, build and check the initramfs, and only then run
`COPY --from=context /files /`, which put the generic link back. The base
initramfs was already built, so those images passed. Their image roots,
though, named tunaos in default.plymouth while plymouthd.conf named the
variant's theme. Every overlay that rebuilds the initramfs on such a parent
(nvidia-debian, nvidia-arch, cachyos) packed the clobbered link and failed
verify-plymouth-initramfs.sh:

  FAIL: image default.plymouth -> 'tunaos/tunaos.plymouth' resolves to
  '/usr/share/plymouth/themes/tunaos/tunaos.plymouth', want radioactive/radioactive.plymouth

Measured runs: flounder-sid gnome/kde/xfce-nvidia (run 46784957400), flounder
kde/xfce-nvidia (run 46144565378), all ten marlin -nvidia and -cachyos
flavors (run 46255341572).

The fixture image is the one the real 26-packages-post.sh builds
(test_issue_4104). The files copy is 00-copy-files.sh's own `cp -rf` of the
real system_files plymouth tree. The overlay step is the real selector,
followed by dracut and the real checker.

Falsification: behavioural for the copy. Restore the system_files link and
test_copying_system_files_keeps_the_selection fails for every variant whose
theme is not tunaos. Structural for the overlays: remove the
plymouth-set-theme.sh call that precedes the dracut run in any overlay script
and test_every_overlay_reselects_before_its_dracut_run names that script.
"""
import importlib.util
from pathlib import Path
import re
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "issue4104", Path(__file__).with_name("test_issue_4104_rawhide_boots_its_own_splash.py"))
issue4104 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(issue4104)
built, IDENTITY, INITRAMFS = issue4104.built, issue4104.IDENTITY, issue4104.INITRAMFS

PLYMOUTH_REL = "usr/share/plymouth"
BRANDED = sorted(v for v, theme in IDENTITY.items() if theme != "tunaos")


def _copy_files(build):
    """What `COPY --from=context /files /` and 00-copy-files.sh do to the tree."""
    subprocess.run(["cp", "-rf", f"{ROOT / 'system_files' / PLYMOUTH_REL}/.",
                    str(build.root / PLYMOUTH_REL)], check=True)


def _clobber(build):
    """The default.plymouth every Arch/Debian/Gentoo/openSUSE parent published."""
    link = build.root / PLYMOUTH_REL / "themes/default.plymouth"
    link.unlink()
    link.symlink_to("tunaos/tunaos.plymouth")


def _overlay_rebuild(build, variant, reselect):
    if reselect:
        r = subprocess.run(["bash", str(build.context / "plymouth-set-theme.sh"), variant],
                           env=build.env, capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr
    subprocess.run([str(build.root / "usr/bin/dracut"), "-f", str(build.root / INITRAMFS)],
                   env=build.env, check=True)
    return build.check(variant)


@pytest.mark.parametrize("variant", BRANDED)
def test_copying_system_files_keeps_the_selection(tmp_path, variant):
    build = built(tmp_path, variant)
    theme = IDENTITY[variant]
    _copy_files(build)
    assert build.selected() == (theme, f"{theme}/{theme}.plymouth")
    # The overlay's dracut rebuild on this parent, even without reselecting.
    result = _overlay_rebuild(build, variant, reselect=False)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("variant", ["flounder-sid", "flounder", "marlin"])
def test_a_clobbered_parent_fails_unless_the_overlay_reselects(tmp_path, variant):
    """The published parents still carry the generic link until rebuilt."""
    build = built(tmp_path, variant)
    _clobber(build)
    stale = _overlay_rebuild(build, variant, reselect=False)
    assert stale.returncode == 1
    assert f"TUNAOS_PLYMOUTH_FAIL variant={variant}" in stale.stderr
    fixed = _overlay_rebuild(build, variant, reselect=True)
    assert fixed.returncode == 0, fixed.stdout + fixed.stderr
    assert f"TUNAOS_PLYMOUTH_OK variant={variant} theme={IDENTITY[variant]}" in fixed.stdout


OVERLAYS = [
    "build_scripts/overlay/cachyos.sh",
    "build_scripts/overlay/overrides/nvidia/20-nvidia.sh",
    "build_scripts/overlay/overrides/nvidia-arch/20-nvidia.sh",
    "build_scripts/overlay/overrides/nvidia-debian/20-nvidia.sh",
]
DRACUT_RUN = re.compile(r"^\s*(/usr/bin/)?dracut\s+(-|--)")
SELECT = re.compile(r"^\s*/run/context/build_scripts/plymouth-set-theme\.sh\b")


@pytest.mark.parametrize("rel", OVERLAYS)
def test_every_overlay_reselects_before_its_dracut_run(rel):
    lines = [line for line in (ROOT / rel).read_text().splitlines()
             if not line.lstrip().startswith("#")]
    runs = [i for i, line in enumerate(lines) if DRACUT_RUN.search(line)]
    assert runs, f"{rel}: no dracut run found"
    previous = 0
    for run in runs:
        assert any(SELECT.search(line) for line in lines[previous:run]), (
            f"{rel}: the dracut run on non-comment line {run + 1} packs whatever "
            "default.plymouth the parent image published; run plymouth-set-theme.sh first")
        previous = run + 1


def test_system_files_ships_no_default_plymouth():
    """plymouth-set-theme.sh owns the selection on every family."""
    assert not (ROOT / "system_files" / PLYMOUTH_REL / "themes/default.plymouth").is_symlink()
