---
symptom: "`Unit Tests` fails on the #3668 F3d stack with `tests/test_identity_publish_integration.py::test_primary_identity_and_publish_destination_share_the_consumer_path - ConfigError: defaults.branding: unknown keys []; missing keys ['plymouth']` (run 40069984759)"
area: "boot"
legacy_row: 61
---

# `Unit Tests` fails on the #3668 F3d stack with …

**Symptom:** `Unit Tests` fails on the #3668 F3d stack with `tests/test_identity_publish_integration.py::test_primary_identity_and_publish_destination_share_the_consumer_path - ConfigError: defaults.branding: unknown keys []; missing keys ['plymouth']` (run 40069984759)

**Root cause:** F3d makes `plymouth` a required `[defaults.branding]` key. The integration test, added lower in the stack, replaced the whole `[defaults.branding]` table with the four URLs, so the fork it built no longer had the required key

**Fix:** Update only the URL keys (`fork["defaults"]["branding"].update(...)`), as `tests/test_identity_config.py` already does. Search the tests for `["defaults"]["branding"] =` when a branding key becomes required
