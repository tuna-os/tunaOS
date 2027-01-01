"""tunaOS#5266: the build fails for a Flatpak remote with no signature requirement.

With TUNAOS_FLATPAK_SIGNATURE_MODE unset, the real gate rejects an unsigned
remote and accepts the signed flathub and FlatPark drop-ins.

Falsification: behavioural. The test runs the real gate on an unsigned `oci+`
remote; a gate that only warns by default exits 0 and the test is red.
"""

import base64
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHECK = ROOT / "build_scripts/checks/verify-flatpak-remotes.sh"
FLATHUB = ROOT / "build_scripts/lib/flathub.flatpakrepo"


def signed_root(tmp_path):
    """A fixture root with the flathub and FlatPark drop-ins, and its identity adapter."""
    remotes = tmp_path / "root/etc/flatpak/remotes.d"
    remotes.mkdir(parents=True)
    shutil.copy2(FLATHUB, remotes / "flathub.flatpakrepo")

    home = tmp_path / "gnupg"
    home.mkdir(mode=0o700)
    gpg = ["gpg", "--batch", "--homedir", str(home)]
    subprocess.run([*gpg, "--passphrase", "", "--quick-gen-key", "FlatPark Test <t@example.org>",
                    "ed25519", "sign", "never"], check=True, capture_output=True)
    listing = subprocess.run([*gpg, "--with-colons", "--list-keys"], check=True, text=True,
                             capture_output=True).stdout
    fingerprint = next(line.split(":")[9] for line in listing.splitlines() if line.startswith("fpr:"))
    key = subprocess.run([*gpg, "--export"], check=True, capture_output=True).stdout
    (remotes / "flatpark.flatpakrepo").write_text(
        "[Flatpak Repo]\nUrl=https://dl.flatpark.org/\nGPGKey=" + base64.b64encode(key).decode() + "\n")

    identity = tmp_path / "identity.env"
    identity.write_text(
        "TUNAOS_FLATPAK_REMOTE_URL=https://acme.example/flatpak/acme.flatpakrepo\n"
        "TUNAOS_FLATPARK_REMOTE_URL=https://dl.flatpark.org/flatpark.flatpakrepo\n"
        f"TUNAOS_FLATPARK_GPG_FINGERPRINT={fingerprint}\n")
    return tmp_path / "root", identity


def gate(root, identity):
    env = {k: v for k, v in os.environ.items() if k != "TUNAOS_FLATPAK_SIGNATURE_MODE"}
    env.update(TUNAOS_FLATPAK_CHECK_ROOT=str(root), TUNAOS_IDENTITY_ENV=str(identity))
    return subprocess.run(["bash", str(CHECK)], env=env, text=True, capture_output=True)


def test_signed_flathub_and_flatpark_pass_by_default(tmp_path):
    result = gate(*signed_root(tmp_path))
    assert result.returncode == 0, result.stderr
    assert "TUNAOS_FLATPAK_REMOTES_OK" in result.stdout


def test_unsigned_remote_fails_by_default(tmp_path):
    root, identity = signed_root(tmp_path)
    (root / "etc/flatpak/remotes.d/tuna-os.flatpakrepo").write_text(
        "[Flatpak Repo]\nUrl=oci+https://acme.example/flatpak\n")
    result = gate(root, identity)
    assert result.returncode != 0
    assert "remote 'tuna-os'" in result.stderr
    assert "TUNAOS_FLATPAK_REMOTES_FAIL" in result.stdout
