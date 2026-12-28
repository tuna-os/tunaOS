"""tunaOS#6090: one HTTP 503 from GitHub failed a whole KDE image build.

`kcm-ublue.sh` fetched the oversteer udev rules without a curl retry, so the
`canary bonito:kde` cell on PR #6204 failed with `curl: (22) ... 503` on each
of its three build attempts.

Falsification: behavioural. The test runs the script's download block against a
server that answers 503 to each first request; with `kcm-ublue.sh` reverted to
curl calls without `--retry`, both tests go red.
"""

from __future__ import annotations

import os
import re
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar

ROOT = Path(__file__).resolve().parents[2]
KCM_SCRIPT = ROOT / "build_scripts" / "desktop" / "kcm-ublue.sh"


class _FirstRequestFails(BaseHTTPRequestHandler):
    seen: ClassVar[set[str]] = set()

    def do_GET(self):
        first = self.path not in self.seen
        self.seen.add(self.path)
        self.send_response(503 if first else 200)
        self.send_header("Content-Length", "0" if first else "5")
        self.end_headers()
        if not first:
            self.wfile.write(b"rule\n")

    def log_message(self, *args):
        pass


def test_oversteer_rules_survive_a_503(tmp_path):
    script = KCM_SCRIPT.read_text(encoding="utf-8")
    block = script[
        script.index("OVERSTEER_RULES=(") : script.index('echo "oversteer udev rules installed."')
    ]

    server = ThreadingHTTPServer(("127.0.0.1", 0), _FirstRequestFails)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        block = block.replace(
            "https://raw.githubusercontent.com",
            f"http://127.0.0.1:{server.server_port}",
        )
        result = subprocess.run(
            ["bash", "-euo", "pipefail", "-c", block],
            check=False,
            env={
                **os.environ,
                "no_proxy": "127.0.0.1",
                "OVERSTEER_REF": "0" * 40,
                "OVERSTEER_UDEV_DIR": str(tmp_path),
            },
            capture_output=True,
            text=True,
            timeout=60,
        )
    finally:
        server.shutdown()
        server.server_close()

    assert result.returncode == 0, result.stderr
    assert len(list(tmp_path.glob("*.rules"))) == 3


def test_every_download_in_kcm_ublue_retries():
    script = KCM_SCRIPT.read_text(encoding="utf-8")
    calls = re.findall(r"^\s*(?:if )?(curl .*)$", script, re.MULTILINE)
    assert len(calls) == 3
    assert [c for c in calls if "--retry " not in c] == []
