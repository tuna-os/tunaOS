#!/usr/bin/env python3
"""Real-image-build check of protected package removal (RFC 017, #6677).

For one variant (yellowfin: dnf, grouper: apt) this builds two images FROM the
local stock base through the real build path, build_scripts/30-image-packages.sh
with build_scripts mounted at /run/context/build_scripts. Each build reads a
temporary copy of build_scripts whose image-packages.tsv holds the `remove`
rows; the committed tsv, tunaos.toml and REMOVAL_ADMISSION are never touched.

  safe       removes a package nothing depends on. The build must succeed and
             the image must carry usr/share/tunaos/package-removal.tsv naming it.
  protected  requests an installed protected package. The build must fail with
             `::error::protected`. Any other code fails the leg.

Usage: removal-build-check.py <variant> <base-image> <log-dir>
Needs podman and the stock base image in local storage. Nothing is pushed.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECEIPT = "usr/share/tunaos/package-removal.tsv"
ERROR_CODE = re.compile(r"::error::([a-z][a-z-]*):")

# manager, package that nothing depends on, protected package (owner of /usr/bin/bootc)
CELLS = {
    "yellowfin": {"manager": "dnf", "safe": "tree", "protected": "bootc"},
    "grouper": {"manager": "apt", "safe": "tree", "protected": "bootc"},
}

CONTAINERFILE = """\
FROM {base}
{prepare}RUN --mount=type=tmpfs,dst=/tmp \\
    --mount=type=bind,source=build_scripts,target=/run/context/build_scripts \\
    /run/context/build_scripts/30-image-packages.sh
"""

# Containerfile.ubuntu ends its base stage with build_scripts/bootc/finalize.sh ->
# mount-system.sh, which runs `rm -rf /var` and recreates only /var/lib/dpkg and
# /var/tmp. pkg_refresh (`apt-get update`) does not create apt's state directories
# as pkg_install does, so a derived build FROM that image would stop at
# "repository metadata refresh failed" before reaching the removal. Recreate them
# here, in the harness; no build script or protection changes.
APT_STATE = "RUN mkdir -p /var/lib/apt/lists/partial /var/cache/apt/archives/partial /var/log/apt\n"


def containerfile(base: str, manager: str) -> str:
    """The derived image's Containerfile: the real 30-image-packages.sh step over `base`."""
    return CONTAINERFILE.format(base=base, prepare=APT_STATE if manager == "apt" else "")


def error_codes(log: str) -> list[str]:
    """Every `::error::<code>:` refusal code in a build log, in order."""
    return ERROR_CODE.findall(log)


def judge_safe(rc: int, receipt: str | None, package: str) -> str | None:
    """None when the safe case passed, else the reason it did not."""
    if rc != 0:
        return f"the safe build failed (exit {rc})"
    if not receipt:
        return f"the image has no {RECEIPT}"
    if not any(line.split("\t") == ["removed", package] for line in receipt.splitlines()):
        return f"{RECEIPT} does not name {package}"
    return None


def judge_protected(rc: int, log: str) -> str | None:
    """None when every refusal code in the failed build is `protected`, else the reason it did not."""
    if rc == 0:
        return "the protected build succeeded; the protected package was removed"
    codes = error_codes(log)
    if codes and all(code == "protected" for code in codes):
        return None
    return (
        f"the protected build failed with {', '.join(codes) or 'no ::error:: code'}, not only protected"
    )


def rows(cell: dict, variant: str, kinds: list[tuple[str, str]]) -> str:
    return "".join(f"{variant}\t{cell['manager']}\t{kind}\t{name}\n" for kind, name in kinds)


def build(context: Path, image: str, base: str, manager: str, log: Path) -> int:
    containerfile_path = context / "Containerfile"
    containerfile_path.write_text(containerfile(base, manager))
    proc = subprocess.run(
        [
            "podman",
            "build",
            "--pull=never",
            # The bind-mounted build_scripts are not in the RUN cache key, so a
            # cached safe layer would let the protected build skip the script.
            "--no-cache",
            "-f",
            str(containerfile_path),
            "-t",
            image,
            str(context),
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )
    log.write_text(proc.stdout)
    sys.stdout.write(proc.stdout)
    return proc.returncode


def read_receipt(image: str) -> str | None:
    proc = subprocess.run(
        ["podman", "run", "--rm", "--entrypoint", "cat", image, f"/{RECEIPT}"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.stdout if proc.returncode == 0 else None


def stage(variant: str, kinds: list[tuple[str, str]], work: Path) -> Path:
    """A build context whose build_scripts carries only this case's tsv rows."""
    context = work / "context"
    if context.exists():
        shutil.rmtree(context)
    shutil.copytree(ROOT / "build_scripts", context / "build_scripts", symlinks=True)
    tsv = context / "build_scripts/lib/image-packages.tsv"
    tsv.write_text(rows(CELLS[variant], variant, kinds))
    return context


def main(argv: list[str]) -> int:
    if len(argv) != 4 or argv[1] not in CELLS:
        print(__doc__, file=sys.stderr)
        return 2
    variant, base, log_dir = argv[1], argv[2], Path(argv[3])
    cell = CELLS[variant]
    log_dir.mkdir(parents=True, exist_ok=True)
    failures = []
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)

        # The add row installs the package when the base lacks it; the removal
        # then runs last, as in a real build.
        context = stage(variant, [("add", cell["safe"]), ("remove", cell["safe"])], work)
        image = f"localhost/removal-check-{variant}:safe"
        rc = build(context, image, base, cell["manager"], log_dir / "safe.log")
        reason = judge_safe(rc, read_receipt(image) if rc == 0 else None, cell["safe"])
        print(f"removal-check {variant} safe: exit {rc}: {reason or 'pass'}")
        if reason:
            failures.append(f"safe: {reason}")

        context = stage(variant, [("remove", cell["protected"])], work)
        image = f"localhost/removal-check-{variant}:protected"
        rc = build(context, image, base, cell["manager"], log_dir / "protected.log")
        log = (log_dir / "protected.log").read_text()
        reason = judge_protected(rc, log)
        print(
            f"removal-check {variant} protected: exit {rc}, codes {error_codes(log)}: {reason or 'pass'}"
        )
        if reason:
            failures.append(f"protected: {reason}")
    for failure in failures:
        print(f"::error::removal-check {variant} {failure}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
