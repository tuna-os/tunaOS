"""Live boot entries are pure text transforms (tunaOS#4907, #4913).

Falsification: a dropped rw, a kept installer entry, a wrong GRUB default,
or a misplaced live initrd fails here, before any root-only stage runs.
"""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "medium_live_entry", ROOT / "installer-medium/live-entry.py"
)
entry = importlib.util.module_from_spec(spec)
spec.loader.exec_module(entry)

BLS = "title TunaOS\nversion 5\noptions rw quiet rhgb\n"
TYPE1 = "title TunaOS\nversion 5\nlinux /EFI/Linux/kernel\ninitrd /EFI/Linux/ramdisk.img\noptions rw quiet\n"


def test_grub_entry_goes_read_only_live():
    assert entry.live_entry(BLS) == (
        "title TunaOS Live (try or install)\nversion 1005\noptions quiet rhgb ro tunaos.live\n"
    )


def test_systemd_boot_entry_keeps_sort_key_and_takes_live_initrd():
    first = entry.live_entry(TYPE1, ["tunaos.live.installer=gnome-setup"])
    assert "sort-key" not in first
    assert "options quiet ro tunaos.live tunaos.live.installer=gnome-setup" in first
    live = entry.with_live_initrd(first, "/EFI/Linux/medium-live/live.initrd")
    options_at = live.index("options")
    assert live.index("initrd /EFI/Linux/medium-live/live.initrd") < options_at


def test_entry_without_options_fails():
    with pytest.raises(ValueError):
        entry.live_entry("title TunaOS\n")


def test_grubenv_points_at_live_entry():
    block = entry.grubenv("# GRUB Environment Block\n", "medium-live")
    assert len(block) == entry.GRUBENV_SIZE
    assert "saved_entry=medium-live" in block


def test_loader_conf_defaults_to_live():
    conf = entry.loader_conf("timeout 10\ndefault other\n", "medium-live.conf")
    assert "default medium-live.conf" in conf
    assert "timeout 5" in conf


def test_entry_paths_split_kernel_and_initrds():
    kernel, initrds = entry.entry_paths(TYPE1)
    assert kernel == "/EFI/Linux/kernel"
    assert initrds == ["/EFI/Linux/ramdisk.img"]


def test_live_title_starts_with_the_name_of_the_deployment_entry():
    """verify-branding fails a boot entry whose title does not start with the
    OS name (run 45574919609: 'TunaOS Live (try or install)' on Albacore)."""
    got = entry.live_entry("title Albacore (ostree:0)\nversion 1\noptions rw\n")
    assert got.splitlines()[0] == "title Albacore Live (try or install)"
    assert entry.live_title("") == "TunaOS Live (try or install)"


def test_the_ventoy_config_starts_the_live_entry_with_plain_grub_commands():
    """Ventoy's GRUB2 mode uses Ventoy's own GRUB, with no blscfg (tunaOS#5908)."""
    text = entry.ventoy_config(
        "title Yellowfin Live (try or install)\nlinux /ostree/x/vmlinuz\n"
        "options root=UUID=x ostree=/ostree/boot.1/y/0 ro tunaos.live\n"
    )
    lines = [line.strip() for line in text.splitlines()]
    assert "set default=0" in lines and "set timeout=3" in lines
    assert 'menuentry "Yellowfin Live (try or install)" {' in lines
    assert "linux /EFI/tunaos-live/vmlinuz root=UUID=x ostree=/ostree/boot.1/y/0 ro tunaos.live" in lines
    assert "initrd /EFI/tunaos-live/initramfs.img" in lines
    assert "blscfg" not in text and "configfile" not in text


def test_the_ventoy_config_expands_or_drops_grub_variables():
    text = entry.ventoy_config(
        "title T\noptions $kernelopts ro tunaos.live $tuned_params ${other}\n",
        "# GRUB Environment Block\nkernelopts=root=UUID=x quiet\n####",
    )
    assert "linux /EFI/tunaos-live/vmlinuz root=UUID=x quiet ro tunaos.live\n" in text
    assert "$" not in text


@pytest.mark.parametrize("options", ["$kernelopts ro tunaos.live", "quiet ro tunaos.live"])
def test_a_ventoy_config_with_no_root_is_refused(options):
    with pytest.raises(ValueError, match="root="):
        entry.ventoy_config(f"title T\noptions {options}\n")
