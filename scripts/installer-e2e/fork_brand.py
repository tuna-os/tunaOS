"""The brand of a fork on the installed system (#3474, branded-journey.yml).

The plan of scripts/branded-journey.py says what the fork and its update must
show. The harness reads it after the install, after `bootc upgrade` and after
`bootc rollback`. The pictures of those stages are for a person: this module
reads files, and does not judge the screen.
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path

# The host as the guest sees it through QEMU's user network.
HOST = "10.0.2.2"
SPLASH = "/usr/share/plymouth/themes/{theme}/acme-0001.png"
WALLPAPER = "/usr/share/backgrounds/tunaos/tunaos-default.jpg"


def read_command(expected):
    splash = shlex.quote(SPLASH.format(theme=expected["theme"]))
    package = shlex.quote(expected["package"])
    return (
        "echo home_url=$(. /usr/lib/os-release; echo \"$HOME_URL\"); "
        "echo theme=$(sed -n 's/^Theme=//p' /etc/plymouth/plymouthd.conf); "
        f"command -v {package} >/dev/null && echo package={package}; "
        f"echo splash_sha256=$(sha256sum {splash} | cut -d' ' -f1); "
        f"echo wallpaper_sha256=$(sha256sum {WALLPAPER} | cut -d' ' -f1); true"
    )


def check(root, expected):
    """{"status", "seen", "error"?} of the running system against EXPECTED."""
    _, out = root(read_command(expected))
    seen = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    seen = {key: seen.get(key, "") for key in expected}
    wrong = [f"{key} is {seen[key]!r}, expected {expected[key]!r}" for key in expected if seen[key] != expected[key]]
    record = {"status": "fail" if wrong else "pass", "seen": seen}
    if wrong:
        record["error"] = "the installed system does not show the brand of the fork: " + "; ".join(wrong)
    return record


def trust_registry(root, registry, certificate):
    """Let the guest reach the registry of this job. Raises RuntimeError.

    A real fork publishes to a registry that has a name in DNS and a public
    certificate. The one in the job has neither, so the test adds both.
    """
    if not re.fullmatch(r"[a-z0-9.-]+:[0-9]+", registry):
        raise RuntimeError(f"not a registry host and port: {registry!r}")
    folder = f"/etc/containers/certs.d/{registry}"
    rc, out = root(
        f"echo '{HOST} {registry.rsplit(':', 1)[0]}' >> /etc/hosts && mkdir -p {folder} && "
        f"printf %s {shlex.quote(Path(certificate).read_text())} > {folder}/ca.crt && "
        "{ ! command -v restorecon >/dev/null || restorecon -R /etc/hosts /etc/containers/certs.d; }"
    )
    if rc != 0:
        raise RuntimeError(f"the guest could not be told about {registry}: {out[-500:]}")
