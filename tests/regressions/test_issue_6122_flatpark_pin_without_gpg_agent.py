"""tunaOS#6122 (PR #6144): flounder-sid:tuna stopped with exit status 2.

Debian installs `gpg` without `gpg-agent` under --no-install-recommends.
There `gpg --import` of a public key exits 2 unless it gets --no-autostart,
so flatpakrepo-pin.sh ended the build without a message. Reproduced with
sid's gpg 2.4.9-10; the stub below gives the host gpg the same absent agent.

Falsification: structural -- remove --no-autostart from the import in
build_scripts/lib/flatpakrepo-pin.sh, and the test fails with status 2.
"""

import base64
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PIN = ROOT / "build_scripts/lib/flatpakrepo-pin.sh"


def test_the_key_pin_works_without_gpg_agent(tmp_path):
    gpg = shutil.which("gpg")
    home = tmp_path / "gnupg"
    home.mkdir(mode=0o700)
    env = {**os.environ, "GNUPGHOME": str(home)}

    def run(*args):
        return subprocess.run([gpg, "--batch", *args], env=env, check=True, capture_output=True).stdout

    run("--passphrase", "", "--quick-gen-key", "Test <t@example.org>", "ed25519", "sign", "never")
    fingerprint = next(line.split(":")[9] for line in run("--with-colons", "--list-keys").decode().splitlines()
                       if line.startswith("fpr:"))
    descriptor = tmp_path / "flatpark.flatpakrepo"
    descriptor.write_text("[Flatpak Repo]\nGPGKey=" + base64.b64encode(run("--export")).decode() + "\n")

    stub = tmp_path / "bin/gpg"
    stub.parent.mkdir()
    stub.write_text(f'#!/bin/sh\nexec "{gpg}" --agent-program /nonexistent "$@"\n')
    stub.chmod(0o755)
    result = subprocess.run(["bash", str(PIN), str(descriptor), fingerprint], text=True, capture_output=True,
                            env={**os.environ, "PATH": f"{stub.parent}:{os.environ['PATH']}"})

    assert result.returncode == 0, result.stderr
    assert "GPGKey=" in descriptor.read_text()
