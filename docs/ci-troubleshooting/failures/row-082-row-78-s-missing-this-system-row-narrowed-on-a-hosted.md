---
symptom: "Row 78's missing \"(this system)\" row, narrowed: on a hosted runner (iso-builder run 43560384928) the live report shows `fisherman probe --json` run as liveuser on the host succeeds in 0 s: `live.is_live` true, `live_image` `ghcr.io/tuna-os/yellowfin:xfce`, detected by `cmdline:root=tbox:`"
area: "installer"
legacy_row: 82
---

# Row 78's missing "(this system)" row, narrowed: on a hosted runner (iso-builder run …

**Symptom:** Row 78's missing "(this system)" row, narrowed: on a hosted runner (iso-builder run 43560384928) the live report shows `fisherman probe --json` run as liveuser on the host succeeds in 0 s: `live.is_live` true, `live_image` `ghcr.io/tuna-os/yellowfin:xfce`, detected by `cmdline:root=tbox:`

**Root cause:** Measured: the host side is healthy, so the installer's own probe fails on the Flatpak path (staging into the app cache, `flatpak-spawn --host` on the live session's D-Bus). The XFCE session runs under `dbus-run-session`, a private bus, where COSMIC (which passes) uses logind's user bus. [INFERENCE] the reason is not measured

**Fix:** The live-session report replays staging and `core.probe()` inside the Flatpak on the live session's own bus and prints the stage error, the `flatpak-spawn --host` results and the probe error. The next GPU run names the cause
