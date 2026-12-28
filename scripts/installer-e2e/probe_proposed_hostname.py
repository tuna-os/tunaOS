#!/usr/bin/env python3
"""Ask the installer in the live session which hostname it proposes (#5533).

Usage: probe_proposed_hostname.py <variant> <flavor> <out-dir>

Runs Systeminfo.generate_hostname() inside the installer's Flatpak, over the
smoke VM's SSH port, and writes proposed-hostname-<flavor>.json. The disk page
seeds its Hostname field from this function. It does not read the screen.
On any failure it writes no file and exits 1; it never supplies a value.
"""

import json
import subprocess
import sys
from pathlib import Path

from check_proposed_hostname import PROBE_NAME, log
from proposed_hostname import VALUE_RE, classify

MARKER = "TUNAOS_PROPOSED_HOSTNAME="
TIMEOUT = 180

# Runs in the Flatpak. Only the launcher knows where the package is installed.
PROGRAM = f"""
import re, sys
with open("/app/bin/bootc-installer", encoding="utf-8") as launcher:
    found = re.search(r"^pkgdatadir\\s*=\\s*(['\\"])(.+?)\\1", launcher.read(), re.MULTILINE)
if not found:
    sys.exit("no pkgdatadir line in the installer launcher")
sys.path.insert(0, found.group(2))
from bootc_installer.core.system import Systeminfo
value = Systeminfo.generate_hostname()
print("\\n{MARKER}" + value, flush=True)
"""

# The remote timeout is the shorter one, so the guest process stops too.
REMOTE = (
    'echo "product_name: $(cat /sys/devices/virtual/dmi/id/product_name)"; '
    "timeout 120 flatpak run --command=python3 org.bootcinstaller.Installer -"
)
SSH = [
    "sshpass", "-p", "live", "ssh", "-p", "2222",
    "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null",
    "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=20",
    "liveuser@127.0.0.1", REMOTE,
]


def parse(stdout):
    """The hostname on the one marker line, or None."""
    values = [ln[len(MARKER):].strip() for ln in stdout.splitlines() if ln.startswith(MARKER)]
    if len(values) != 1 or not VALUE_RE.fullmatch(values[0]):
        return None
    return values[0]


def _text(output):
    """TimeoutExpired carries bytes or None, even in text mode."""
    return output.decode("utf-8", "replace") if isinstance(output, bytes) else output or ""


def main(variant, flavor, directory):
    try:
        result = subprocess.run(SSH, input=PROGRAM, capture_output=True, encoding="utf-8",
                                errors="replace", timeout=TIMEOUT, check=False)
        stdout, stderr, status = result.stdout, result.stderr, f"exit status {result.returncode}"
        value = parse(stdout) if result.returncode == 0 else None
    except subprocess.TimeoutExpired as error:
        stdout, stderr, status = _text(error.stdout), _text(error.stderr), "timeout"
        value = None
    except OSError as error:
        stdout, stderr, status, value = "", str(error), "not started", None
    for line in stdout.splitlines()[-20:]:
        log(line)
    if value is None:
        for line in stderr.splitlines()[-20:]:
            log(line)
        print(f"::warning::the installer gave no hostname ({status})")
        return 1
    report = {"variant": variant, "value": value, "classification": classify(value, variant),
              "source": "installer-code"}
    (Path(directory) / PROBE_NAME.format(flavor=flavor)).write_text(
        json.dumps(report) + "\n", encoding="utf-8")
    print(f"installer code proposes {value} ({report['classification']})")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    sys.exit(main(*sys.argv[1:]))
