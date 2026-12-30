"""tunaOS#5643: an apt image's `.packages` artifact must list its packages.

Every apt image (flounder, flounder-sid, grouper, gurnard, stingray) published
the `# NO PACKAGE DATABASE IN IMAGE` marker, although its dpkg DB is present
at /usr/lib/sysimage/dpkg behind the /var/lib/dpkg link. Run 47288971537
(flounder-sid base, 2026-12-04) logged `1 packages recorded`. The "Publish
package manifest" step in reusable-build-image.yml runs its query under the
image's `sh -c '...'`. That shell expanded the unescaped
`"${Package}\\t${Version}\\n"` to `"\\t\\n"`, so dpkg-query printed one tab
per package and `sort -u` left 1 line. On grouper:base-linux-amd64
(2026-12-08), the unescaped format gave 1 line and the escaped one 718.

This test takes the query script out of the workflow step, runs it under
/bin/sh with a fake dpkg-query that applies its -f format the way dpkg-query
does, and requires one NAME<TAB>VERSION line per package.

Falsification: behavioural. Restoring `"${Package}\\t${Version}\\n"` in the
step makes the script print bare tabs, and the line assertion fails.
"""

import os
import re
import stat
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "reusable-build-image.yml"
SCRIPT = ROOT / "scripts" / "publish-package-manifest.sh"

FAKE_DPKG_QUERY = r"""#!/usr/bin/python3 -I
import sys
args = sys.argv[1:]
fmt = args[args.index("-f") + 1]
for name, version in (("bash", "5.2.37-2"), ("dpkg", "1.22.21"), ("systemd", "257.9-1")):
    out = fmt.replace("${Package}", name).replace("${Version}", version)
    sys.stdout.write(out.replace("\\t", "\t").replace("\\n", "\n"))
"""


def _query_script() -> str:
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    for job in workflow["jobs"].values():
        for step in job.get("steps", []):
            if step.get("name") == "Publish package manifest":
                assert step.get("run", "").strip() == "scripts/publish-package-manifest.sh", (
                    "Publish package manifest step must call scripts/publish-package-manifest.sh"
                )
                match = re.search(
                    r"podman run [^\n]*--entrypoint sh \"\$REF\" -c '(.*?)' \|",
                    SCRIPT.read_text(encoding="utf-8"),
                    re.S,
                )
                assert match, "scripts/publish-package-manifest.sh no longer runs its query via sh -c '...'"
                return match.group(1)
    raise AssertionError("no 'Publish package manifest' step in reusable-build-image.yml")


def test_dpkg_branch_emits_name_and_version_per_package(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake = bindir / "dpkg-query"
    fake.write_text(FAKE_DPKG_QUERY, encoding="utf-8")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)

    # PATH holds only the fake, so the rpm/pacman/qlist branches cannot match
    # on the host running the test.
    result = subprocess.run(
        ["/bin/sh", "-c", _query_script()],
        env={"PATH": str(bindir), "HOME": os.environ.get("HOME", "/tmp")},
        capture_output=True,
        text=True,
        check=True,
    )
    lines = result.stdout.splitlines()
    assert lines == ["bash\t5.2.37-2", "dpkg\t1.22.21", "systemd\t257.9-1"], result.stdout
