"""tunaOS#5840: parity must read a variant's published ref, not its id.

flounder-sid publishes as flounder:<flavor>-sid (publish_name, tag_suffix).
package-parity.sh read flounder-sid:<flavor>, a repository last pushed on
2026-07-13 with no .packages artifact, so flounder-sid gnome/kde/xfce parity
stayed unmeasured. On 2026-12-26 flounder:{gnome,kde,xfce}-sid carried
artifacts whose io.tunaos.image.digest equalled each cell's promoted digest.

Falsification: behavioural. The stub oras serves artifacts only at the
published refs; with fetch() reading <variant>:<flavor> the pull fails and no
list or digest is written.
"""

import os
import subprocess
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DIGEST = "sha256:" + "ab" * 32
ARTIFACT = "sha256:" + "cd" * 32


@pytest.mark.parametrize(
    ("cell", "published"),
    [
        ("flounder-sid:gnome", "flounder:gnome-sid"),
        ("flounder-sid:base", "flounder:base-sid"),
        ("bonito-rawhide:kde", "bonito:kde-rawhide"),
        ("wolffish:kde", "wolffish:kde"),
    ],
)
def test_parity_reads_the_published_ref(tmp_path, cell, published):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    artifact = f"registry.invalid/x/{published}-linux-amd64.packages"
    oras = bin_dir / "oras"
    oras.write_text(textwrap.dedent(f"""\
        #!/usr/bin/env bash
        case "$1" in
        manifest)
            for a in "$@"; do last="$a"; done
            case "$last" in
            "{artifact}") echo '{{"digest":"{ARTIFACT}"}}' ;;
            *@{ARTIFACT}) echo '{{"annotations":{{"io.tunaos.image.digest":"{DIGEST}"}}}}' ;;
            *) exit 1 ;;
            esac ;;
        pull)
            [[ "$2" == *@{ARTIFACT} ]] || exit 1
            while [[ $# -gt 0 ]]; do [[ "$1" == -o ]] && out="$2"; shift; done
            mkdir -p "$out"; printf 'bash\\t5.2\\n' > "$out/packages-x.txt" ;;
        esac
        """))
    oras.chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}",
           "XDG_CACHE_HOME": str(tmp_path / "cache"),
           "TUNA_REGISTRY": "registry.invalid/x", "PODMAN": "false"}
    r = subprocess.run(
        [str(ROOT / "scripts/package-parity.sh"), cell, cell],
        env=env, capture_output=True, text=True,
    )
    assert r.returncode == 0, r.stderr
    cached = tmp_path / "cache/tuna-parity" / cell.replace(":", "_")
    assert cached.with_suffix(".txt").read_text() == "bash\t5.2\n"
    assert cached.with_suffix(".digest").read_text() == f"amd64={DIGEST}\n"
