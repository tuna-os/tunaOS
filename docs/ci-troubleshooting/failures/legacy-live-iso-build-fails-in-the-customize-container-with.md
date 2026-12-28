---
symptom: "Live ISO `build` fails in the customize container with `curl: (6) Could not resolve host: github.com` from `fetch-installer-bundle.sh`, `exit status 6` (runs 45623033167, 45630357933, 45637063625 on one PR; a sibling branch passed the same step in run 45626461858)"
area: "installer"
---

# Live ISO `build` fails in the customize container with …

**Symptom:** Live ISO `build` fails in the customize container with `curl: (6) Could not resolve host: github.com` from `fetch-installer-bundle.sh`, `exit status 6` (runs 45623033167, 45630357933, 45637063625 on one PR; a sibling branch passed the same step in run 45626461858)

**Measured cause:** `curl --retry 3` does not retry exit 6, so one DNS failure inside the container ended the build.

**Fix:** The fetcher passes `--retry-all-errors --retry-delay 10`; `test_issue_2536_installer_asset_integrity.py` pins it.
