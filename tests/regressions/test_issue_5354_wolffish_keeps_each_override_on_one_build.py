"""tunaOS#5354: wolffish:cosmic mixed two mesa builds, so cosmic-comp had no EGL.

image-installer runs 48546032680 and 48550725203 (wolffish:cosmic) failed live
boot on both lanes. cosmic-comp logged "Unable to find suitable EGL platform",
"Failed to initialize software EGL renderer" and "Backend initialized without
output", then exited 1. The image (build-wolffish run 48481433614) had
mesa-egl and mesa-gbm 26.3.2-r0 from Wolfi beside mesa and mesa-libgallium
26.3.1-r2 from wolfi-packages, which overrides Wolfi's mesa. Wolfi's
libEGL_mesa needs libgallium-26.3.2.so, and the image had only
libgallium-26.3.1.so. The same `apk add` in wolfi-base with the pinned
wolfi-packages repository reproduces the mix.

build_scripts/desktop/apk-one-build-per-origin.sh moves every package of an
overridden origin to the version of the origin's own package, and fails if
two versions remain. The desktop stage of Containerfile.wolfi runs it while
both repositories are configured.

Falsification: drop the call, or make the script skip the pins, and a test fails.
"""

import gzip
import io
import os
import re
import subprocess
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "build_scripts" / "desktop" / "apk-one-build-per-origin.sh"

# What `apk add mesa mesa-egl mesa-gbm mesa-vulkan-intel` installed with both repositories.
MIXED = {
    "mesa": "26.3.1-r2", "mesa-libgallium": "26.3.1-r2", "mesa-vulkan-intel": "26.3.1-r2",
    "mesa-egl": "26.3.2-r0", "mesa-gbm": "26.3.2-r0",
    # Wolfi's own base mixes some origins; the script must leave them alone.
    "heimdal": "7.8.0-r53", "heimdal-libs": "7.8.0-r56",
}
ORIGIN = {"heimdal-libs": "heimdal"}

# A fake apk that applies `name=version` pins to the database.
FAKE_APK = r"""#!/bin/sh
shift  # add
[ "$1" = --no-cache ] && shift
for pin in "$@"; do
  name=${pin%%=*}; ver=${pin#*=}
  awk -v n="$name" -v v="$ver" '/^P:/{p=substr($0,3)} /^V:/{if (p == n) $0 = "V:" v} {print}' "$APK_DB" > "$APK_DB.new"
  mv "$APK_DB.new" "$APK_DB"
done
echo "$@" >> "$APK_LOG"
"""


def _db(packages: dict[str, str]) -> str:
    return "".join(
        f"P:{name}\nV:{ver}\no:{ORIGIN.get(name, 'mesa' if name.startswith('mesa') else name)}\n\n"
        for name, ver in packages.items())


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repository"
    (repo / os.uname().machine).mkdir(parents=True)
    index = b"P:mesa\nV:26.3.1-r2\no:mesa\n\nP:mesa-egl\nV:26.3.1-r2\no:mesa\n\n"
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        info = tarfile.TarInfo("APKINDEX")
        info.size = len(index)
        tar.addfile(info, io.BytesIO(index))
    (repo / os.uname().machine / "APKINDEX.tar.gz").write_bytes(gzip.compress(buf.getvalue()))
    return repo


def _run(tmp_path: Path, packages: dict[str, str], apk: str = FAKE_APK):
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    (bindir / "apk").write_text(apk)
    (bindir / "apk").chmod(0o755)
    db = tmp_path / "installed"
    db.write_text(_db(packages))
    log = tmp_path / "apk.log"
    env = {**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}", "APK_DB": str(db), "APK_LOG": str(log)}
    done = subprocess.run(["sh", str(SCRIPT), str(_repo(tmp_path))], env=env,
                          capture_output=True, text=True, check=False)
    versions = dict(re.findall(r"^P:(.+)\nV:(.+)$", db.read_text(), flags=re.MULTILINE))
    return done, versions, (log.read_text() if log.exists() else "")


def test_an_overridden_origin_ends_on_one_build(tmp_path):
    done, versions, log = _run(tmp_path, MIXED)
    assert done.returncode == 0, done.stderr
    mesa = {v for name, v in versions.items() if name.startswith("mesa")}
    assert mesa == {"26.3.1-r2"}
    # Only the overridden origin is touched.
    assert "heimdal" not in log
    assert versions["heimdal-libs"] == "7.8.0-r56"


def test_the_build_fails_when_the_pins_do_not_take(tmp_path):
    done, _, _ = _run(tmp_path, MIXED, apk="#!/bin/sh\nexit 0\n")
    assert done.returncode != 0


def test_the_desktop_stage_runs_it_with_the_repository():
    text = (ROOT / "Containerfile.wolfi").read_text(encoding="utf-8")
    stage = re.sub(r"\\\n", " ", text[text.index("FROM base-no-de AS desktop\n"):])
    run = next(line for line in stage.splitlines() if "install-desktop.sh" in line)
    install = run.index("install-desktop.sh")
    align = run.index("apk-one-build-per-origin.sh /run/wolfi-packages")
    restore = run.index("cp /tmp/apk-repositories /etc/apk/repositories")
    assert install < align < restore
