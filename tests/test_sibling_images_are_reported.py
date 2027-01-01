"""Sibling image family entries appear in the README image matrix.

The family is the BuildStream images plus Icefish (Nix).

Published images report their latest completed workflow on their build
branch (`branch`, main by default). A record with a local BuildStream target
and no image must be listed without inventing an image build status.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "tunaos.toml"
SCRIPT = ROOT / ".github" / "scripts" / "sibling-images-status.sh"
GENERATOR = ROOT / ".github" / "scripts" / "update-build-status.sh"
README = ROOT / "README.md"
SPEC = importlib.util.spec_from_file_location(
    "sibling_primary_config_under_test",
    ROOT / "scripts" / "lib" / "tunaos_config.py",
)
primary_config = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(primary_config)

REQUIRED = {"id", "emoji", "description", "desktops", "availability"}


def siblings() -> list[dict]:
    return primary_config.load(CONFIG)["sibling_images"]


def project_link(sibling: dict) -> str:
    """The README link target of a sibling's project.

    Another repository (`repo`) or, for an in-tree sibling (`path`), the
    directory of this repository that holds it.
    """
    if "path" in sibling:
        return f"{sibling['path']}/"
    return f"https://github.com/{sibling['repo']}"


def runs_repo_pattern(sibling: dict) -> str:
    """The repository whose runs a build verdict may link."""
    if "path" in sibling:
        return r"[^/\s]+/[^/\s]+"
    return re.escape(sibling["repo"])

# ── the declaration ────────────────────────────────────────────────────────


def test_the_family_images_are_declared():
    assert {s["id"] for s in siblings()} == {"athens", "tromso", "brussels", "ohio", "icefish", "snapper"}


@pytest.mark.parametrize("sibling", siblings(), ids=lambda s: s["id"])
def test_every_family_image_has_one_honest_output_kind(sibling):
    missing = REQUIRED - set(sibling)
    assert not missing, f"{sibling['id']}: missing {sorted(missing)}"
    assert ("repo" in sibling) != ("path" in sibling), "another repository, or a directory of this one"
    if "path" in sibling:
        # In-tree (Icefish): a directory of this repository.
        assert sibling["path"] == sibling["id"]
        assert (ROOT / sibling["path"]).is_dir(), "an in-tree sibling lives in this repository"
        assert (ROOT / ".github" / "workflows" / sibling["workflow"]).is_file(), "built by a workflow of this repository"
    else:
        assert sibling["repo"] == f"tuna-os/{sibling['id']}"
    assert sibling["desktops"], "declare the desktop this image carries"
    assert bool(sibling.get("image")) != bool(sibling.get("target"))
    if sibling.get("image"):
        assert sibling["image"] == f"ghcr.io/tuna-os/{sibling['id']}"
        assert sibling["workflow"].endswith(".yml")
    else:
        assert "workflow" not in sibling

def test_family_images_are_not_distro_variants():
    variants = set(primary_config.load(CONFIG)["variants"])
    assert not variants & {s["id"] for s in siblings()}


def test_the_readme_lists_brand_and_output_for_every_family_image():
    text = README.read_text()
    for sibling in siblings():
        output = sibling.get("image", sibling.get("target"))
        assert f"`{output}`" in text, f"{sibling['id']} is missing from Choose your image"
        assert f"({project_link(sibling)})" in text


def test_the_snapper_rows_load_no_missing_logo():
    """https://tunaos.org/img/snapper/snapper-logo.svg is a 404 (#5984)."""
    for path in (README, CONFIG):
        assert "snapper-logo.svg" not in path.read_text(), path.name


def choose_your_image_rows() -> list[str]:
    """The table rows under `## Choose your image`, header excluded."""
    lines = README.read_text().split("\n## Choose your image\n", 1)[1].splitlines()
    rows = []
    for line in lines:
        if rows and not line.startswith("|"):
            break
        if line.startswith("|"):
            rows.append(line)
    return rows[2:]


@pytest.mark.parametrize("sibling", siblings(), ids=lambda s: s["id"])
def test_choose_your_image_lists_each_sibling_exactly_once_with_its_declared_mark(sibling):
    rows = [r for r in choose_your_image_rows() if f"({project_link(sibling)})" in r]
    assert len(rows) == 1, f"{sibling['id']}: {len(rows)} rows, expected 1"
    cell = rows[0].split("|")[1]
    if "mark" in sibling:
        assert f'<img src="{sibling["mark"]}" width="28" alt="" />' in cell, "a declared mark is shown, not an emoji"
    else:
        assert "<img" not in cell, "no declared mark, so no image to load"
    columns = [c.strip() for c in rows[0].strip().strip("|").split("|")]
    assert len(columns) == 5, "same five columns as every variant row"
    output = sibling.get("image", sibling.get("target"))
    assert f"`{output}`" in columns[2]
    assert [d.lower() for d in sibling["desktops"]] == [d.strip().lower() for d in columns[3].split(",")]


def test_choose_your_image_lists_the_siblings_after_the_distro_variants():
    rows = choose_your_image_rows()
    links = [f"({project_link(s)})" for s in siblings()]
    is_sibling = lambda row: any(link in row for link in links)
    first = next(i for i, r in enumerate(rows) if is_sibling(r))
    assert all(is_sibling(r) for r in rows[first:]), "distro variant rows follow a sibling row"


def test_an_unpublished_sibling_says_so_and_claims_no_architecture():
    for sibling in siblings():
        if sibling.get("image"):
            continue
        row = next(r for r in choose_your_image_rows() if f"({project_link(sibling)})" in r)
        assert "Not published" in row
        assert "x86_64" not in row and "arm64" not in row


def test_a_readme_build_verdict_always_links_a_run_of_the_sibling_repo():
    """A ✅ or ❌ without a run link is a claim without evidence."""
    text = README.read_text()
    for sibling in siblings():
        if not sibling.get("image"):
            continue
        rows = [l for l in text.splitlines() if f"| [{sibling['id']}](" in l]
        assert len(rows) == 1, sibling["id"]
        brand = rows[0].split("|")[1].strip()
        expected = f'<img width="28" alt="" src="{sibling["mark"]}" />' if "mark" in sibling else ""
        assert brand == expected, sibling["id"]
        status = rows[0].rstrip("| ").rsplit("|", 1)[1].strip()
        branch = sibling.get("branch", "main")
        on_branch = "" if branch == "main" else f" on `{re.escape(branch)}`"
        match = re.fullmatch(
            rf"\[(✅|❌|⬜) \d{{4}}-\d{{2}}-\d{{2}}\]\(https://github\.com/{runs_repo_pattern(sibling)}/actions/runs/\d+\){on_branch}",
            status,
        )
        assert match or status == "⬜ not fetched" + on_branch.replace("\\", ""), f"{sibling['id']}: {status!r}"


def test_the_generator_renders_them_inside_the_block():
    text = GENERATOR.read_text()
    assert "sibling-images-status.sh" in text
    # after the variant loop, before the totals: not a cell, not in the count
    assert text.index("sibling-images-status.sh") > text.index("done < <(yq -r '.variants[]")
    assert text.index("sibling-images-status.sh") < text.index("percent=$((100 * total_green / total_cells))")


# ── the renderer, run for real ─────────────────────────────────────────────


def fake_gh(bindir: Path, behaviour: str) -> None:
    """`gh run list --repo R --workflow W ...` answered per repo."""
    gh = bindir / "gh"
    gh.write_text("#!/usr/bin/env bash\n" + behaviour)
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)


def render(tmp_path: Path, behaviour: str, config: Path = CONFIG, today: str = "2026-09-02") -> subprocess.CompletedProcess:
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake_gh(bindir, behaviour)
    if config.suffix == ".toml":
        config_data = primary_config.matrix(primary_config.load(config))
        rendered_config = tmp_path / "build-config.json"
        rendered_config.write_text(json.dumps(config_data, ensure_ascii=False))
        config = rendered_config
    return subprocess.run(
        ["bash", str(SCRIPT), str(config)],
        capture_output=True, text=True, cwd=ROOT,
        env={**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}", "SIBLING_STATUS_TODAY": today,
             "GITHUB_REPOSITORY": "example/forked-tunaos"},
    )

CANNED = r'''
repo=""; for ((i = 1; i <= $#; i++)); do [[ "${!i}" == --repo ]] && j=$((i+1)) && repo="${!j}"; done
case "$repo" in
  tuna-os/tromso)
    # newest run is cancelled and must be skipped; the next concluded one counts
    echo '[{"databaseId":3,"conclusion":"cancelled","createdAt":"2026-09-02T00:30:00Z","url":"https://github.com/tuna-os/tromso/actions/runs/3","status":"completed"},
           {"databaseId":2,"conclusion":"success","createdAt":"2026-09-01T00:30:00Z","url":"https://github.com/tuna-os/tromso/actions/runs/2","status":"completed"}]' ;;
  tuna-os/brussels)
    echo '[{"databaseId":9,"conclusion":null,"createdAt":"2026-09-02T23:30:00Z","url":"https://github.com/tuna-os/brussels/actions/runs/9","status":"in_progress"},
           {"databaseId":8,"conclusion":"failure","createdAt":"2026-09-01T23:30:00Z","url":"https://github.com/tuna-os/brussels/actions/runs/8","status":"completed"}]' ;;
  tuna-os/ohio)
    # Ohio declares branch = "testing": its runs are read from that branch.
    br=""; for ((i = 1; i <= $#; i++)); do [[ "${!i}" == --branch ]] && j=$((i+1)) && br="${!j}"; done
    [[ "$br" == testing ]] || { echo "unexpected branch $br" >&2; exit 1; }
    echo '[{"databaseId":7,"conclusion":"success","createdAt":"2026-09-02T01:30:00Z","url":"https://github.com/tuna-os/ohio/actions/runs/7","status":"completed"}]' ;;
  tuna-os/athens)
    # Athens declares branch = "bst".
    br=""; for ((i = 1; i <= $#; i++)); do [[ "${!i}" == --branch ]] && j=$((i+1)) && br="${!j}"; done
    [[ "$br" == bst ]] || { echo "unexpected branch $br" >&2; exit 1; }
    echo '[{"databaseId":6,"conclusion":"success","createdAt":"2026-09-02T02:30:00Z","url":"https://github.com/tuna-os/athens/actions/runs/6","status":"completed"}]' ;;
  example/forked-tunaos)
    # An in-tree sibling: the runs of this repository's own workflow.
    wf=""; for ((i = 1; i <= $#; i++)); do [[ "${!i}" == --workflow ]] && j=$((i+1)) && wf="${!j}"; done
    [[ "$wf" == build-icefish.yml ]] || { echo "unexpected workflow $wf" >&2; exit 1; }
    echo '[{"databaseId":5,"conclusion":"success","createdAt":"2026-09-02T03:30:00Z","url":"https://github.com/example/forked-tunaos/actions/runs/5","status":"completed"}]' ;;
  *) echo "unexpected repo $repo" >&2; exit 1 ;;
esac
'''


def local_only_config(tmp_path: Path) -> Path:
    """The live config, with Athens as it was before its first image."""
    config = primary_config.load(CONFIG)
    athens = next(s for s in config["sibling_images"] if s["id"] == "athens")
    for key in ("image", "workflow", "branch", "installer_tag"):
        del athens[key]
    athens["target"] = "oci/athens.bst"
    primary_config.validate(config)
    path = tmp_path / "local-only.json"
    path.write_text(json.dumps(primary_config.matrix(config), ensure_ascii=False))
    return path


def test_a_local_target_gets_no_fabricated_build_status(tmp_path):
    proc = render(tmp_path, CANNED, config=local_only_config(tmp_path))
    assert proc.returncode == 0, proc.stderr
    athens = next(l for l in proc.stdout.splitlines() if "`oci/athens.bst`" in l)
    assert "graph checks only; no image build" in athens
    assert "✅" not in athens and "ghcr.io" not in athens


def test_renders_published_runs(tmp_path):
    proc = render(tmp_path, CANNED)
    assert proc.returncode == 0, proc.stderr
    rows = [l for l in proc.stdout.splitlines() if l.startswith("| ") and "ghcr.io" in l]
    assert len(rows) == len(siblings()), proc.stdout
    tromso = next(r for r in rows if "tromso" in r)
    icefish = next(r for r in rows if "`ghcr.io/tuna-os/icefish`" in r)
    # In-tree: the runs of the repository the generator runs in, and the
    # project link is the directory.
    assert "[✅ 2026-09-02](https://github.com/example/forked-tunaos/actions/runs/5)" in icefish
    assert "| [icefish](icefish/) |" in icefish
    xfce = next(r for r in rows if "tuna-os/brussels)" in r)
    athens = next(r for r in rows if "athens" in r)
    assert "[✅ 2026-09-01](https://github.com/tuna-os/tromso/actions/runs/2)" in tromso
    assert "on `testing`" not in tromso
    ohio = next(r for r in rows if "tuna-os/ohio)" in r)
    assert "[✅ 2026-09-02](https://github.com/tuna-os/ohio/actions/runs/7) on `testing`" in ohio
    assert "[❌ 2026-09-01](https://github.com/tuna-os/brussels/actions/runs/8)" in xfce
    assert "| KDE |" in tromso and "| XFCE |" in xfce
    assert "[tromso](https://github.com/tuna-os/tromso)" in tromso
    assert '<img width="28" alt="" src="https://tunaos.org/img/buildstream/tromso/tromso-logo.svg" />' in tromso
    assert '<img width="28" alt="" src="https://tunaos.org/img/buildstream/brussels/brussels-logo.svg" />' in xfce
    assert '<img width="28" alt="" src="https://tunaos.org/img/buildstream/athens/athens-logo.svg" />' in athens
    assert "[✅ 2026-09-02](https://github.com/tuna-os/athens/actions/runs/6) on `bst`" in athens
    assert "[athens](https://github.com/tuna-os/athens)" in athens
    # No declared mark: an empty brand cell, not an image that cannot load.
    snapper = next(r for r in rows if "`ghcr.io/tuna-os/snapper`" in r)
    assert snapper.startswith("|  | `ghcr.io/tuna-os/snapper` |")
    header = [l for l in proc.stdout.splitlines() if l.startswith("| Brand")]
    assert header == ["| Brand | Image or target | Project | Desktop | Availability | Latest build |"]


def test_a_fetch_failure_is_not_fetched_not_a_verdict(tmp_path):
    """A cross-repo read the token cannot make must not become a verdict."""
    proc = render(tmp_path, 'echo "HTTP 403" >&2; exit 1\n')
    assert proc.returncode == 0, proc.stderr
    rows = [l for l in proc.stdout.splitlines() if "`ghcr.io" in l]
    assert len(rows) == len([s for s in siblings() if s.get("image")])
    for row in rows:
        assert "⬜ not fetched" in row and "❌" not in row and "✅" not in row


def test_no_family_images_means_no_table(tmp_path):
    empty = tmp_path / "build-config.json"
    empty.write_text('{"config": {}, "variants": [], "sibling_images": []}')
    proc = render(tmp_path, "exit 1\n", config=empty)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == ""


def test_a_green_build_older_than_the_freshness_limit_is_flagged_not_green(tmp_path):
    """tromso's green run is 2026-09-01; nine days later it is not current evidence."""
    proc = render(tmp_path, CANNED, today="2026-09-10")
    assert proc.returncode == 0, proc.stderr
    tromso = next(l for l in proc.stdout.splitlines() if "`ghcr.io/tuna-os/tromso`" in l)
    assert "[⚠️ 2026-09-01, 9 days old](https://github.com/tuna-os/tromso/actions/runs/2)" in tromso
    assert "✅" not in tromso
    assert "A green build older than 2 days shows ⚠️ and its age." in proc.stdout


def test_a_red_build_stays_red_however_old(tmp_path):
    proc = render(tmp_path, CANNED, today="2026-12-31")
    brussels = next(l for l in proc.stdout.splitlines() if "`ghcr.io/tuna-os/brussels`" in l)
    assert "[❌ 2026-09-01](https://github.com/tuna-os/brussels/actions/runs/8)" in brussels


def test_a_green_build_within_the_limit_is_green(tmp_path):
    proc = render(tmp_path, CANNED, today="2026-09-03")
    tromso = next(l for l in proc.stdout.splitlines() if "`ghcr.io/tuna-os/tromso`" in l)
    assert "[✅ 2026-09-01](" in tromso


def test_build_branch_is_only_for_a_published_image_and_must_be_a_branch_name():
    """`branch` names where the verdict runs live; a local target has none."""
    config = primary_config.load(CONFIG)
    ohio = next(s for s in config["sibling_images"] if s["id"] == "ohio")
    assert ohio["branch"] == "testing"
    local = json.loads(json.dumps(ohio))
    for key in ("image", "workflow", "branch", "installer_tag"):
        del local[key]
    local["target"] = "oci/ohio.bst"
    for sibling, value, message in ((local, "main", "only a published image"),
                                    (ohio, "testing; rm -rf", "expected a branch name")):
        broken = json.loads(json.dumps(config))
        index = next(i for i, s in enumerate(broken["sibling_images"]) if s["id"] == sibling["id"])
        broken["sibling_images"][index] = {**sibling, "branch": value}
        with pytest.raises(primary_config.ConfigError, match=message):
            primary_config.validate(broken)
