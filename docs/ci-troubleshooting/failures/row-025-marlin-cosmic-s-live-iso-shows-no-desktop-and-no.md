---
symptom: "`marlin:cosmic`'s live ISO shows no desktop and no installer, while looking healthy by every usual check: greetd active, autologin succeeded (`pam_unix(greetd:session): session opened for user liveuser`), `graphical.target` active, **zero failed units**, `cosmic-greeter` inactive (correct — the live adapter masks it deliberately)"
area: "installer"
legacy_row: 25
---

# `marlin:cosmic`'s live ISO shows no desktop and no installer, while looking healthy by …

**Symptom:** `marlin:cosmic`'s live ISO shows no desktop and no installer, while looking healthy by every usual check: greetd active, autologin succeeded (`pam_unix(greetd:session): session opened for user liveuser`), `graphical.target` active, **zero failed units**, `cosmic-greeter` inactive (correct — the live adapter masks it deliberately)

**Root cause:** greetd's `source_profile` defaults to true, so it does not exec the session command — it wraps it in `/bin/sh -c '[ -f /etc/profile ] && . /etc/profile; ...; exec cosmic-session'`. MEASURED inside the guest over SSH: `859 S+ do_wait /bin/sh -c ... exec cosmic-session` with child `882 Sl+ wait_woken umotd`. `umotd` (from `/etc/profile.d/umotd.sh`, shipped by the ublue common payload) blocks in a non-interactive session, so the shell waits forever and `exec` is never reached. Nothing logs an error

**Fix:** `source_profile = false` in the `[general]` section of every live greetd config — cosmic, niri **and xfce**, all three of which autologin through greetd (a bats test pins it, and is what caught xfce missing it). Verified on a rebuilt ISO: `cosmic-session`, `cosmic-comp`, `cosmic-panel` and `bwrap ... tuna-installer-cosmic` all running, framebuffer stddev 0.13, and the calibrated cosmic checkpoint passes 4/4. Two corrections worth keeping: cosmic does NOT need virgl to start OR to render (it drew fine on a host with no `virtio-vga-gl`), and the blank frames seen before this fix were the hang, not the GPU
