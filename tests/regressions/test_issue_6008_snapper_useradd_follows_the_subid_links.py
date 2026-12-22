"""tunaOS#6008: useradd makes an account on a Snapper image.

Since 2026-12-17 the base links /etc/subuid and /etc/subgid to
/var/lib/extrausers. The stock useradd opens them with O_NOFOLLOW: "useradd:
cannot open /etc/subuid", exit 16. The live session had no account, an hour
into the job. With the links followed, it failed one step later (run
51116713942): it renamed /etc/subuid+ into /var, which is another mount on a
booted system. The build check passed, because a container has one mount.

The tests hold: the image takes the account tools with both patches, the build
check runs with /etc and /var/lib/extrausers on two mounts, an updated system
gets the files without a change to its entries, and the build stops when
useradd fails in the finished image.

Falsification: behavioural for the build check, which runs the real function
with a stub podman: drop its `exit 1` and the failing case fails; drop the
tmpfs and both cases fail. Structural
for the image: remove the COPY or a tmpfiles line and the matching test fails.
"""

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SNAPPER = ROOT / "snapper"
CI = (SNAPPER / "ci.sh").read_text()


def function(name):
    return re.search(rf"^{name}\(\) \{{\n.*?^\}}$", CI, re.MULTILINE | re.DOTALL).group(0)


def test_the_image_takes_the_patched_account_tools():
    containerfile = (SNAPPER / "Containerfile").read_text()
    final = containerfile[containerfile.index("FROM ${BASE} AS snapper") :]
    assert final.index("COPY --from=shadow /out/ /") < final.index("RUN DESKTOP=")
    build = (SNAPPER / "build-shadow.sh").read_text()
    assert "for tool in useradd usermod userdel newusers" in build
    assert build.index('patch -d "$src"') < build.index("dpkg-buildpackage -d")
    patch = (SNAPPER / "shadow/0001-follow-subid-symlinks.patch").read_text()
    assert re.search(r"^\+.*nofollow \? O_NOFOLLOW : 0", patch, re.MULTILINE)
    patch = (SNAPPER / "shadow/0002-write-next-to-the-link-target.patch").read_text()
    assert "+\tif (lrename (buf, target) != 0) {" in patch
    assert '+\tif (SNPRINTF(buf, "%s+", target) == -1)' in patch


@pytest.mark.parametrize("name", ["subuid", "subgid"])
def test_an_updated_system_gets_the_files(name):
    lines = (SNAPPER / "rootfs/usr/lib/tmpfiles.d/snapper.conf").read_text().splitlines()
    # `f` and `L` create only; `f+`, `L+`, `w` and `C+` would replace entries.
    assert f"f /var/lib/extrausers/{name} 0644 root root -" in lines
    assert f"L /etc/{name} - - - - ../var/lib/extrausers/{name}" in lines
    assert len([line for line in lines if name in line and not line.startswith("#")]) == 2


@pytest.mark.parametrize("status", [0, 16])
def test_the_build_stops_when_useradd_fails(tmp_path, status):
    script = f"""set -euo pipefail
EV={tmp_path}; VARIANT=gate; IMAGE=image
log() {{ :; }}
sudo() {{ echo "$@" >>{tmp_path}/calls; return {status}; }}
{function("check_useradd")}
check_useradd"""
    result = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
    assert (result.returncode == 0) is (status == 0)
    call = (tmp_path / "calls").read_text()
    assert "podman run --rm --network none --tmpfs /var/lib/extrausers:rw,mode=0755 image" in call
    # The check proves its own condition: two mounts, or it stops.
    assert call.index('test "$(stat -c %m /etc)" != "$(stat -Lc %m /etc/subuid)"') < call.index("useradd --create-home")


def test_the_check_runs_on_the_finished_image():
    build = function("build")
    assert build.index("podman build --target snapper") < build.index("\tcheck_useradd\n")
