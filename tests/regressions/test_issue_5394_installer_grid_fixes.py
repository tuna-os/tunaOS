"""tunaOS#5394 regression guards for Image Installer scheduled failures (run 48900317732).

Three defects in this repository surfaced in run 48900317732:
1. Wolfi bases (`wolffish:kde`) ship no `/etc/skel`; `fishermand` writes
   `C /home/tester 0700 tester tester - /etc/skel`, which `systemd-tmpfiles`
   skips with ENOENT (`ls: cannot access '/var/home/tester'`, `sddm-helper
   exited with 3`). `ostree-layout.sh` must ensure `${R}/etc/skel` exists.
2. `verify-branding.sh`'s `companion()` only recognized `_OK` and `_FAIL`, so
   `verify-dms-greeter` emitting `TUNAOS_DMS_GREETER_SKIP ...` with exit 0 was
   recorded as `fail` (`TUNAOS_BRANDING_FAIL`).
3. `run_e2e.walk_ocr(..., tpm=True)` fell through to the `("Passphrase",)` field
   match and clicked the Passphrase radio row when TPM was already active on
   niri's Encryption page (no `Enter passphrase` placeholders on screen).

Falsification: behavioural — runs `ostree-layout.sh` on a Wolfi-shaped root
without `/etc/skel`, runs `verify-branding.sh`'s `companion()` against a stub
emitting `TUNAOS_DMS_GREETER_SKIP` and exit 0, and drives `run_e2e.walk_ocr`
with an OCR page representing niri's already-selected TPM state. All three
fail on the unfixed tree.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "scripts" / "installer-e2e") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts" / "installer-e2e"))

import ocr_fallback  # noqa: E402
import run_e2e  # noqa: E402


def test_ostree_layout_creates_etc_skel_for_wolfi_roots(tmp_path):
    """Minimal bases without /etc/skel must get one from ostree-layout.sh."""
    root = tmp_path / "root"
    for d in ("usr/lib/ostree", "usr/bin", "etc", "var"):
        (root / d).mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        ["bash", str(ROOT / "build_scripts" / "bootc" / "ostree-layout.sh")],
        env={**os.environ, "TUNAOS_SYSROOT": str(root)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr
    assert (root / "etc" / "skel").is_dir()


def test_verify_branding_companion_accepts_skip_marker_on_zero_exit(tmp_path):
    """companion() in verify-branding.sh must record *_SKIP + rc=0 as skip."""
    stub_dir = tmp_path / "bin"
    stub_dir.mkdir()
    checker = stub_dir / "verify-dms-greeter"
    checker.write_text(
        "#!/usr/bin/env bash\n"
        "echo 'TUNAOS_DMS_GREETER_SKIP variant=sailfin reason=greeter-not-dms greeter=greetd mode=runtime'\n"
    )
    checker.chmod(0o755)
    script = f"""
set -euo pipefail
variant=sailfin
desktop=niri
TUNAOS_BRANDING_ROOT="{tmp_path}"
source "{ROOT / 'build_scripts' / 'checks' / 'verify-branding-runtime.sh'}"
here="{stub_dir}"
eval "$(sed -n '/^companion()/,/^}}/p' "{ROOT / 'build_scripts' / 'checks' / 'verify-branding.sh'}")"
companion desktop.niri.greeter verify-dms-greeter TUNAOS_DMS_GREETER_OK
echo "status=${{BRANDING_CHECK_STATUS[desktop.niri.greeter]:-unset}}"
"""
    res = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr
    assert "status=skip" in res.stdout


def test_walk_ocr_keeps_already_selected_tpm_on_niri_encryption(monkeypatch):
    """walk_ocr(..., tpm=True) must not click Passphrase when no placeholders show."""
    row = "5\t1\t1\t1\t1\t{n}\t{x}\t{y}\t60\t20\t90\t{text}"

    def page(*words):
        return ocr_fallback.parse_tsv(
            "header\n" + "\n".join(row.format(n=i, x=x, y=y, text=t) for i, (t, x, y) in enumerate(words))
        )

    encryption = page(
        ("Step", 86, 236), ("5", 166, 236), ("of", 196, 236), ("11", 236, 236),
        ("-", 276, 244), ("Encryption", 296, 236),
        ("Passphrase", 118, 450),
    )
    installing = page(
        ("Step", 86, 236), ("8", 166, 236), ("of", 196, 236), ("11", 236, 236),
        ("-", 276, 244), ("Installing", 296, 236),
    )
    pages = iter([encryption, installing])
    clicks = []

    class FakeQmp:
        def run(self, *commands):
            clicks.append(commands)

        def send_keys(self, *_k):
            raise AssertionError("walk_ocr should not type a passphrase when TPM is active")

    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)
    monkeypatch.setattr(ocr_fallback, "words", lambda _png: next(pages))
    monkeypatch.setattr(ocr_fallback, "raw_rgb", lambda _png: b"")
    monkeypatch.setattr(ocr_fallback, "accent_button", lambda *_a: (1189, 696))

    run_e2e.walk_ocr(lambda _name: "x.png", FakeQmp(), {}, tpm=True)
    assert len(clicks) == 1
