"""The R2 prune must never delete a `-latest` pointer, for ANY platform.

`prune-r2.yml` (#1619, for #1618) deletes dated objects out of the shared R2
bucket and keeps the stable `-latest` names that documentation and smoke tests
`wget` by hand. It expressed "keep the pointers" as

    --exclude "*-latest.iso*"

which needs the literal string `-latest.iso`. Non-amd64 ISOs do not have it.
`reusable-build-artifacts.yml` publishes an arch-suffixed pointer for every
platform that is not linux/amd64 (#1378), so the real pointer set is

    bonito-gnome-latest.iso              <- matched the exclude
    bonito-gnome-latest-arm64.iso        <- did NOT
    bonito-gnome-latest-arm64.iso.sha256          <- did NOT, and matched
    bonito-gnome-latest-arm64.iso.sigstore.json   <- `--include "*.iso*"`

An arch-suffixed pointer was therefore deletable the moment its mtime crossed
14 days: the first time an arm64 leg went two weeks without a green build,
the daily prune would remove the exact object whose whole job is to stay put
while builds are broken.

This test is the rule rather than the one fix. It harvests the pointer names
the upload workflows actually construct -- expanding `${{ }}` and shell
expansions to placeholders, so a NEW pointer shape is picked up by existing
code instead of needing a new case here -- and replays every prune step's
filter list against them. A pointer that any prune step would delete fails.

The negative controls matter as much: dated objects must still be deleted.
An exclude of `*` would satisfy the rule above and prune nothing, which is the
other way to get this wrong.
"""

from __future__ import annotations

import fnmatch
import importlib.util
import json
import os
import re
import sys
import subprocess
from pathlib import Path
import tempfile

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
PRUNE = WORKFLOWS / "prune-r2.yml"
POLICY = ROOT / "scripts" / "iso-delivery-policy.py"
CONFIG = ROOT / ".github" / "build-config.yml"

# Every expansion collapses to one placeholder. The test is about the SHAPE of
# the name around "-latest", not about resolving variant/flavor/arch: any
# non-empty value produces the same verdict from a glob, and pretending to
# know the real matrix here would just be a second copy of build-config.yml.
PLACEHOLDER = "sample"
GH_EXPR = re.compile(r"\$\{\{.*?\}\}")
SHELL_VAR = re.compile(r"\$\{[A-Za-z_][A-Za-z0-9_]*[^{}]*\}|\$[A-Za-z_][A-Za-z0-9_]*")

# Quoted shell tokens that mention "latest" in any case -- `-latest.iso` in a
# path, or `${LATEST}` in the sidecar names built from it.
LATEST_TOKEN = re.compile(r'"([^"\n]*[Ll][Aa][Tt][Ee][Ss][Tt][^"\n]*)"')
LATEST_ASSIGN = re.compile(r'LATEST="([^"\n]+)"')

# What an R2 object looks like. `runs-on: ubuntu-latest` and image tags mention
# "latest" too; only names ending in an artifact suffix are objects in a bucket.
ARTIFACT_SUFFIXES = (".iso", ".png", ".sha256", ".sigstore.json")

# The ISO pointer names the retired R2 uploads wrote, in placeholder form:
# `<variant>-<flavor>-latest.iso` for amd64, `<variant>-<flavor>-latest-<arch>.iso`
# for other platforms (#1378), and `<group>-latest.iso` for grouped ISOs.
FROZEN_ISO_POINTER_SHAPES = (
    f"{PLACEHOLDER}-{PLACEHOLDER}-latest.iso",
    f"{PLACEHOLDER}-{PLACEHOLDER}-latest-{PLACEHOLDER}.iso",
    f"{PLACEHOLDER}-latest.iso",
)


def _expand(token: str, latest_values: list[str]) -> list[str]:
    """One shell token -> the concrete object name(s) it can produce."""
    token = GH_EXPR.sub(PLACEHOLDER, token)
    candidates = [token]
    if "LATEST" in token:
        # `"${LATEST}.sha256"` is a pointer sidecar, and its name only carries
        # "-latest" once LATEST itself is substituted. Without this the sidecars
        # -- the half that `--include "*.iso.sha256"` made deletable -- would
        # silently drop out of the corpus.
        candidates = [
            token.replace("${LATEST}", v).replace("$LATEST", v) for v in latest_values
        ] or candidates
    out = []
    for c in candidates:
        name = SHELL_VAR.sub(PLACEHOLDER, c).rsplit("/", 1)[-1]
        if "-latest" in name and name.endswith(ARTIFACT_SUFFIXES):
            out.append(name)
    return out


def _frozen_screenshot_pointers() -> set[str]:
    spec = importlib.util.spec_from_file_location(
        "screenshot_release", ROOT / "scripts" / "screenshot-release.py")
    sr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sr)
    return {sr.r2_key(kind, name).rsplit("/", 1)[-1] for kind, name in sr.TABLE_EXAMPLES}


def pointer_names() -> set[str]:
    """Every `-latest` object name the workflows in this repo write."""
    found: set[str] = set()
    for wf in sorted(WORKFLOWS.glob("*.yml")):
        if wf.name == PRUNE.name:
            continue
        text = wf.read_text(encoding="utf-8")
        latest_values = [
            v
            for raw in LATEST_ASSIGN.findall(text)
            for v in _expand(raw, [])
        ]
        for token in LATEST_TOKEN.findall(text):
            found.update(_expand(token, latest_values))
        found.update(latest_values)
    # No workflow writes a live ISO to R2 any more, so the ISO pointers in the
    # bucket are frozen. The prune must still keep them: they are the rollback
    # copies. These are the three shapes the old uploads wrote: per-flavor,
    # arch-suffixed per-flavor, and grouped.
    found.update(FROZEN_ISO_POINTER_SHAPES)
    # No workflow writes screenshots to R2 any more, but the old `-latest.png`
    # objects stay frozen in screenshots/ and prune-r2.yml still sweeps that
    # prefix. Take their names from the old key layout in screenshot-release.py.
    found.update(_frozen_screenshot_pointers())
    # The old uploader wrote verification sidecars beside every ISO
    # destination.
    for name in tuple(found):
        if name.endswith(".iso"):
            found.add(f"{name}.sha256")
            found.add(f"{name}.sigstore.json")
    return found


def prune_steps() -> list[tuple[str, str, list[tuple[str, str]]]]:
    """(step name, pruned prefix, ordered filter rules) for each delete step."""
    doc = yaml.safe_load(PRUNE.read_text(encoding="utf-8"))
    steps = []
    for step in doc["jobs"]["prune"]["steps"]:
        run = step.get("run", "")
        if "rclone delete" not in run:
            continue
        # Owner-directed one-off clear (R2 exit step 8, dispatch-only input):
        # deleting the frozen pointers is its entire purpose. Scheduled
        # retention steps below must still never delete a -latest pointer.
        if step.get("name", "").startswith("Clear dead prefixes"):
            continue
        # Shell comments out first. The step explains WHY the exclude reads
        # the way it does, quoting the `--include "*.iso"` that made the
        # arch-suffixed sidecars deletable -- and a rule scraped out of that
        # prose would be read as a real filter, in the wrong order, making the
        # test fail on a workflow that is correct.
        code = "\n".join(
            line for line in run.splitlines() if not line.lstrip().startswith("#")
        )
        prefix = re.search(r'R2:\$\{\{[^}]*\}\}/([^"\s]+)', code)
        rules = []
        # Prefer rclone's ordered --filter form. Keep understanding the legacy
        # flags so this safety test still describes a useful failure if a
        # future edit reintroduces them.
        flag_re = re.compile(
            r'--(?:(exclude|include) "([^"]+)"|filter "([+-]) ([^"]+)")'
        )
        for match in flag_re.finditer(code):
            kind, pattern, sign, filter_pattern = match.groups()
            if sign:
                kind = "include" if sign == "+" else "exclude"
                pattern = filter_pattern
            rules.append((kind, pattern))
        if "--filter-from" in code:
            with tempfile.TemporaryDirectory() as directory:
                config_json = Path(directory) / "build-config.json"
                config_json.write_text(
                    json.dumps(yaml.safe_load(CONFIG.read_text(encoding="utf-8"))),
                    encoding="utf-8",
                )
                generated = subprocess.run(
                    [
                        sys.executable,
                        str(POLICY),
                        "--config-json",
                        str(config_json),
                        "retention-filters",
                    ],
                    text=True,
                    capture_output=True,
                    check=True,
                ).stdout
            rules.extend(
                ("include" if sign == "+" else "exclude", pattern)
                for sign, pattern in (
                    line.split(" ", 1) for line in generated.splitlines() if line
                )
            )
        steps.append((step.get("name", "?"), prefix.group(1) if prefix else "?", rules))
    return steps


def verdict(name: str, rules: list[tuple[str, str]]) -> str:
    """Replay rclone's filter semantics for one object name.

    First matching rule wins. A matching `--exclude` skips the object (for
    `rclone delete`, that means the object survives); a matching `--include`
    selects it for deletion. If nothing matches, rclone appends an implicit
    `--exclude *` when any `--include` was given, and otherwise defaults to
    including everything.

    Matched against the basename: rclone patterns without a leading `/` apply
    at any directory level, which is what lets one recursive pass cover
    `screenshots/boot/`, and fnmatch on the basename is equivalent for the
    single-segment patterns this workflow uses.
    """
    for kind, pattern in rules:
        candidate = f"/{name}" if pattern.startswith("/") else name
        if fnmatch.fnmatch(candidate, pattern):
            return "keep" if kind == "exclude" else "delete"
    return "keep" if any(kind == "include" for kind, _ in rules) else "delete"


def test_the_corpus_is_not_empty():
    """Guard: a sweep that matches nothing passes for the wrong reason."""
    names = pointer_names()
    assert len(names) >= 4, f"only harvested {names}; token parser broken?"
    assert any(n.endswith(".iso") for n in names)
    assert any(n.endswith(".png") for n in names)
    assert any(n.endswith(".sha256") for n in names), "pointer sidecars missing"


def test_the_arch_suffixed_pointer_is_in_the_corpus():
    """The shape that broke it: `-latest-<arch>.iso`, not `-latest.iso`.

    Separate from the count guard above because this is the specific thing
    `*-latest.iso*` could not see. If the arch-suffixed pointer ever stops
    being harvested, the regression test below goes green while protecting
    nothing.
    """
    names = pointer_names()
    assert any(re.search(r"-latest-[^.]+\.iso$", n) for n in names), (
        f"no arch-suffixed pointer in the corpus: {sorted(names)}"
    )


def test_there_are_prune_steps_to_check():
    steps = prune_steps()
    assert len(steps) >= 2, f"expected the ISO and screenshot prunes, got {steps}"
    for name, prefix, rules in steps:
        assert rules, f"{name!r} deletes from {prefix!r} with no filters at all"


def test_prune_rules_have_deterministic_order():
    """Do not mix flags whose evaluation order rclone calls indeterminate."""
    doc = yaml.safe_load(PRUNE.read_text(encoding="utf-8"))
    for step in doc["jobs"]["prune"]["steps"]:
        run = step.get("run", "")
        if "rclone delete" not in run:
            continue
        # Owner-directed one-off clear (R2 exit step 8, dispatch-only input):
        # deleting the frozen pointers is its entire purpose. Scheduled
        # retention steps below must still never delete a -latest pointer.
        if step.get("name", "").startswith("Clear dead prefixes"):
            continue
        code = "\n".join(
            line for line in run.splitlines() if not line.lstrip().startswith("#")
        )
        assert "--include " not in code
        assert "--exclude " not in code
        assert ("--filter " in code) != ("--filter-from " in code)


@pytest.mark.parametrize("name", sorted(pointer_names()))
def test_no_prune_step_deletes_a_latest_pointer(name):
    for step, prefix, rules in prune_steps():
        assert verdict(name, rules) == "keep", (
            f"{step!r} (prunes {prefix}) would delete the stable pointer {name!r} "
            f"with rules {rules}"
        )


@pytest.mark.parametrize(
    "name",
    [
        "yellowfin-gnome-latest.json",
        "yellowfin-gnome-latest-arm64.json",
    ],
)
def test_prune_keeps_stable_resolvers(name):
    steps = [s for s in prune_steps() if s[1] == "live-isos/"]
    assert steps
    assert all(verdict(name, rules) == "keep" for _, _, rules in steps)


@pytest.mark.parametrize(
    "name,prefix",
    [
        # Dated ISO and its sidecars: the whole point of the 14-day window.
        ("bonito-gnome-20260914.iso", "live-isos/"),
        ("bonito-gnome-20260914.iso.sha256", "live-isos/"),
        ("bonito-gnome-20260914.iso.sigstore.json", "live-isos/"),
        # Superseded rollback snapshots are not stable pointers.
        ("bonito-gnome-snapshot-sha256-deadbeef.iso", "live-isos/"),
        ("bonito-gnome-snapshot-sha256-deadbeef.iso.sha256", "live-isos/"),
        ("bonito-gnome-snapshot-sha256-deadbeef.iso.sigstore.json", "live-isos/"),
        # Arch-suffixed DATED ISOs are ordinary builds, not pointers.
        ("bonito-gnome-20260914-arm64.iso", "live-isos/"),
        ("yellowfin-gnome-20260914.png", "screenshots/"),
    ],
)
def test_dated_objects_are_still_deleted(name, prefix):
    """The other way to get this wrong: keep everything and prune nothing.

    An `--exclude "*"` satisfies "never delete a pointer" perfectly while
    leaving #1618's actual retention gap wide open, so the keep-rule above is
    only meaningful next to this one.
    """
    steps = [s for s in prune_steps() if s[1] == prefix]
    assert steps, f"no prune step covers {prefix}"
    for step, _, rules in steps:
        assert verdict(name, rules) == "delete", (
            f"{step!r} would keep dated object {name!r} forever; rules {rules}"
        )


def run_iso_prune_with_stubbed_rclone(tmp_path, mode):
    document = yaml.safe_load(PRUNE.read_text(encoding="utf-8"))
    step = next(
        item
        for item in document["jobs"]["prune"]["steps"]
        if item.get("name", "").startswith("Prune dated ISOs")
    )
    script = GH_EXPR.sub("test-bucket", step["run"])
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "yq").write_text("#!/bin/sh\necho '{}'\n", encoding="utf-8")
    (bin_dir / "python3").write_text(
        "#!/bin/sh\n"
        "printf '%s\\n' '- /policy-retained.iso' '+ *.iso' '- *'\n",
        encoding="utf-8",
    )
    marker = tmp_path / "delete-called"
    filter_capture = tmp_path / "delete-filter"
    (bin_dir / "rclone").write_text(
        """#!/bin/sh
case "$1:$RCLONE_MODE" in
  lsf:list-fails) exit 23 ;;
  lsf:*) printf '%s\n' "${RCLONE_LISTING:-}" ;;
  cat:read-fails) exit 24 ;;
  cat:malformed) echo '{}' ;;
  cat:unsafe) printf '%s\\n' '{"schema":"TunaOSIsoResolution/v1","iso":"bait.iso\\n+ *"}' ;;
  cat:*) echo '{"schema":"TunaOSIsoResolution/v1","iso":"snapshot.iso"}' ;;
  delete:*)
    touch "$RCLONE_DELETE_MARKER"
    if [ -n "${RCLONE_DELETE_FILTER:-}" ]; then
      previous=""
      for argument in "$@"; do
        if [ "$previous" = "--filter-from" ]; then
          cat "$argument" > "$RCLONE_DELETE_FILTER"
        fi
        previous="$argument"
      done
    fi
    ;;
esac
""",
        encoding="utf-8",
    )
    (bin_dir / "jq").write_text(
        f"#!{sys.executable}\n"
        "import json, re, sys\n"
        "try:\n"
        "    document = json.load(sys.stdin)\n"
        "    value = document['iso']\n"
        "    valid = document.get('schema') == 'TunaOSIsoResolution/v1'\n"
        "    valid = valid and isinstance(value, str)\n"
        "    valid = valid and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._+~-]*[.]iso', value)\n"
        "    if not valid:\n"
        "        raise ValueError\n"
        "except (KeyError, ValueError, json.JSONDecodeError):\n"
        "    raise SystemExit(1)\n"
        "print(value)\n",
        encoding="utf-8",
    )
    for command in ("jq", "yq", "python3", "rclone"):
        (bin_dir / command).chmod(0o755)
    env = os.environ.copy()
    env.update({
        "PATH": f"{bin_dir}:{env['PATH']}",
        "RCLONE_CONFIG_R2_ACCESS_KEY_ID": "configured",
        "RUNNER_TEMP": str(tmp_path),
        "DRY_RUN": "false",
        "RCLONE_MODE": mode,
        "RCLONE_DELETE_MARKER": str(marker),
        "RCLONE_DELETE_FILTER": str(filter_capture),
        "RCLONE_LISTING": (
            "fish-latest.iso.sigstore.json"
            if mode == "sidecar-only"
            else "fish-latest.json"
        ),
    })
    result = subprocess.run(
        ["bash", "-c", script],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    return result, marker


@pytest.mark.parametrize("mode", ["list-fails", "read-fails", "malformed", "unsafe"])
def test_iso_prune_fails_closed_before_delete(tmp_path, mode):
    result, marker = run_iso_prune_with_stubbed_rclone(tmp_path, mode)
    assert result.returncode != 0
    assert "refusing to prune" in result.stdout
    assert not marker.exists()


def test_iso_prune_does_not_parse_sigstore_sidecars_as_resolvers(tmp_path):
    result, marker = run_iso_prune_with_stubbed_rclone(tmp_path, "sidecar-only")
    assert result.returncode == 0, result.stderr
    assert marker.exists()

def test_iso_prune_protects_resolved_snapshot_and_sidecars(tmp_path):
    result, marker = run_iso_prune_with_stubbed_rclone(tmp_path, "valid")
    assert result.returncode == 0, result.stderr
    assert marker.exists()
    filter_lines = (tmp_path / "delete-filter").read_text(encoding="utf-8").splitlines()
    protected = [
        "- /snapshot.iso",
        "- /snapshot.iso.sha256",
        "- /snapshot.iso.sigstore.json",
    ]
    positions = [filter_lines.index(rule) for rule in protected]
    first_include = filter_lines.index("+ *.iso")
    assert max(positions) < first_include
    rules = [
        ("include" if line.startswith("+ ") else "exclude", line[2:])
        for line in filter_lines
        if line.startswith(("+ ", "- "))
    ]
    assert verdict("snapshot.iso", rules) == "keep"
    assert verdict("snapshot.iso.sha256", rules) == "keep"
    assert verdict("snapshot.iso.sigstore.json", rules) == "keep"
    assert verdict("superseded-snapshot.iso", rules) == "delete"
    assert "- *" in filter_lines
