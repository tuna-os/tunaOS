"""tunaOS#5816: a marker-only `.packages` artifact must not leave a cell unmeasured.

flounder-sid's artifacts carry `# NO PACKAGE DATABASE IN IMAGE` (#5643), so
`--audit` recorded "unmeasured" for flounder-sid gnome/kde/xfce although the
images have a dpkg database. fetch() now queries the image when the artifact
names no package. Behavioural: fake oras publishes the marker, fake podman
answers the package list.

Falsification: behavioural — without the query_image fallback in fetch(), the
marker file is returned unchanged and the first test sees the marker, not the
package list.
"""

import os
import stat
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "package-parity.sh"


def _exe(path: Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def _run(tmp_path, podman_output):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    _exe(bindir / "oras", """#!/bin/sh
if [ "$1" = pull ]; then
  while [ $# -gt 0 ]; do [ "$1" = -o ] && out="$2"; shift; done
  mkdir -p "$out"; printf '# NO PACKAGE DATABASE IN IMAGE\\n' > "$out/packages-x.txt"
  exit 0
fi
exit 1
""")
    _exe(bindir / "podman", f"#!/bin/sh\nprintf '{podman_output}'\n")
    env = {**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}",
           "XDG_CACHE_HOME": str(tmp_path / "cache"), "HOME": str(tmp_path),
           "TUNA_REGISTRY": "registry.invalid/x"}
    return subprocess.run(
        ["bash", "-c", f'source <(sed -n "/^fetch()/,/^}}/p;/^CACHE=/p;/^REGISTRY=/p;/^die()/,/^}}/p;/^query_image()/,/^}}/p" {SCRIPT}); '
         'published_name() { echo "$1:$2"; }; platform_manifest_digest() { return 1; }; mkdir -p "$CACHE"; f=$(fetch flounder-sid:gnome); cat "$f"'],
        env=env, capture_output=True, text=True,
    )


def test_marker_only_artifact_falls_back_to_the_image(tmp_path):
    r = _run(tmp_path, "bash\\t5.2\\ndpkg\\t1.22\\n")
    assert r.stdout.splitlines() == ["bash\t5.2", "dpkg\t1.22"], r.stderr


def test_marker_stays_when_the_image_answers_nothing(tmp_path):
    r = _run(tmp_path, "")
    assert r.returncode == 0 and r.stdout.startswith("# NO PACKAGE DATABASE"), r.stderr
