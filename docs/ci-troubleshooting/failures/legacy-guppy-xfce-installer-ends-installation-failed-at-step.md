---
symptom: "guppy-xfce installer ends `Installation failed` at step `configure`: `useradd: cannot create directory /var`, exit status 12, `code: user_failed` (iso-builder run 43562471545, both legs)"
area: "installer"
---

# guppy-xfce installer ends `Installation failed` at step `configure` …

**Symptom:** guppy-xfce installer ends `Installation failed` at step `configure`: `useradd: cannot create directory /var`, exit status 12, `code: user_failed` (iso-builder run 43562471545, both legs)

**Measured cause:** Gentoo's `sys-apps/shadow` sets `CREATE_HOME yes` in `/etc/login.defs`. The installer runs `useradd --root <deploy>` without `--create-home`, but the target's login.defs creates the home anyway, through `/home` to `/var/home`, which does not exist under `--root`.

**Fix:** `Containerfile.gentoo` sets `CREATE_HOME no` in the desktop stage. `test_guppy_login_defs_does_not_create_homes` pins it. A guppy image built before this still fails.
