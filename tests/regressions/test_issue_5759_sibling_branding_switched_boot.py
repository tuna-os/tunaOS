"""tunaOS#5759 (tuna-os/ohio#157): switched sibling boots retain /etc/issue and rollback BLS entries.

On an Ohio system switched in-place from Dakota, tunaos-sibling-branding.service
failed with:
  FAIL: [issue] /etc/issue is not the rendered banner: \\S
  FAIL: [boot.bls] /boot/efi/loader/entries/bootc_ohio-20261205-0.conf: 'Bluefin'

The live 28-byte /etc/issue matched /usr/share/factory/etc/issue, and
bootc_ohio-20261205-0.conf belonged to the older Bluefin rollback deployment.
check_issue now accepts /usr/share/factory/etc/issue on switched systems only
while keeping custom banners untouched and failing on fresh installs and live
media; check_boot_entries scopes to the booted and staged deployments and skips
older rollback entries without renaming or deleting them.

Falsification: revert the switched-machine factory banner check or the
booted/staged deployment scoping in scripts/branding/verify-sibling-branding.sh
and test_switched_ohio_boot_passes_with_factory_issue_and_bluefin_rollback fails
with failed=issue,boot.bls.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/branding/verify-sibling-branding.sh"
FASTFETCH_STUB = ROOT / "tests/fixtures/fastfetch-stub.py"
SPEC = importlib.util.spec_from_file_location(
    "sibling_branding_renderer_5759", ROOT / "scripts/branding/render-sibling-branding.py"
)
renderer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(renderer)


def _fixture(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "root"
    stubs = tmp_path / "bin"
    (root / "usr/share/tunaos/fastfetch").mkdir(parents=True)
    (root / "usr/share/icons/hicolor/scalable/apps").mkdir(parents=True)
    (root / "usr/share/pixmaps").mkdir(parents=True)
    (root / "usr/share/plymouth/themes/bgrt").mkdir(parents=True)
    (root / "usr/share/factory/etc").mkdir(parents=True)
    (root / "usr/lib").mkdir(parents=True)
    (root / "etc/xdg/fastfetch").mkdir(parents=True)
    (root / "proc/sys/kernel").mkdir(parents=True)
    (root / "boot/efi/loader/entries").mkdir(parents=True)
    stubs.mkdir()

    (root / "usr/share/tunaos/sibling-branding.env").write_text(
        "TUNAOS_PROJECT_NAME='TunaOS'\n"
        "TUNAOS_PROJECT_ID='tunaos'\n"
        "SIBLING_ID='ohio'\n"
        "SIBLING_NAME='Ohio'\n"
        "SIBLING_DESKTOP='Tuna'\n"
        "SIBLING_ACCENT='#234890'\n"
        "SIBLING_ACCENT_RGB='35,72,144'\n"
        "SIBLING_BASE='GNOME OS'\n"
        "SIBLING_PLYMOUTH='bgrt'\n"
        "SIBLING_DEFAULT_HOSTNAME='ohio'\n"
    )
    osr = (
        'NAME="Ohio"\n'
        'PRETTY_NAME="Ohio"\n'
        'ID="ohio"\n'
        'VARIANT="Tuna"\n'
        'VARIANT_ID="tuna"\n'
        'LOGO="tunaos"\n'
        'DEFAULT_HOSTNAME="ohio"\n'
        'HOME_URL="https://tunaos.org"\n'
        'DOCUMENTATION_URL="https://docs.tunaos.org"\n'
        'SUPPORT_URL="https://github.com/tuna-os/tunaos/discussions"\n'
        'BUG_REPORT_URL="https://github.com/tuna-os/tunaos/issues"\n'
    )
    (root / "usr/share/tunaos/sibling-os-release").write_text(osr)
    (root / "usr/lib/os-release").write_text(osr)
    (root / "etc/os-release").symlink_to("../usr/lib/os-release")
    (root / "proc/sys/kernel/hostname").write_text("ohio\n")
    (root / "etc/xdg/fastfetch/config.jsonc").write_text(
        renderer.fastfetch_config("ohio", "TunaOS", "GNOME OS", "35,72,144", {})
    )
    (root / "usr/share/plymouth/plymouthd.defaults").write_text("[Daemon]\nTheme=bgrt\n")
    (root / "usr/share/plymouth/themes/bgrt/bgrt.plymouth").write_text("[Plymouth Theme]\n")
    (root / "usr/share/icons/hicolor/scalable/apps/tunaos.svg").write_text("<svg/>\n")
    (root / "usr/share/pixmaps/tunaos.svg").write_text("<svg/>\n")

    fastfetch = stubs / "fastfetch"
    shutil.copyfile(FASTFETCH_STUB, fastfetch)
    fastfetch.chmod(0o755)
    return root, stubs


def _run(root: Path, stubs: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(SCRIPT)],
        env={
            **os.environ,
            "SIBLING_BRANDING_ROOT": str(root),
            "PATH": f"{stubs}:{os.environ['PATH']}",
        },
        check=False,
        capture_output=True,
        text=True,
    )


def _stub_bootc(stubs: Path, status: dict) -> None:
    bootc = stubs / "bootc"
    bootc.write_text(f"#!/bin/sh\nprintf '%s\\n' {json.dumps(status)!r}\n")
    bootc.chmod(0o755)


def test_switched_ohio_boot_passes_with_factory_issue_and_bluefin_rollback(tmp_path: Path):
    root, stubs = _fixture(tmp_path)
    booted_verity = "a" * 128
    rollback_verity = "b" * 128
    factory_banner = "\\S\nKernel \\r on \\m (\\l)\n"
    (root / "usr/share/factory/etc/issue").write_text(factory_banner)
    (root / "etc/issue").write_text(factory_banner)
    (root / "proc/cmdline").write_text(f"rw composefs.digest=v1-sha512-12:{booted_verity}\n")
    (root / "boot/efi/loader/entries/bootc_ohio-20261212-1.conf").write_text(
        "title Ohio\n"
        f"linux /EFI/Linux/bootc_composefs-{booted_verity}/vmlinuz\n"
        f"options rw composefs.digest=v1-sha512-12:{booted_verity}\n"
    )
    rollback_entry = root / "boot/efi/loader/entries/bootc_ohio-20261205-0.conf"
    rollback_text = (
        "title Bluefin\n"
        f"linux /EFI/Linux/bootc_composefs-{rollback_verity}/vmlinuz\n"
        f"options rw composefs.digest=v1-sha512-12:{rollback_verity}\n"
    )
    rollback_entry.write_text(rollback_text)
    _stub_bootc(
        stubs,
        {
            "status": {
                "booted": {"composefs": {"verity": booted_verity}},
                "staged": None,
                "rollback": {"composefs": {"verity": rollback_verity}},
            }
        },
    )

    result = _run(root, stubs)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "TUNAOS_BRANDING_OK variant=ohio " in result.stdout
    assert rollback_entry.read_text() == rollback_text
    assert (root / "etc/issue").read_text() == factory_banner


def test_switched_ohio_boot_also_passes_without_bootc_using_cmdline_and_deploy_dirs(
    tmp_path: Path,
):
    root, stubs = _fixture(tmp_path)
    booted_verity = "a" * 128
    rollback_verity = "b" * 128
    factory_banner = "\\S\nKernel \\r on \\m (\\l)\n"
    (root / "usr/share/factory/etc/issue").write_text(factory_banner)
    (root / "etc/issue").write_text(factory_banner)
    (root / "proc/cmdline").write_text(f"rw composefs.digest=v1-sha512-12:{booted_verity}\n")
    (root / f"sysroot/state/deploy/{booted_verity}/etc").mkdir(parents=True)
    (root / f"sysroot/state/deploy/{rollback_verity}/etc").mkdir(parents=True)
    (root / "boot/efi/loader/entries/bootc_ohio-20261212-1.conf").write_text(
        "title Ohio\n"
        f"options rw composefs.digest=v1-sha512-12:{booted_verity}\n"
    )
    (root / "boot/efi/loader/entries/bootc_ohio-20261205-0.conf").write_text(
        "title Bluefin\n"
        f"options rw composefs.digest=v1-sha512-12:{rollback_verity}\n"
    )

    result = _run(root, stubs)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "TUNAOS_BRANDING_OK variant=ohio " in result.stdout


def test_fresh_install_and_live_media_reject_factory_issue(tmp_path: Path):
    for cmdline, rollback in (
        ("rw composefs.digest=v1-sha512-12:" + "a" * 128, None),
        ("ro dakota.live composefs.digest=?v1-sha512-12:" + "a" * 128, {"composefs": {"verity": "b" * 128}}),
    ):
        case_dir = tmp_path / ("fresh" if rollback is None else "live")
        root, stubs = _fixture(case_dir)
        factory_banner = "\\S\nKernel \\r on \\m (\\l)\n"
        (root / "usr/share/factory/etc/issue").write_text(factory_banner)
        (root / "etc/issue").write_text(factory_banner)
        (root / "proc/cmdline").write_text(cmdline + "\n")
        (root / "boot/efi/loader/entries/bootc_ohio-20261212-0.conf").write_text(
            "title Ohio\noptions rw composefs.digest=v1-sha512-12:" + "a" * 128 + "\n"
        )
        _stub_bootc(
            stubs,
            {
                "status": {
                    "booted": {"composefs": {"verity": "a" * 128}},
                    "staged": None,
                    "rollback": rollback,
                }
            },
        )
        result = _run(root, stubs)
        assert result.returncode == 1
        assert "failed=issue" in result.stdout
        shutil.rmtree(case_dir)


def test_booted_entry_missing_and_only_rollback_present_fails_boot_bls(tmp_path: Path):
    root, stubs = _fixture(tmp_path)
    booted_verity = "a" * 128
    rollback_verity = "b" * 128
    (root / "etc/issue").write_text(
        "\x1b[1;38;2;35;72;144m\\S{PRETTY_NAME}\x1b[0m - built on GNOME OS\n\\r (\\l)\n\n"
    )
    (root / "boot/efi/loader/entries/bootc_ohio-20261205-0.conf").write_text(
        f"title Bluefin\noptions rw composefs.digest=v1-sha512-12:{rollback_verity}\n"
    )
    _stub_bootc(
        stubs,
        {
            "status": {
                "booted": {"composefs": {"verity": booted_verity}},
                "staged": None,
                "rollback": {"composefs": {"verity": rollback_verity}},
            }
        },
    )
    result = _run(root, stubs)
    assert result.returncode == 1
    assert "failed=boot.bls" in result.stdout


def test_ostree_boot_matches_booted_entry_through_boot_symlink(tmp_path: Path):
    """An ostree BLS entry's ostree= names /ostree/boot.N/<os>/<bootcsum>/<serial>,
    a symlink into deploy/<checksum>.<serial>; that is what bootc's booted
    ostree checksum and deploySerial are matched against."""
    root, stubs = _fixture(tmp_path)
    booted, rollback, bootcsum = "c" * 64, "d" * 64, "e" * 64
    factory_banner = "\\S\nKernel \\r on \\m (\\l)\n"
    (root / "usr/share/factory/etc/issue").write_text(factory_banner)
    (root / "etc/issue").write_text(factory_banner)
    links = root / f"ostree/boot.1/default/{bootcsum}"
    links.mkdir(parents=True)
    (links / "0").symlink_to(f"../../../deploy/default/deploy/{booted}.0")
    (links / "1").symlink_to(f"../../../deploy/default/deploy/{rollback}.0")
    (root / f"ostree/deploy/default/deploy/{booted}.0/etc").mkdir(parents=True)
    (root / f"ostree/deploy/default/deploy/{rollback}.0/etc").mkdir(parents=True)
    (root / "proc/cmdline").write_text(f"rw ostree=/ostree/boot.1/default/{bootcsum}/0\n")
    (root / "boot/loader/entries").mkdir(parents=True)
    (root / "boot/loader/entries/ostree-2-default.conf").write_text(
        f"title Ohio\noptions rw ostree=/ostree/boot.1/default/{bootcsum}/0\n"
    )
    (root / "boot/loader/entries/ostree-1-default.conf").write_text(
        f"title Bluefin\noptions rw ostree=/ostree/boot.1/default/{bootcsum}/1\n"
    )
    status = {
        "status": {
            "booted": {"ostree": {"checksum": booted, "deploySerial": 0}},
            "staged": None,
            "rollback": {"ostree": {"checksum": rollback, "deploySerial": 0}},
        }
    }

    _stub_bootc(stubs, status)
    result = _run(root, stubs)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 entries titled Ohio (1 non-active skipped)" in result.stdout

    # Without bootc the /proc/cmdline fallback resolves the same symlink.
    (stubs / "bootc").unlink()
    result = _run(root, stubs)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 entries titled Ohio (1 non-active skipped)" in result.stdout

    # A booted entry not titled Ohio is still caught.
    (root / "boot/loader/entries/ostree-2-default.conf").write_text(
        f"title Bluefin\noptions rw ostree=/ostree/boot.1/default/{bootcsum}/0\n"
    )
    _stub_bootc(stubs, status)
    result = _run(root, stubs)
    assert result.returncode != 0
    assert "failed=boot.bls" in result.stdout


def test_composefs_boot_with_unmounted_esp_skips_stale_ostree_entries(tmp_path: Path):
    """A Bluefin ostree system switched to Ohio's composefs image boots a UKI from
    the ESP, which is not mounted; the old /boot still holds the ostree
    deployments' entries titled Bluefin. The booted entry cannot be read, so
    boot.bls is skipped, not failed. Seen on Ohio testing 2026-12-16:
      FAIL: [boot.bls] no boot loader entry matches booted/staged deployment (2 non-active skipped)
    """
    root, stubs = _fixture(tmp_path)
    booted_verity, rollback_verity, bootcsum = "a" * 128, "b" * 128, "e" * 64
    shutil.rmtree(root / "boot/efi")
    (root / "boot/loader/entries").mkdir(parents=True)
    (root / "etc/issue").write_text(
        "\x1b[1;38;2;35;72;144m\\S{PRETTY_NAME}\x1b[0m - built on GNOME OS\n\\r (\\l)\n\n"
    )
    (root / "proc/cmdline").write_text(f"rw composefs.digest=v1-sha512-12:{booted_verity}\n")
    stale = {}
    for serial in (0, 1):
        entry = root / f"boot/loader/entries/ostree-{serial + 1}.conf"
        stale[entry] = (
            f"title Bluefin (Version: testing) (ostree:{serial})\n"
            f"options rw ostree=/ostree/boot.0/default/{bootcsum}/{serial}\n"
        )
        entry.write_text(stale[entry])
    status = {
        "status": {
            "booted": {"composefs": {"verity": booted_verity}},
            "staged": None,
            "rollback": {"composefs": {"verity": rollback_verity}},
        }
    }
    _stub_bootc(stubs, status)

    result = _run(root, stubs)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "skip: [boot.bls] booted composefs entry is on the unmounted ESP" in result.stdout
    assert all(entry.read_text() == text for entry, text in stale.items())

    # Once the ESP is readable, its entries are checked again: a booted entry
    # missing there still fails.
    (root / "boot/efi/loader/entries").mkdir(parents=True)
    (root / "boot/efi/loader/entries/bootc_ohio-20261205-0.conf").write_text(
        f"title Bluefin\noptions rw composefs.digest=v1-sha512-12:{rollback_verity}\n"
    )
    result = _run(root, stubs)
    assert result.returncode == 1
    assert "failed=boot.bls" in result.stdout
