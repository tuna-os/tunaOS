---
symptom: "none carried a usable 'sbom-yellowfin-niri-linux-amd64'"
area: "workflow"
---

# A release stream stops a week after its build starts to fail

**Symptom:** `Generate Release` fails with `none carried a usable
'sbom-yellowfin-<desktop>-linux-amd64'`, and `release-parity` fails. For niri:
`none carried a usable 'sbom-yellowfin-niri-linux-amd64'` (issue #5819, runs
50110146848 to 50888348957); no release dated 2026-12-17 to 2026-12-21 exists.

**Cause:** the release needs an SBOM from a `build-yellowfin.yml` run of the
last seven days. The `yellowfin:niri` amd64 build failed from 2026-12-11 to
2026-12-21, first on the Qt 6.11 requirement of `polkit-kde` (row 147) and then
on `quickshell-git` (row 163). Releases dated 12-11 to 12-16 came from the SBOM
of 12-10 (run 48437716364) and the run stayed green, so the release workflow
said nothing until the SBOM left the window.

**Fix:** fix the failing build; the next green build restores the stream. The
cadence health gate now fails when the SBOM it used is three days old
(`SBOM_STALE_DAYS`), while the stream still releases. Test:
`tests/regressions/test_issue_5819_a_stale_sbom_fails_release_cadence.py`
