---
symptom: "Every terminal on bonito 69f7e8a greets with `ujust bluefin-cli`, `Report an issue https://issues.projectbluefin.io/` and `Ask Bluefin https://ask.projectbluefin.io/`. A build can now stop with `ERROR: /etc/umotd/config.json still names another project`"
area: "build"
legacy_row: 88
---

# Every terminal on bonito 69f7e8a greets with `ujust bluefin-cli` …

**Symptom:** Every terminal on bonito 69f7e8a greets with `ujust bluefin-cli`, `Report an issue https://issues.projectbluefin.io/` and `Ask Bluefin https://ask.projectbluefin.io/`. A build can now stop with `ERROR: /etc/umotd/config.json still names another project`

**Root cause:** projectbluefin/common ships the umotd banner (`/etc/umotd/config.json`; newer common renames it uwelcome, `/etc/uwelcome/config.toml`) with Bluefin's links and recipe. Its compiled-in tips name Bluefin, Aurora, Bazzite and Universal Blue

**Fix:** `build_scripts/tunaos-login-banner.sh`, run by `90-image-info.sh`, writes our `BUG_REPORT_URL` and `DOCUMENTATION_URL`, drops `ujust bluefin-cli` and `ujust report`, and empties the tip presets. It stops the build when a banner config still names another project. For that error, find which upstream key changed and filter it in the script. `tests/bats/test_login_banner.bats`
