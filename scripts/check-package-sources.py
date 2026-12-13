#!/usr/bin/env python3
"""Reject new package-source declarations outside system repos and Tideforge."""

from __future__ import annotations

import argparse
from collections import Counter
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import tunaos_config, tunaos_packages

FORBIDDEN_KEYS = {"copr", "ppa", "obs", "aur"}
ALLOWED_REPO_HOSTS = ("repo.tunaos.org", "tideforge.org")


# Signature checks switched off where a script or Containerfile adds a
# repository or installs a package. Matched against ADDED lines in PR diffs
# (so grandfathered sites stay migration inventory per PACKAGE-SOURCING.md
# §Enforcement while new ones fail), and against full files via
# `unsigned_script_file_errors` outside the explicit exemption inventory.
SCRIPT_PATHS = ("Containerfile", "build_scripts/")
UNSIGNED_PATTERNS = (
    ("zypper addrepo/modifyrepo with -G / --no-gpgcheck",
     re.compile(r"(?:\baddrepo\b|\bmodifyrepo\b|\bzypper\b[^|;&\n]*\b(?:ar|mr)\b)[^|;&\n]*\s(-[A-Za-z]*G[A-Za-z]*|--no-gpgcheck)(\s|$)")),
    ("zypper --no-gpgcheck", re.compile(r"--no-gpgcheck\b")),
    ("zypper --gpg-auto-import-keys", re.compile(r"--gpg-auto-import-keys\b")),
    ("pacman SigLevel Never/TrustAll", re.compile(r"SigLevel\b[^\n]*\b(Never|TrustAll)\b", re.I)),
    ("sed rewriting SigLevel", re.compile(r"sed\b[^\n]*SigLevel", re.I)),
    ("gpgcheck=0 / repo_gpgcheck=0", re.compile(r"\bgpgcheck\s*=\s*0\b")),
    ("dnf --nogpgcheck", re.compile(r"--nogpgcheck\b")),
    ("rpm --nosignature", re.compile(r"--nosignature\b")),
)
EXEMPT_MARKER = "package-source-exempt:"
EXEMPT_MARKER_RE = re.compile(r"package-source-exempt:\s*\S")

# Remaining legacy or digest-pinned sites on main that predate the gate
# (sailfin Containerfile.opensuse and build_scripts/overlay/cachyos.sh were
# fixed and are intentionally NOT in this inventory).
EXEMPT_SCRIPT_INVENTORY = {
    "build_scripts/10-base-packages.sh": "Rawhide RPM Fusion bootstrap gpgcheck=0 inventory",
    "build_scripts/desktop/install-desktop.sh": "Digest-pinned file:// gpgcheck=0 and legacy zypper refresh inventory",
    "build_scripts/lib/packages.sh": "Legacy zypper_retry/pkg_refresh --gpg-auto-import-keys inventory",
    "build_scripts/overlay/asahi.sh": "Experimental Asahi Arch/openSUSE bootstrap inventory",
    "build_scripts/overlay/overrides/nvidia/10-kernel-swap.sh": "Digest-pinned akmods_nvidia_open OCI stage (--nosignature)",
}


def _unsigned_line_error(path: str, lineno: int, text: str) -> str | None:
    if not path.startswith(SCRIPT_PATHS):
        return None
    if text.lstrip().startswith("#") or EXEMPT_MARKER_RE.search(text):
        return None
    for label, pattern in UNSIGNED_PATTERNS:
        if pattern.search(text):
            return (f"{path}:{lineno}: {label}; keep repositories signed "
                    f"(commit the key and pin it), see PACKAGE-SOURCING.md")
    return None


def unsigned_source_errors(diff: str) -> list[str]:
    """Lines a diff ADDS to a Containerfile or build script that disable signature checks.

    A line carrying `package-source-exempt: <reason>` is allowed; use it only
    for sources that stay verified another way (a digest-pinned file:// mount).
    A line the same diff also removes, with the same text, is a move and not an
    addition: #5666 moved two unchanged zypper refreshes from lib.sh into
    lib/packages.sh and failed this gate (lint run 50295917793). Each removed
    line covers one added copy, so a move that also duplicates still fails.
    """
    moved = Counter(line[1:].strip() for line in diff.splitlines()
                    if line.startswith("-") and not line.startswith("---"))
    errors: list[str] = []
    path = ""
    lineno = 0
    for line in diff.splitlines():
        if line.startswith("+++ "):
            path = line[4:].removeprefix("b/")
        elif line.startswith("@@"):
            match = re.search(r"\+(\d+)", line)
            lineno = int(match.group(1)) if match else 0
        elif line.startswith("+") and not line.startswith("+++"):
            text = line[1:]
            error = _unsigned_line_error(path, lineno, text)
            if error:
                if moved[text.strip()] > 0:
                    moved[text.strip()] -= 1
                else:
                    errors.append(error)
            lineno += 1
    return errors


def unsigned_script_file_errors(
    paths: list[Path],
    root: Path | None = None,
    exempt_paths: dict[str, str] | set[str] | frozenset[str] = (),
) -> list[str]:
    """Scan full Containerfile* and build_scripts/ files outside `exempt_paths`."""
    errors: list[str] = []
    exempt = set(exempt_paths)
    for path in paths:
        if "__pycache__" in path.parts or path.suffix == ".pyc":
            continue
        rel = path.relative_to(root).as_posix() if root else path.as_posix()
        if rel in exempt or not rel.startswith(SCRIPT_PATHS) or not path.is_file():
            continue
        raw = path.read_bytes()
        if b"\x00" in raw:
            continue
        for lineno, text in enumerate(raw.decode("utf-8", errors="replace").splitlines(), 1):
            error = _unsigned_line_error(rel, lineno, text)
            if error:
                errors.append(error)
    return errors


def added_script_lines(base: str) -> str:
    return subprocess.check_output(
        ["git", "diff", "-U0", "--no-color", f"{base}...HEAD", "--", "Containerfile*", "build_scripts"],
        text=True)


def changed_files(base: str) -> list[Path]:
    output = subprocess.check_output(["git", "diff", "--name-only", f"{base}...HEAD"], text=True)
    return [Path(line) for line in output.splitlines() if line]


def at_revision(base: str, path: Path) -> object | None:
    """The manifest as it was at `base`, or None if it did not exist there.

    None and an empty document are different answers and must stay that way:
    a manifest added by this diff has no baseline, so every source in it is
    new and all of them are reported.
    """
    try:
        blob = subprocess.check_output(
            ["git", "show", f"{base}:{path.as_posix()}"],
            text=True,
            stderr=subprocess.DEVNULL,
        )
    except subprocess.CalledProcessError:
        return None
    try:
        return yaml.safe_load(blob) or {}
    except yaml.YAMLError:
        # An unparseable baseline cannot exonerate anything; fall back to
        # reporting the whole file rather than silently passing it.
        return None


def violations(value: object, path: str = "") -> list[str]:
    found: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            key_path = f"{path}.{key}" if path else str(key)
            if str(key).lower() in FORBIDDEN_KEYS:
                found.append(f"{key_path}: {key} is not an approved package source")
            found.extend(violations(child, key_path))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.extend(violations(child, f"{path}[{index}]"))
    elif isinstance(value, str) and path.endswith(".baseurl"):
        host = urlparse(value).hostname or ""
        if value.startswith(("http://", "https://")) and host not in ALLOWED_REPO_HOSTS:
            found.append(f"{path}: external repository {value!r} is not approved")
    return found


def primary_profiles(text):
    document = tunaos_config.parse(text)
    return tunaos_packages.legacy_profiles({key: document[key] for key in ('package_groups', 'desktops')})


def baseline_profiles(base):
    try:
        source = subprocess.check_output(['git', 'show', f'{base}:tunaos.toml'], text=True,
                                         stderr=subprocess.DEVNULL)
        parsed = tunaos_config.parse(source, f'{base}:tunaos.toml')
        if 'desktops' in parsed:
            return primary_profiles(source)
    except subprocess.CalledProcessError:
        pass
    names = subprocess.check_output(['git', 'ls-tree', '-r', '--name-only', base,
                                     '--', 'manifests/desktops'], text=True).splitlines()
    return {Path(name).stem: at_revision(base, Path(name)) for name in names if name.endswith('.yaml')}


def source_inventory(profiles):
    """Source identity and native scope survive formatting and group expansion."""
    records = {}
    for profile, document in profiles.items():
        if not isinstance(document, dict):
            continue
        for family, policy in document.get('packages', {}).items():
            if not isinstance(policy, dict):
                continue
            for kind in ('copr', 'ppa', 'obs', 'aur', 'repos'):
                for record in policy.get(kind, []):
                    if not isinstance(record, dict):
                        record = {'repo': record}
                    external = any(isinstance(value, str) and value.startswith(('http://', 'https://'))
                                   and (urlparse(value).hostname or '') not in ALLOWED_REPO_HOSTS
                                   for key, value in record.items()
                                   if key in {'baseurl', 'url', 'uri', 'keyring_url'})
                    if kind not in FORBIDDEN_KEYS and not external:
                        continue
                    # Package selections are not new sources. Native scope and
                    # source/trust/options are, even if a record is renamed.
                    identity = {key: value for key, value in record.items() if key not in {'name', 'packages'}}
                    fingerprint = json.dumps([profile, family, kind, identity], sort_keys=True)
                    records[fingerprint] = f'{profile}.{family}.{kind}: unapproved source {identity}'
    return records


def primary_source_errors(path, base=None):
    current = source_inventory(primary_profiles(path.read_text()))
    previous = source_inventory(baseline_profiles(base)) if base else {}
    return [message for key, message in current.items() if key not in previous]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", help="base revision used to select changed manifests")
    parser.add_argument("--scan-scripts", action="store_true",
                        help="scan Containerfile* and build_scripts/ outside EXEMPT_SCRIPT_INVENTORY")
    parser.add_argument("files", nargs="*", type=Path)
    args = parser.parse_args()
    files = changed_files(args.base) if args.base and not args.files else args.files
    manifests = [path for path in files if path.parts[:1] == ("manifests",) and path.suffix in {".yaml", ".yml"}]
    errors: list[str] = []
    if Path('tunaos.toml') in files:
        try:
            errors.extend('tunaos.toml: ' + error for error in primary_source_errors(Path('tunaos.toml'), args.base))
        except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
            errors.append(f'tunaos.toml: cannot resolve package source policy: {error}')
    for path in manifests:
        if not path.exists() and Path('tunaos.toml') in files:
            continue
        try:
            document = yaml.safe_load(path.read_text()) or {}
        except (OSError, yaml.YAMLError) as error:
            errors.append(f"{path}: cannot parse YAML: {error}")
            continue
        found = violations(document)
        # Report what this change ADDED, not everything the file happens to
        # contain. PACKAGE-SOURCING.md §Enforcement is explicit about which
        # of the two this gate is: it "blocks new manifest changes that add
        # COPR, PPA, OBS, AUR, or an unapproved repository URL", and
        # "existing legacy declarations remain migration inventory until
        # their package is available in Tideforge or a documented allowlist
        # exception is approved". This module's own docstring says "new"
        # too. Neither was implemented: "new" was approximated as "present
        # in a file the diff touched", so ANY edit to a manifest carrying a
        # grandfathered source failed the gate.
        #
        # Measured: adding an unrelated `eln:` section to
        # manifests/desktops/gnome.yaml failed CI on
        # `packages.el10.copr` — the GNOME 50 EL10 backport, which has been
        # on main since before this script existed, carries its policy
        # exception in a comment beside it, and was NOT touched by that
        # diff. The gate could not tell "you added a COPR" from "you edited
        # a file that has one", which is the distinction it exists to make.
        #
        # Diffing parsed documents rather than raw lines is deliberate:
        # reformatting, re-indenting or moving an existing block must not
        # read as an addition, and a line-based diff would say it does.
        if args.base:
            baseline = at_revision(args.base, path)
            if baseline is not None:
                already = set(violations(baseline))
                found = [error for error in found if error not in already]
        errors.extend(f"{path}: {error}" for error in found)
    if args.base:
        try:
            errors.extend(unsigned_source_errors(added_script_lines(args.base)))
        except subprocess.CalledProcessError as error:
            errors.append(f"cannot diff Containerfiles and build scripts: {error}")
    if args.scan_scripts:
        root = Path.cwd()
        script_files = sorted(root.glob("Containerfile*")) + sorted((root / "build_scripts").rglob("*"))
        errors.extend(unsigned_script_file_errors(script_files, root=root, exempt_paths=EXEMPT_SCRIPT_INVENTORY))
    elif args.files and not args.base:
        errors.extend(unsigned_script_file_errors(args.files, exempt_paths=EXEMPT_SCRIPT_INVENTORY))
    if errors:
        print("Package source policy violations:", file=sys.stderr)
        print("\n".join(f"- {error}" for error in errors), file=sys.stderr)
        print("Build missing packages in Tideforge or use the base system repository; see PACKAGE-SOURCING.md.", file=sys.stderr)
        return 1
    print(f"Package source policy OK ({len(manifests)} changed manifest(s), "
          f"{int(Path('tunaos.toml') in files)} primary configuration checked).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
