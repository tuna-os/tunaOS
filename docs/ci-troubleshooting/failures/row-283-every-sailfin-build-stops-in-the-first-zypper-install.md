---
symptom: "Every `sailfin` build stops in the first `zypper install` of `Containerfile.opensuse` with `Choose from above solutions by number or cancel [1/2/3/4/c/d/?] (c): c` (PR [#6258](https://github.com/tuna-os/tunaOS/pull/6258), `sailfin:tuna`, 2026-12-25). The job log tail cuts off the `Problem:` lines."
area: "workflow"
legacy_row: 283
---

# Every `sailfin` build stops in the first `zypper install` of `Containerfile.opensuse` …

**Symptom:** Every `sailfin` build stops in the first `zypper install` of `Containerfile.opensuse` with `Choose from above solutions by number or cancel [1/2/3/4/c/d/?] (c): c` (PR [#6258](https://github.com/tuna-os/tunaOS/pull/6258), `sailfin:tuna`, 2026-12-25). The job log tail cuts off the `Problem:` lines.

**Measured cause:** `registry.opensuse.org/opensuse/tumbleweed:latest` had `crypto-policies` `20250714.cd6043a-10.1`, the OSS repo only `-9.1`, and `crypto-policies-scripts` requires the exact version. The solver needs a downgrade, and non-interactive zypper cancels. Measured with the image's own zypper in a user namespace.

**Fix:** The first install passes `--allow-downgrade`. `--oldpackage` does not clear the prompt.
