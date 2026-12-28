---
symptom: "A KDE image build fails in `install-desktop.sh kde` with `curl: (22) The requested URL returned error: 503` while `kcm-ublue.sh` fetches the oversteer udev rules (`canary bonito:kde`, PR [#6204](https://github.com/tuna-os/tunaOS/pull/6204))"
area: "desktop"
legacy_row: 267
---

# A KDE image build fails in `install-desktop.sh kde` with …

**Symptom:** A KDE image build fails in `install-desktop.sh kde` with `curl: (22) The requested URL returned error: 503` while `kcm-ublue.sh` fetches the oversteer udev rules (`canary bonito:kde`, PR [#6204](https://github.com/tuna-os/tunaOS/pull/6204))

**Measured cause:** `raw.githubusercontent.com` answered 503 for a short time and the `curl` calls in `kcm-ublue.sh` had no retry. Each of the three whole-build attempts hit one such 503. The same three URLs answered 200 later, so the pin was correct.

**Fix:** All three downloads in `kcm-ublue.sh` use `curl --retry 5`. `tests/regressions/test_issue_6090_kde_downloads_retry.py` serves one 503 per URL and requires the rules to install.
