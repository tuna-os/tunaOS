"""The sailfin base install survives a base image newer than the OSS repo.

`tumbleweed:latest` can ship a package one release ahead of the published repo
(crypto-policies 10.1 in the image, 9.1 in the repo, 2026-12-25). A dependency
then needs the downgrade, and non-interactive zypper cancels unless the install
allows it.
"""

import subprocess
from pathlib import Path

CONTAINERFILE = Path(__file__).resolve().parents[1] / "Containerfile.opensuse"


def base_install_script() -> str:
    """The shell of the first RUN, up to the end of the base package install."""
    lines = CONTAINERFILE.read_text().splitlines()
    start = next(i for i, line in enumerate(lines) if line.endswith("set -eu; \\"))
    script = []
    for line in lines[start:]:
        if "update-ca-certificates &&" in line:
            break
        script.append(line)
    script[0] = "set -eu; \\"  # drop RUN and its --mount flag
    return "\n".join(script).rstrip().removesuffix("&& \\")


def test_base_install_accepts_the_downgrade_a_skewed_repo_needs(tmp_path):
    log = tmp_path / "zypper.log"
    stubs = {
        # Like the real solver: an install that would need a downgrade is
        # cancelled unless the command allows it.
        "zypper": f"""#!/bin/sh
echo "$*" >>'{log}'
case " $* " in
  *" install "*)
    case " $* " in *" --allow-downgrade "*) exit 0 ;; *) exit 4 ;; esac ;;
esac
""",
        "rpm": "#!/bin/sh\n",  # imports the committed repository key
        "sleep": "#!/bin/sh\n",
    }
    for name, body in stubs.items():
        stub = tmp_path / name
        stub.write_text(body)
        stub.chmod(0o755)

    result = subprocess.run(
        ["/bin/sh", "-c", base_install_script()],
        env={"PATH": f"{tmp_path}:/usr/bin:/bin"},
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 0, result.stderr
    assert "kernel-default" in log.read_text()
