"""#5817: a .packages artifact without io.tunaos.image.digest left parity
digest-unknown. fetch() must then take the digest from the registry's
<tag>-linux-amd64 platform image, so the result binds to the promoted digest.

Falsification: behavioural. The test runs fetch() against a stub oras whose
.packages manifest has no io.tunaos.image.digest annotation; without the
<tag>-linux-amd64 fallback the digest stays unknown and the test fails."""
import os
import subprocess
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DIGEST = "sha256:" + "ab" * 32
ARTIFACT = "sha256:" + "cd" * 32


def _run(tmp_path, annotated):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    oras = bin_dir / "oras"
    oras.write_text(textwrap.dedent(f"""\
        #!/usr/bin/env bash
        case "$1 $2" in
        "manifest fetch")
            for a in "$@"; do last="$a"; done
            if [[ "$last" == *-linux-amd64.packages ]]; then echo '{{"digest":"{ARTIFACT}"}}'
            elif [[ "$last" == *@* ]]; then
                if {str(annotated).lower()}; then echo '{{"annotations":{{"io.tunaos.image.digest":"{DIGEST}"}}}}'
                else echo '{{"annotations":{{}}}}'; fi
            else echo '{{"digest":"{DIGEST}"}}'; fi ;;
        pull*)
            out=""; while [[ $# -gt 0 ]]; do [[ "$1" == -o ]] && out="$2"; shift; done
            mkdir -p "$out"; printf 'a\\t1\\n' > "$out/packages-x.txt" ;;
        esac
        """))
    oras.chmod(0o755)
    cache = tmp_path / "cache"
    cache.mkdir()
    script = f"""
        set -euo pipefail
        sed -n '/^fetch() {{/,/^}}/p' {ROOT}/scripts/package-parity.sh > {tmp_path}/fetch.sh
        die() {{ echo "$*" >&2; exit 1; }}
        REGISTRY=ghcr.io/x CACHE={cache}
        published_name() {{ echo "$1:$2"; }}
        source {tmp_path}/fetch.sh
        fetch wolffish:kde >/dev/null
        cat {cache}/wolffish_kde.digest
    """
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"}
    return subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True)


def test_annotated_artifact_still_wins(tmp_path):
    r = _run(tmp_path, True)
    assert r.stdout.strip() == f"amd64={DIGEST}", r.stderr


def test_unannotated_artifact_falls_back_to_platform_image(tmp_path):
    r = _run(tmp_path, False)
    assert r.stdout.strip() == f"amd64={DIGEST}", r.stderr
