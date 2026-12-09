"""tunaOS#5354: wolffish:cosmic's greeter sent all its output to /dev/null.

The cosmic-greeter apk's /usr/bin/cosmic-greeter-start runs
`exec cosmic-comp cosmic-greeter > /dev/null 2>&1`, and greetd starts it from
/etc/greetd/cosmic-greeter.toml. The grey greeter in image-installer run
47905867282 therefore left no compositor or greeter line in the journal.

The cosmic stage of Containerfile.wolfi now writes
/usr/libexec/tunaos/cosmic-greeter-start, which runs the same two programs
under systemd-cat, and points greetd's config at it. The build fails if the
packaged command line changes or the new one is not in place.

Falsification: delete the RUN from the cosmic stage and both tests fail.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WRAPPER = "/usr/libexec/tunaos/cosmic-greeter-start"


def _cosmic_stage() -> str:
    text = (ROOT / "Containerfile.wolfi").read_text(encoding="utf-8")
    start = text.index("FROM desktop AS cosmic\n")
    end = text.index("\nFROM ", start + 1)
    return re.sub(r"\\\n", " ", text[start:end])


def test_the_greeter_runs_under_systemd_cat():
    stage = _cosmic_stage()
    assert f"> {WRAPPER}" in stage, "the cosmic stage no longer writes the greeter wrapper"
    assert re.search(r"exec /usr/bin/systemd-cat -t \S+ /usr/bin/cosmic-comp /usr/bin/cosmic-greeter", stage)
    exec_line = re.search(r"'(exec /usr/bin/systemd-cat[^']*)'", stage).group(1)
    assert "/dev/null" not in exec_line


def test_greetd_starts_the_wrapper_and_the_build_checks_it():
    stage = _cosmic_stage()
    assert re.search(rf"sed -i 's\|\^command = \"cosmic-greeter-start\"\$\|command = \"{WRAPPER}\"\|' \"\$cfg\"", stage)
    assert f"grep -qx 'command = \"{WRAPPER}\"' \"$cfg\"" in stage
    # The packaged line is checked first, so a renamed command fails the build.
    assert stage.index("grep -qx 'command = \"cosmic-greeter-start\"'") < stage.index("sed -i")
