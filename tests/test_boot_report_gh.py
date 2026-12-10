#!/usr/bin/env python3
"""Unit tests for the gh/podman plumbing of scripts/generate-boot-report.py.

tests/python/test_generate_boot_report.py covers the pure report logic
(age_marker, status_emoji, render_report, ...). It never calls the module's
subprocess doors, so the entire API-touching half — gh/gh_json wrappers,
artifact download, workflow/job lookups, the podman wishlist extractor,
screenshot commit/previous-hash, and branch pruning — sat at 0% and the
script at 47% overall.

Everything here mocks subprocess.run at the module level; nothing touches a
network, a `gh` binary, or a container. Mirrors the mocking pattern of
tests/test_matrix_status_fetch.py (mock the only door outside).

The module reads GITHUB_REPOSITORY / REPORT_DATE / PREVIOUS_BRANCH at import
time, so it is loaded via importlib with those env vars set — same as
tests/python/test_generate_boot_report.py.
"""

import base64
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

# Assigned, not setdefault. These three are the module's entire configuration,
# read once at import, and setdefault yields to whatever the environment
# already has -- which under Actions means GITHUB_REPOSITORY arrives as the
# real "tuna-os/tunaOS" instead of the fixture below. The suite then passed
# locally (where the var is unset) and failed in CI on nothing but the capital
# O. That went unnoticed because a collection error was aborting the whole
# pytest run before these tests executed at all; see pytest.ini.
os.environ["GITHUB_REPOSITORY"] = "tuna-os/tunaos"
os.environ["REPORT_DATE"] = "2026-08-10"
os.environ["PREVIOUS_BRANCH"] = "boot/2026-08-03"

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "generate-boot-report.py"
_spec = importlib.util.spec_from_file_location("generate_boot_report_gh", _SCRIPT)
gbr = importlib.util.module_from_spec(_spec)
sys.modules["generate_boot_report_gh"] = gbr
_spec.loader.exec_module(gbr)


def _completed(stdout="", returncode: int = 0) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(args=["gh"], returncode=returncode, stdout=stdout)


def _combo() -> gbr.Combo:
    return gbr.Combo(variant="yellowfin", flavor="gnome", build_iso=True, build_qcow2=True)


class TestGhWrapper(unittest.TestCase):
    """The `gh` subprocess wrapper: arg shape, kwargs passthrough."""

    def test_prefixes_command_with_gh(self):
        cp = _completed()
        with mock.patch.object(gbr.subprocess, "run", return_value=cp) as run:
            out = gbr.gh("api", "/repos/x/actions/runs")
        self.assertIs(out, cp)
        self.assertEqual(run.call_args.args[0], ["gh", "api", "/repos/x/actions/runs"])
        self.assertEqual(run.call_args.kwargs["capture_output"], True)
        self.assertEqual(run.call_args.kwargs["text"], True)

    def test_forwards_extra_kwargs(self):
        with mock.patch.object(gbr.subprocess, "run", return_value=_completed()) as run:
            gbr.gh("run", "list", input="{}", check=True)
        self.assertEqual(run.call_args.kwargs.get("input"), "{}")
        self.assertEqual(run.call_args.kwargs.get("check"), True)


class TestGhJson(unittest.TestCase):
    """gh_json: parse stdout, propagate failures."""

    def test_parses_json(self):
        with mock.patch.object(gbr.subprocess, "run",
                               return_value=_completed('{"a": 1}')) as run:
            self.assertEqual(gbr.gh_json("run", "list"), {"a": 1})
        self.assertEqual(run.call_args.args[0][0], "gh")

    def test_nonzero_exit_raises(self):
        bad = _completed("", returncode=1)
        bad.check_returncode = lambda: (_ for _ in ()).throw(
            subprocess.CalledProcessError(1, "gh"))
        with mock.patch.object(gbr.subprocess, "run", return_value=bad):
            with self.assertRaises(subprocess.CalledProcessError):
                gbr.gh_json("run", "list")

    def test_invalid_json_raises(self):
        with mock.patch.object(gbr.subprocess, "run", return_value=_completed("nope")):
            with self.assertRaises(json.JSONDecodeError):
                gbr.gh_json("run", "list")


class TestFetchLatestArtifact(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dest = Path(self._tmp.name)

    def _artifact(self, run_id=7, created="2026-08-09T00:00:00Z"):
        return {"artifacts": [{
            "id": 99,
            "name": "yellowfin-gnome-boot-screenshot",
            "workflow_run": {"id": run_id},
            "created_at": created,
        }]}

    @staticmethod
    def _zip(files):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            for name, data in files.items():
                zf.writestr(name, data)
        return buf.getvalue()

    def test_no_artifacts_returns_none(self):
        with mock.patch.object(gbr.subprocess, "run",
                               return_value=_completed("{}")):
            self.assertIsNone(gbr.fetch_latest_artifact("boot", self.dest))

    def test_expired_artifact_returns_none(self):
        art = self._artifact()
        art["artifacts"][0]["expired"] = True
        with mock.patch.object(gbr.subprocess, "run",
                               return_value=_completed(json.dumps(art))) as run:
            self.assertIsNone(gbr.fetch_latest_artifact("boot", self.dest))
        # expired artifacts must not be downloaded
        self.assertEqual(run.call_count, 1)

    def test_download_failure_returns_none(self):
        responses = [
            _completed(json.dumps(self._artifact())),
            _completed(b"", returncode=1),
        ]
        with mock.patch.object(gbr.subprocess, "run", side_effect=responses) as run:
            self.assertIsNone(gbr.fetch_latest_artifact("boot", self.dest))
        # the artifact zip API was attempted with the listed artifact id
        self.assertIn("/artifacts/99/zip", run.call_args.args[0][-1])

    def test_missing_screenshot_file_returns_none(self):
        responses = [
            _completed(json.dumps(self._artifact())),
            _completed(self._zip({"10-ready.png": b"png"})),
        ]
        with mock.patch.object(gbr.subprocess, "run", side_effect=responses):
            self.assertIsNone(gbr.fetch_latest_artifact("boot", self.dest))

    def test_success_returns_info(self):
        responses = [
            _completed(json.dumps(self._artifact())),
            _completed(self._zip({"screenshot.png": b"png"})),
        ]
        with mock.patch.object(gbr.subprocess, "run", side_effect=responses):
            info = gbr.fetch_latest_artifact("yellowfin-gnome-boot-screenshot", self.dest)
        self.assertIsNotNone(info)
        self.assertEqual(info["run_id"], 7)
        self.assertEqual(info["created"], "2026-08-09T00:00:00Z")
        self.assertTrue(info["path"].is_file())
        self.assertEqual(info["path"].read_bytes(), b"png")

    def test_nested_member_is_found_by_basename(self):
        responses = [
            _completed(json.dumps(self._artifact())),
            _completed(self._zip({"evidence/yellowfin/gnome/amd64/10-ready.png": b"png"})),
        ]
        with mock.patch.object(gbr.subprocess, "run", side_effect=responses):
            info = gbr.fetch_latest_artifact("boot", self.dest, "10-ready.png")
        self.assertIsNotNone(info)
        self.assertEqual(info["path"].read_bytes(), b"png")

    def test_bad_zip_returns_none(self):
        responses = [
            _completed(json.dumps(self._artifact())),
            _completed(b"not a zip"),
        ]
        with mock.patch.object(gbr.subprocess, "run", side_effect=responses):
            self.assertIsNone(gbr.fetch_latest_artifact("boot", self.dest))


class TestWorkflowLookups(unittest.TestCase):
    def test_latest_workflow_run_returns_first(self):
        data = {"workflow_runs": [{"id": 1, "conclusion": "success"}]}
        with mock.patch.object(gbr.subprocess, "run",
                               return_value=_completed(json.dumps(data))):
            run = gbr.latest_workflow_run("build-yellowfin.yml")
        self.assertEqual(run["id"], 1)

    def test_empty_runs_returns_none(self):
        with mock.patch.object(gbr.subprocess, "run", return_value=_completed("{}")):
            self.assertIsNone(gbr.latest_workflow_run("build-yellowfin.yml"))

    def test_exception_returns_none(self):
        with mock.patch.object(gbr.subprocess, "run", side_effect=OSError("boom")):
            self.assertIsNone(gbr.latest_workflow_run("build-yellowfin.yml"))

    def test_build_status_for_delegates(self):
        data = {"workflow_runs": [{"id": 3, "conclusion": "failure"}]}
        with mock.patch.object(gbr, "latest_workflow_run",
                               return_value={"id": 3}) as lwr, \
             mock.patch.object(gbr.subprocess, "run",
                               return_value=_completed(json.dumps(data))):
            out = gbr.build_status_for("yellowfin")
        self.assertEqual(out["id"], 3)
        lwr.assert_called_once_with("build-yellowfin.yml")


class TestE2EStatus(unittest.TestCase):
    def setUp(self):
        gbr._E2E_JOBS_CACHE = None

    def _run(self, run_id=9, conclusion="success"):
        return {"id": run_id, "conclusion": conclusion, "html_url": "https://run/9"}

    def _jobs(self, names):
        return {"jobs": [{"name": n, "conclusion": "success", "html_url": f"https://job/{n}"}
                         for n in names]}

    def test_no_run_returns_none(self):
        with mock.patch.object(gbr, "build_status_for", return_value=None), \
             mock.patch.object(gbr, "_candidate_build_runs", return_value=[]), \
             mock.patch.object(gbr, "latest_workflow_run", return_value=None):
            self.assertIsNone(gbr.e2e_status_for("yellowfin", "gnome"))

    def test_matching_job_found(self):
        run = self._run()
        with mock.patch.object(gbr, "_run_jobs", return_value=self._jobs(
                ["E2E yellowfin:gnome", "E2E yellowfin:kde"])["jobs"]), \
             mock.patch.object(gbr, "_candidate_build_runs", return_value=[]), \
             mock.patch.object(gbr, "latest_workflow_run", return_value=run):
            out = gbr.e2e_status_for("yellowfin", "gnome")
        self.assertEqual(out["conclusion"], "success")
        self.assertIn("job/E2E yellowfin:gnome", out["html_url"])

    def test_no_matching_job_reports_unproven(self):
        """A run whose matrix never contained our combo proves nothing about
        it — falling back to the run's top-level conclusion would report
        green for a cell that never ran (the honest-scoreboard rule the
        source now states at the fallback site)."""
        run = self._run()
        with mock.patch.object(gbr, "_run_jobs", return_value=self._jobs(
                ["E2E bonito:gnome"])["jobs"]), \
             mock.patch.object(gbr, "_candidate_build_runs", return_value=[]), \
             mock.patch.object(gbr, "latest_workflow_run", return_value=run):
            self.assertIsNone(gbr.e2e_status_for("yellowfin", "gnome"))

    def test_jobs_fetch_error_reports_unproven(self):
        """If the job list cannot be fetched we cannot know our cell ran;
        same rule — no borrowed green from the run conclusion."""
        run = self._run()
        with mock.patch.object(gbr, "_run_jobs", return_value=[]), \
             mock.patch.object(gbr, "_candidate_build_runs", return_value=[]), \
             mock.patch.object(gbr, "latest_workflow_run", return_value=run):
            self.assertIsNone(gbr.e2e_status_for("yellowfin", "gnome"))

    def test_cache_avoids_second_fetch(self):
        gbr._E2E_JOBS_CACHE = None
        run = self._run()
        with mock.patch.object(gbr.subprocess, "run",
                               return_value=_completed(json.dumps(
                                   self._jobs(["E2E yellowfin:gnome"])))) as srun:
            gbr._run_jobs(run["id"])
            gbr._run_jobs(run["id"])
        # One jobs fetch total: second call hits the cache.
        self.assertEqual(srun.call_count, 1)

    def test_jobs_fetch_follows_pagination(self):
        gbr._E2E_JOBS_CACHE = None
        page1 = {"total_count": 51, "jobs": [
            {"name": "E2E yellowfin:gnome", "conclusion": "success"}
        ] * 50}
        page2 = {"total_count": 51, "jobs": [
            {"name": "ISO yellowfin:kde", "conclusion": "failure"}
        ]}
        responses = [_completed(json.dumps(page1)), _completed(json.dumps(page2))]
        with mock.patch.object(gbr.subprocess, "run", side_effect=responses) as srun:
            jobs = gbr._run_jobs(123)
        self.assertEqual(len(jobs), 51)
        self.assertEqual(srun.call_count, 2)
        self.assertIn("page=2", srun.call_args.args[0][-1])


class TestExtractWishlist(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_podman_create_failure_returns_empty(self):
        with mock.patch.object(gbr.subprocess, "run",
                               return_value=_completed("", returncode=1)):
            self.assertEqual(gbr.extract_wishlist("yellowfin", "gnome", self.root), [])

    def test_podman_cp_failure_returns_empty(self):
        responses = [_completed("cid123"), _completed("", returncode=1), _completed()]
        with mock.patch.object(gbr.subprocess, "run", side_effect=responses) as run:
            self.assertEqual(gbr.extract_wishlist("yellowfin", "gnome", self.root), [])
        # container is still cleaned up
        self.assertIn("rm", run.call_args.args[0])

    def test_missing_host_file_returns_empty(self):
        responses = [_completed("cid123"), _completed(), _completed()]
        with mock.patch.object(gbr.subprocess, "run", side_effect=responses):
            self.assertEqual(gbr.extract_wishlist("yellowfin", "gnome", self.root), [])

    def test_parses_dedupes_and_strips_comments(self):
        host = self.root / "missing-yellowfin.txt"
        host.write_text("# header\nzlib\nabc\nzlib\n\n  def \n")
        responses = [_completed("cid123"), _completed(), _completed()]
        with mock.patch.object(gbr.subprocess, "run", side_effect=responses):
            names = gbr.extract_wishlist("yellowfin", "gnome", self.root)
        self.assertEqual(names, ["abc", "def", "zlib"])


class TestCommitScreenshot(unittest.TestCase):
    def test_missing_local_file_returns_false(self):
        with mock.patch.object(gbr.subprocess, "run") as run:
            self.assertFalse(gbr.commit_screenshot(Path("/nonexistent.png"), "boot/x.png"))
        run.assert_not_called()

    def test_put_failure_returns_false(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "shot.png"
            p.write_bytes(b"\x89PNG")
            responses = [_completed('"abc123"'), _completed("", returncode=1)]
            with mock.patch.object(gbr.subprocess, "run", side_effect=responses):
                self.assertFalse(gbr.commit_screenshot(p, "boot/2026-08-10/yellowfin-gnome-iso.png"))

    def test_put_success_includes_sha_when_present(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "shot.png"
            p.write_bytes(b"\x89PNG")
            responses = [_completed("abc123"), _completed()]
            with mock.patch.object(gbr.subprocess, "run", side_effect=responses) as run:
                self.assertTrue(gbr.commit_screenshot(p, "boot/2026-08-10/yellowfin-gnome-iso.png"))
            payload = json.loads(run.call_args.kwargs["input"])
            self.assertEqual(payload["sha"], "abc123")
            self.assertEqual(payload["branch"], "screenshots")

    def test_put_success_without_existing_sha(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "shot.png"
            p.write_bytes(b"\x89PNG")
            responses = [_completed("", returncode=1), _completed()]
            with mock.patch.object(gbr.subprocess, "run", side_effect=responses) as run:
                self.assertTrue(gbr.commit_screenshot(p, "boot/2026-08-10/yellowfin-gnome-iso.png"))
            payload = json.loads(run.call_args.kwargs["input"])
            self.assertNotIn("sha", payload)


class TestFetchPreviousHash(unittest.TestCase):
    def _content_entry(self, raw: bytes) -> dict:
        return {"content": base64.b64encode(raw).decode("ascii")}

    def test_no_previous_branch_returns_none(self):
        with mock.patch.object(gbr, "PREVIOUS_BRANCH_PATH", ""):
            with mock.patch.object(gbr.subprocess, "run") as run:
                self.assertIsNone(gbr.fetch_previous_hash("boot/2026-08-10/x.png"))
            run.assert_not_called()

    def test_api_failure_returns_none(self):
        with mock.patch.object(gbr.subprocess, "run", return_value=_completed("", returncode=1)):
            self.assertIsNone(gbr.fetch_previous_hash("boot/2026-08-10/x.png"))

    def test_invalid_json_returns_none(self):
        with mock.patch.object(gbr.subprocess, "run", return_value=_completed("nope")):
            self.assertIsNone(gbr.fetch_previous_hash("boot/2026-08-10/x.png"))

    def test_empty_content_returns_none(self):
        with mock.patch.object(gbr.subprocess, "run",
                               return_value=_completed(json.dumps(self._content_entry(b"")))):
            self.assertIsNone(gbr.fetch_previous_hash("boot/2026-08-10/x.png"))

    def test_returns_sha256_of_decoded_content(self):
        raw = b"\x89PNG-bytes"
        with mock.patch.object(gbr.subprocess, "run",
                               return_value=_completed(json.dumps(self._content_entry(raw)))) as run:
            out = gbr.fetch_previous_hash("boot/2026-08-10/x.png")
        self.assertEqual(out, hashlib.sha256(raw).hexdigest())
        # prev path substituted
        self.assertIn("2026-08-03", run.call_args.args[0][2])


class TestPruneScreenshotsBranch(unittest.TestCase):
    def test_api_failure_returns_silently(self):
        with mock.patch.object(gbr.subprocess, "run", return_value=_completed("", returncode=1)):
            gbr.prune_screenshots_branch()  # must not raise

    def test_invalid_json_returns_silently(self):
        with mock.patch.object(gbr.subprocess, "run", return_value=_completed("nope")):
            gbr.prune_screenshots_branch()

    def test_non_list_returns_silently(self):
        with mock.patch.object(gbr.subprocess, "run", return_value=_completed("{}")):
            gbr.prune_screenshots_branch()

    def _entries(self, names):
        return [{"name": n, "type": "dir"} for n in names] + \
               [{"name": "README.md", "type": "file"}]

    def test_deletes_only_dirs_beyond_keep_weeks(self):
        # 2026-08-10 is newest; keep 4 → delete 2026-08-03 and older, keep
        # 2026-08-10 / 08-09 / 08-08 / 08-07.
        dirs = ["2026-08-10", "2026-08-09", "2026-08-08", "2026-08-07",
                "2026-08-03", "2026-08-02"]
        files = [{"name": "x.png", "type": "file", "sha": "s1"}]
        list_resp = _completed(json.dumps(self._entries(dirs)))
        dir_resp = _completed(json.dumps(files))
        del_resp = _completed()
        responses = [list_resp, dir_resp, del_resp, dir_resp, del_resp]
        with mock.patch.object(gbr.subprocess, "run", side_effect=responses) as run:
            gbr.prune_screenshots_branch(keep_weeks=4)
        deletes = [c.args[0] for c in run.call_args_list
                   if c.args[0][:2] == ["gh", "api"] and "--method" in c.args[0]
                   and c.args[0][c.args[0].index("--method") + 1] == "DELETE"]
        # exactly the two stale dirs' files
        self.assertEqual(len(deletes), 2)
        for d in deletes:
            self.assertIn("2026-08-0", "".join(d))
        self.assertNotIn("2026-08-10", "".join(deletes[0]))


class TestRenderComboRowScreenshots(unittest.TestCase):
    def test_row_with_screenshots_and_change_tags(self):
        combo = _combo()
        now = "2026-08-09T00:00:00Z"
        iso = {"created": now, "url": "https://img/iso", "run_id": 7}
        qcow2 = {"created": now, "url": "https://img/qcow2", "run_id": 8}
        build = {"conclusion": "success", "html_url": "https://run/build"}
        e2e = {"conclusion": "failure", "html_url": "https://run/e2e"}
        row = gbr.render_combo_row(combo, iso, qcow2, True, False, build, e2e)
        self.assertIn("| ISO Boot | QCOW2 Boot |", row)
        self.assertIn("✨ changed", row)
        self.assertIn("= same", row)
        self.assertIn(f"ghcr.io/{gbr.REPO_OWNER}/yellowfin:gnome", row)
        self.assertIn(f"[run](https://github.com/{gbr.REPO}/actions/runs/7)", row)

    def test_row_without_screenshots(self):
        combo = _combo()
        row = gbr.render_combo_row(combo, None, None, None, None, None, None)
        self.assertIn("_no screenshots available for this combo_", row)

    def test_cell_none_is_not_available(self):
        combo = _combo()
        row = gbr.render_combo_row(combo, None, {"created": "N/A", "url": "u", "run_id": 1},
                                   None, None, None, None)
        self.assertIn("_not available_", row)


class TestLoadCombosFallback(unittest.TestCase):
    YAML = """\
variants:
  - id: yellowfin
    flavors:
      - id: gnome
        build_iso: true
        build_qcow2: false
      - id: kde
        build_qcow2: true
      - id: headless
        build_iso: false
        build_qcow2: false
"""

    def setUp(self):
        import yaml
        # Matrix input now crosses the primary TOML loader. Keep the real
        # projection and report flag logic; only replace the parsed source.
        document = gbr.tunaos_config.load()
        variant = document["variants"]["yellowfin"]
        variant["flavors"] = [
            {"stage": 2, "build_image": True, **flavor}
            for flavor in yaml.safe_load(self.YAML)["variants"][0]["flavors"]
        ]
        # The reduced flavor list has no weekly flavors; drop the cadence keys that name them.
        variant.pop("weekly_flavors", None)
        variant.pop("weekly_day", None)
        document["variants"] = {"yellowfin": variant}
        # Keep optional source references within this deliberately reduced matrix.
        document["package_catalogs"] = {
            name: catalog for name, catalog in document.get("package_catalogs", {}).items()
            if catalog["variant"] in document["variants"]
        }
        document["iso_groups"] = []  # No grouped ISO in this deliberately small report fixture.
        # This report-only fixture has no builder presentation. Do not retain
        # stock facet/default references after replacing its matrix flavors.
        document.pop("iso_builder", None)
        document.pop("flavor_metadata", None)
        document.pop("flatpak_preinstall", None)
        document.pop("installer_medium", None)  # its cells name flavors this reduced matrix drops
        document["tuna_rollout"] = {"yellowfin": document["tuna_rollout"]["yellowfin"]}
        patcher = mock.patch.object(gbr.tunaos_config, "load", return_value=document)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _patch_path(self):
        cfg = mock.MagicMock()
        cfg.read_text.return_value = self.YAML
        return mock.patch.object(gbr.pathlib, "Path", return_value=cfg)

    def test_loads_combos_honoring_flags(self):
        with self._patch_path():
            combos = gbr.load_combos()
        self.assertEqual(
            [(c.variant, c.flavor, c.build_iso, c.build_qcow2) for c in combos],
            [("yellowfin", "gnome", True, False),
             ("yellowfin", "kde", False, True)],
        )
        # headless flavor sets neither flag → skipped
        self.assertEqual(len(combos), 2)

    def test_weekly_qcow2_matrix_enables_artifact_lookup_without_release_flag(self):
        workflow = """\
jobs:
  screenshot:
    strategy:
      matrix:
        include:
          - {variant: yellowfin, flavor: gnome}
"""
        config = mock.MagicMock()
        config.read_text.return_value = self.YAML
        screenshot = mock.MagicMock()
        screenshot.read_text.return_value = workflow

        def path_for(name):
            if str(name).endswith("weekly-qcow2-screenshots.yml"):
                return screenshot
            return config

        with mock.patch.object(gbr.pathlib, "Path", side_effect=path_for):
            combos = gbr.load_combos()

        gnome = next(c for c in combos if c.flavor == "gnome")
        self.assertFalse(gnome.build_qcow2)
        self.assertTrue(gnome.qcow2_screenshot)

    def test_yaml_missing_falls_back_to_pip_install(self):
        def pip_install(cmd, *a, **kw):
            # Simulate a successful pip install making yaml importable again.
            sys.modules.pop("yaml", None)
            return subprocess.CompletedProcess(cmd, 0)

        with self._patch_path(), \
             mock.patch.dict(sys.modules, {"yaml": None}), \
             mock.patch.object(gbr.subprocess, "run", side_effect=pip_install) as run:
            combos = gbr.load_combos()
        self.assertEqual(len(combos), 2)
        self.assertEqual(run.call_args.args[0][:4],
                         [sys.executable, "-m", "pip", "install"])


class TestPruneScreenshotsBranchExtra(unittest.TestCase):
    def test_dir_listing_failure_skips_dir(self):
        dirs = ["2026-08-10", "2026-08-09", "2026-08-08", "2026-08-07",
                "2026-08-02"]
        entries = [{"name": n, "type": "dir"} for n in dirs]
        list_resp = _completed(json.dumps(entries))
        fail_resp = _completed("", returncode=1)
        with mock.patch.object(gbr.subprocess, "run",
                               side_effect=[list_resp, fail_resp]) as run:
            gbr.prune_screenshots_branch(keep_weeks=4)
        # no DELETE issued when the stale dir listing fails
        self.assertNotIn("DELETE", run.call_args.args[0])

    def test_non_file_entries_skipped(self):
        dirs = ["2026-08-10", "2026-08-09", "2026-08-08", "2026-08-07",
                "2026-08-02"]
        entries = [{"name": n, "type": "dir"} for n in dirs]
        dir_contents = [{"name": "subdir", "type": "dir"},
                        {"name": "x.png", "type": "file", "sha": "s1"}]
        list_resp = _completed(json.dumps(entries))
        dir_resp = _completed(json.dumps(dir_contents))
        del_resp = _completed()
        with mock.patch.object(gbr.subprocess, "run",
                               side_effect=[list_resp, dir_resp, del_resp]) as run:
            gbr.prune_screenshots_branch(keep_weeks=4)
        # exactly one DELETE: the file, not the nested dir
        deletes = [c.args[0] for c in run.call_args_list
                   if "--method" in c.args[0] and c.args[0][c.args[0].index("--method") + 1] == "DELETE"]
        self.assertEqual(len(deletes), 1)
        self.assertIn("x.png", " ".join(deletes[0]))


class TestMain(unittest.TestCase):
    def test_weekly_capture_is_fetched_when_release_qcow2_is_disabled(self):
        import io
        combo = gbr.Combo(
            variant="yellowfin",
            flavor="kde",
            build_iso=False,
            build_qcow2=False,
            qcow2_screenshot=True,
        )
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "work"
            work.mkdir()
            with mock.patch.object(gbr, "load_combos", return_value=[combo]), \
                 mock.patch.object(gbr.tempfile, "mkdtemp", return_value=str(work)), \
                 mock.patch.object(gbr, "build_status_for", return_value=None), \
                 mock.patch.object(gbr, "e2e_status_for", return_value=None), \
                 mock.patch.object(gbr, "fetch_latest_artifact", return_value=None) as fetch, \
                 mock.patch.object(gbr, "extract_wishlist", return_value=[]), \
                 mock.patch.object(gbr, "prune_screenshots_branch"), \
                 mock.patch.object(sys, "stdout", new_callable=io.StringIO), \
                 mock.patch.object(sys, "stderr", new_callable=io.StringIO):
                rc = gbr.main()

        self.assertEqual(rc, 0)
        fetch.assert_called_once_with("yellowfin-kde-qcow2-boot-screenshot", work)

    def test_full_run_returns_zero(self):
        import io
        combo = _combo()
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "work"
            work.mkdir()
            with mock.patch.object(gbr, "load_combos", return_value=[combo]), \
                 mock.patch.object(gbr.tempfile, "mkdtemp", return_value=str(work)), \
                 mock.patch.object(gbr, "build_status_for",
                                   return_value={"conclusion": "success", "html_url": "https://b"}), \
                 mock.patch.object(gbr, "e2e_status_for", return_value=None), \
                 mock.patch.object(gbr, "fetch_latest_artifact", return_value=None), \
                 mock.patch.object(gbr, "extract_wishlist", return_value=[]), \
                 mock.patch.object(gbr, "prune_screenshots_branch") as prune, \
                 mock.patch.object(sys, "stdout", new_callable=io.StringIO) as out, \
                 mock.patch.object(sys, "stderr", new_callable=io.StringIO):
                rc = gbr.main()
        self.assertEqual(rc, 0)
        self.assertIn("yellowfin", out.getvalue())
        self.assertIn("no screenshots available", out.getvalue())
        prune.assert_called_once()


    def test_full_run_with_screenshots_and_prune_error(self):
        import io
        combo = _combo()
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "work"
            work.mkdir()
            shot = work / "shot.png"
            shot.write_bytes(b"\x89PNG")
            info = {"path": shot, "created": "2026-08-09T00:00:00Z", "run_id": 7}
            with mock.patch.object(gbr, "load_combos", return_value=[combo]), \
                 mock.patch.object(gbr.tempfile, "mkdtemp", return_value=str(work)), \
                 mock.patch.object(gbr, "build_status_for",
                                   return_value={"conclusion": "success", "html_url": "https://b"}), \
                 mock.patch.object(gbr, "e2e_status_for", return_value=None), \
                 mock.patch.object(gbr, "fetch_latest_artifact", return_value=info), \
                 mock.patch.object(gbr, "commit_screenshot", return_value=True), \
                 mock.patch.object(gbr, "fetch_previous_hash", return_value=None), \
                 mock.patch.object(gbr, "extract_wishlist", return_value=[]), \
                 mock.patch.object(gbr, "prune_screenshots_branch",
                                   side_effect=OSError("boom")) as prune, \
                 mock.patch.object(sys, "stdout", new_callable=io.StringIO) as out, \
                 mock.patch.object(sys, "stderr", new_callable=io.StringIO):
                rc = gbr.main()
        self.assertEqual(rc, 0)
        self.assertIn("| ISO Boot | QCOW2 Boot |", out.getvalue())
        prune.assert_called_once()  # prune raised; main swallowed it


if __name__ == "__main__":
    unittest.main()
