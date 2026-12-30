---
symptom: "yellowfin-xfce on the GPU runner paints XFCE and opens the installer, then the strict test stops: `unique offline live-self-install row missing`. The source page lists the catalog (Aurora, ...) with nothing selected and no \"Yellowfin (this system)\" row (iso-builder run 43528211405)"
area: "installer"
legacy_row: 78
---

# yellowfin-xfce on the GPU runner paints XFCE and opens the installer, then the strict …

**Symptom:** yellowfin-xfce on the GPU runner paints XFCE and opens the installer, then the strict test stops: `unique offline live-self-install row missing`. The source page lists the catalog (Aurora, ...) with nothing selected and no "Yellowfin (this system)" row (iso-builder run 43528211405)

**Root cause:** Measured: `xfwl4` found virgl, the session ran and the Welcome page drew, so row 75's compositor failure is a hosted-runner limit and EL10 XFCE needs `runner=karnataka-gpu`. The installer shows the live row only when fisherman's probe says the host is live. [INFERENCE] the probe failed or timed out inside the Flatpak on EL10; the installer keeps no log the harness reads, so the reason is not measured

**Fix:** The live-session report also prints the staged fisherman directory, the same `fisherman probe --json` run on the host as liveuser with its duration, and the SELinux and installer journal lines. The next GPU run names the cause
