---
symptom: "`sudo: fisherman: command not found`"
area: "installer"
legacy_row: 2
---

# `sudo: fisherman: command not found`

**Symptom:** `sudo: fisherman: command not found`

**Root cause:** `command -v fisherman` (the gate check) ran as liveuser, whose PATH includes `/usr/local/bin`; `sudo fisherman` uses sudo's `secure_path`, which doesn't

**Fix:** Invoke `/usr/local/bin/fisherman` by full path under sudo
