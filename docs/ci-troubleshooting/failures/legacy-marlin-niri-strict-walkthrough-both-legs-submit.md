---
symptom: "marlin-niri strict walkthrough: both legs submit Install, then `Installing Marlin... Starting...` with no progress for 20 minutes until `GUI observation deadline/frame bound exceeded` (iso-builder run 43869008593)"
area: "installer"
---

# marlin-niri strict walkthrough: both legs submit Install, then …

**Symptom:** marlin-niri strict walkthrough: both legs submit Install, then `Installing Marlin... Starting...` with no progress for 20 minutes until `GUI observation deadline/frame bound exceeded` (iso-builder run 43869008593)

**Measured cause:** The live greetd session runs with `source_profile = false` and no PATH, so the installer's `flatpak-spawn --host` call to fisherman finds nothing. Inferred from the identical XFCE measurement (#4620); the niri guest PATH was not read.

**Fix:** `desktop-niri.sh` session commands run under `env PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin`.
