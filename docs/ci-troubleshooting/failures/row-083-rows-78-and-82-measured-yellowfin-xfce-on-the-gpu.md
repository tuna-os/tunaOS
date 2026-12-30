---
symptom: "Rows 78 and 82, measured: yellowfin-xfce on the GPU runner shows no \"(this system)\" row; the report's Flatpak replay prints `probe error: fisherman probe failed (exit 1): probe: disks: lsblk: exec: \"lsblk\": executable file not found in $PATH`, `is_live: False`, while the same probe run as liveuser on the host passes (iso-builder run 43569256977)"
area: "installer"
legacy_row: 83
---

# Rows 78 and 82, measured: yellowfin-xfce on the GPU runner shows no "(this system)" row …

**Symptom:** Rows 78 and 82, measured: yellowfin-xfce on the GPU runner shows no "(this system)" row; the report's Flatpak replay prints `probe error: fisherman probe failed (exit 1): probe: disks: lsblk: exec: "lsblk": executable file not found in $PATH`, `is_live: False`, while the same probe run as liveuser on the host passes (iso-builder run 43569256977)

**Root cause:** The live greetd session has no PATH. `source_profile = false` in `/etc/greetd/config.toml` (needed to dodge the umotd hang) skips `/etc/profile`, the only place greetd gives a PATH. The installer's `flatpak-spawn --host` runs fisherman in the session helper's environment, which is the session's, so Go's `exec.LookPath` finds no `lsblk`. COSMIC takes its session from logind's user manager, which has a PATH

**Fix:** `desktop-xfce.sh` writes `systemd-cat ... env PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin dbus-run-session startxfce4 --wayland ...`. The report also prints the live session's PATH and the host PATH seen through `flatpak-spawn --host`
