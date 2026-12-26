"""Live boot entries for the installer medium (tunaOS#4907, #4913).

GRUB/ostree cells get a BLS variant of the deployment entry with `ro
tunaos.live` in place of `rw` (medium-live-root.service overlays the root),
porting Utah's medium.py. systemd-boot cells get a Type #1 variant with one
more initrd (the live-only cpio carrying setup-root-conf.toml), porting
Dakota's medium.py. Both writers are pure text transforms, tested in
tests/test_installer_medium_live_entry.py.
"""

import re
import sys
from pathlib import Path

LIVE_KARG = "tunaos.live"
LIVE_TITLE = "TunaOS Live (try or install)"
VERSION_BUMP = 1000
GRUBENV_SIZE = 1024
GRUBENV_HEADER = "# GRUB Environment Block\n"
LIVE_SORT_KEY = "0-medium-live"


def live_title(title):
    """The live title: the name of the deployment entry, then the live words.

    The branding contract of the image wants each boot entry title to start
    with the name of the OS: on the first boot that reached it,
    verify-branding failed boot.bls on 'TunaOS Live (try or install)' with
    PRETTY_NAME 'Albacore' (run 45574919609). An ostree title is
    'Albacore (ostree:0)'; the name is the text before the bracket.
    """
    name = title.split(" (", 1)[0].strip()
    return f"{name} Live (try or install)" if name else LIVE_TITLE


def live_entry(entry, extra_kargs=None):
    """The live variant of a BLS or Type #1 entry's text."""
    extra = list(extra_kargs or [])
    out = []
    saw_options = False
    for line in entry.splitlines():
        key, _, value = line.partition(" ")
        value = value.strip()
        if key == "title":
            line = f"title {live_title(value)}"
        elif key == "version" and value.isdigit():
            line = f"version {int(value) + VERSION_BUMP}"
        elif key == "sort-key":
            line = f"sort-key {LIVE_SORT_KEY}"
        elif key == "options":
            saw_options = True
            args = [a for a in value.split() if a not in ("rw", "ro", LIVE_KARG)]
            line = " ".join(["options"] + args + ["ro", LIVE_KARG] + extra)
        elif key == "initrd" and extra_kargs is None:
            pass
        out.append(line)
    if not saw_options:
        raise ValueError("entry has no options line")
    return "\n".join(out) + "\n"


def with_live_initrd(entry_text, initrd_path):
    """Append a live-only initrd line to a Type #1 entry."""
    lines = entry_text.splitlines()
    options_at = next(i for i, line in enumerate(lines) if line.startswith("options"))
    lines.insert(options_at, f"initrd {initrd_path}")
    return "\n".join(lines) + "\n"


def grubenv(current, entry_id):
    """A GRUB environment block whose saved_entry is entry_id."""
    keep = [
        line
        for line in current.split("\n")
        if line and not line.startswith("#") and not line.startswith("saved_entry=")
    ]
    body = GRUBENV_HEADER + "".join(f"{line}\n" for line in keep + [f"saved_entry={entry_id}"])
    if len(body) > GRUBENV_SIZE:
        raise ValueError(f"grubenv content exceeds {GRUBENV_SIZE} bytes")
    return body + "#" * (GRUBENV_SIZE - len(body))


def loader_conf(current, entry_id, timeout="5"):
    """A systemd-boot loader.conf with the live entry default."""
    out = []
    for line in current.splitlines():
        key, _, _ = line.partition(" ")
        if key not in ("default", "timeout"):
            out.append(line)
    out += [f"default {entry_id}", f"timeout {timeout}"]
    return "\n".join(out) + "\n"


def ventoy_config(entry_text, env_block=""):
    """The plain GRUB config that Ventoy's GRUB2 mode loads off the ESP.

    Ventoy starts its own GRUB, not the distro's, so this has no blscfg and
    takes the kernel and initrd copies that add-live-entry.sh put on the ESP
    (tunaOS#5908). GRUB variables in the options are expanded from env_block
    (a grubenv), and dropped when it does not have them.
    """
    env = dict(
        line.split("=", 1) for line in env_block.splitlines() if "=" in line and not line.startswith("#")
    )
    fields = dict(line.split(" ", 1) for line in entry_text.splitlines() if " " in line)
    options = re.sub(
        r"\$\{?(\w+)\}?", lambda match: env.get(match[1], ""), fields.get("options", "")
    ).split()
    if not any(arg.startswith("root=") for arg in options):
        raise ValueError("the live entry has no root= for the Ventoy config")
    title = fields.get("title", LIVE_TITLE).replace('"', "").replace("$", "")
    return (
        "# tunaOS installer medium, Ventoy GRUB2 mode (add-live-entry.sh).\n"
        "set default=0\n"
        "set timeout=3\n"
        f'menuentry "{title}" {{\n'
        f"\tlinux /EFI/tunaos-live/vmlinuz {' '.join(options)}\n"
        "\tinitrd /EFI/tunaos-live/initramfs.img\n"
        "}\n"
    )


def entry_paths(entry_text):
    """(kernel, [initrds]) paths from a linux/initrd entry."""
    kernel, initrds = None, []
    for line in entry_text.splitlines():
        key, _, value = line.partition(" ")
        if key == "linux":
            kernel = value.strip()
        elif key == "initrd":
            initrds.append(value.strip())
    return kernel, initrds


def main(argv):
    command, path, out_path = argv[1], argv[2], argv[3]
    text = Path(path).read_text()
    if command == "live-entry":
        result = live_entry(text, sys.argv[4:])
    elif command == "grubenv":
        result = grubenv(text, sys.argv[4])
    elif command == "loader-conf":
        result = loader_conf(text, sys.argv[4], sys.argv[5] if len(sys.argv) > 5 else "5")
    elif command == "ventoy-config":
        env = Path(argv[4]) if len(argv) > 4 else None
        result = ventoy_config(text, env.read_text() if env and env.is_file() else "")
    else:
        raise SystemExit(f"live-entry.py: unknown command {command}")
    Path(out_path).write_text(result)


if __name__ == "__main__":
    if len(sys.argv) < 4:
        raise SystemExit("usage: live-entry.py {live-entry|grubenv|loader-conf|ventoy-config} IN OUT [ARGS...]")
    main(sys.argv)
