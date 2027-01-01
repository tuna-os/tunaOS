#!/usr/bin/env python3
"""Print the Flatpaks an image declares, one "ID BRANCH REMOTE" line each (#6621).

Usage: image-set.py ROOTFS --arch ARCH --remote LABEL=NAME [--remote ...] --apps-out FILE

For a cell with `flatpak_set = "image"`. ROOTFS is the unpacked root of the
image. The set comes from its /usr/share/flatpak/preinstall.d and
/etc/flatpak/preinstall.d, with the rules of flatpak-preinstall(1): /etc
follows /usr, a later key wins, Branch defaults to master, and Install=false
drops the ref. Runtimes are printed too, because the first boot of the
installed system would otherwise download them.

A declaration names no remote, so each ref is looked up in the remotes given,
in order; NAME is the remote in the Flatpak installation that is set up
already (FLATPAK_SYSTEM_DIR), LABEL is what the output calls it.
A ref that no remote carries fails on x86_64. On another architecture it is
printed with the first remote, and install-apps.sh skips it and names it.

--apps-out gets the "ID BRANCH" lines of the apps alone, which
check-flatpak-medium.py --declared compares with the store.

Exit 1 when the declaration is empty, unreadable or not published.
"""

import argparse
import configparser
import subprocess
import sys
from pathlib import Path

DIRECTORIES = ("usr/share/flatpak/preinstall.d", "etc/flatpak/preinstall.d")
SECTION_PREFIX = "Flatpak Preinstall "


class SetError(ValueError):
    """The image's declaration cannot be used."""


def declared(rootfs):
    """{id: {"branch", "runtime", "install"}} from the image's preinstall.d files."""
    refs = {}
    for directory in DIRECTORIES:
        for path in sorted((Path(rootfs) / directory).glob("*.preinstall")):
            # A link to /dev/null masks a file; it also must not be followed
            # out of ROOTFS.
            if path.is_symlink() and str(path.readlink()) == "/dev/null":
                continue
            parser = configparser.RawConfigParser(strict=False)
            parser.optionxform = str
            try:
                parser.read_string(path.read_text())
                for section in parser.sections():
                    name = section.removeprefix(SECTION_PREFIX).strip()
                    if not section.startswith(SECTION_PREFIX) or not name:
                        continue
                    ref = refs.setdefault(name, {"branch": "master", "runtime": False, "install": True})
                    ref["branch"] = parser.get(section, "Branch", fallback=ref["branch"]).strip()
                    ref["runtime"] = parser.getboolean(section, "IsRuntime", fallback=ref["runtime"])
                    ref["install"] = parser.getboolean(section, "Install", fallback=ref["install"])
            except (OSError, ValueError, configparser.Error) as err:
                raise SetError(f"cannot read {path}: {err}") from err
    refs = {name: ref for name, ref in refs.items() if ref["install"]}
    if all(ref["runtime"] for ref in refs.values()):
        raise SetError(f"no app is declared in {' or '.join(DIRECTORIES)} of {rootfs}")
    return refs


def published(remote):
    """{(id, branch)} that a configured remote carries for this architecture."""
    command = ["flatpak", "remote-ls", "--system", "--all", "--columns=application:f,branch:f", remote]
    done = subprocess.run(command, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if done.returncode:
        raise SetError(f"cannot list the remote {remote}: {done.stderr.strip()}")
    return {tuple(line.split()) for line in done.stdout.splitlines() if line.strip()}


def resolve(refs, remotes, arch):
    """[(id, branch, label)] with the first remote that carries each ref."""
    carried = [(label, published(name)) for label, name in remotes]
    lines, missing = [], []
    for name, ref in refs.items():
        label = next((label for label, found in carried if (name, ref["branch"]) in found), None)
        if label is None:
            missing.append(f"{name}//{ref['branch']}")
            label = remotes[0][0]
        lines.append((name, ref["branch"], label))
    if missing and arch == "x86_64":
        names = ", ".join(label for label, _ in remotes)
        raise SetError(f"declared by the image but published on none of {names}: {', '.join(missing)}")
    return lines


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("rootfs", type=Path)
    parser.add_argument("--arch", required=True)
    parser.add_argument("--remote", action="append", required=True, metavar="LABEL=NAME")
    parser.add_argument("--apps-out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        refs = declared(args.rootfs)
        lines = resolve(refs, [tuple(remote.split("=", 1)) for remote in args.remote], args.arch)
    except SetError as err:
        print(f"image-set: {err}", file=sys.stderr)
        return 1
    args.apps_out.write_text(
        "".join(f"{name} {ref['branch']}\n" for name, ref in refs.items() if not ref["runtime"])
    )
    for line in lines:
        print(*line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
