---
symptom: "`systemd-analyze verify graphical.target` reports an ordering cycle through `rechunker-group-fix.service` on every variant (surfaced by the informational sweep added in row 33)"
area: "general"
legacy_row: 36
---

# `systemd-analyze verify graphical.target` reports an ordering cycle through …

**Symptom:** `systemd-analyze verify graphical.target` reports an ordering cycle through `rechunker-group-fix.service` on every variant (surfaced by the informational sweep added in row 33)

**Root cause:** The ublue common payload ships `rechunker-group-fix.service`, which is `After=local-fs.target` **and** `Before=systemd-sysusers.service` — a genuine cycle in the unit graph, back through `systemd-tmpfiles-setup-dev` → `local-fs-pre.target`. Upstream `projectbluefin/common:latest` still ships it that way; our own `_upstream-snapshots/aurora` copy has that `Before=` commented out, so someone upstream already hit it. **But the unit is irrelevant to tunaOS regardless:** its header says it exists for images built with `ublue-os/legacy-rechunk`, which prunes `/usr/lib/group` and `/usr/lib/gshadow`. tunaOS rechunks with **chunkah** (`coreos-chunkah`), and a built `marlin:niri` confirms it — neither file exists, so the damage the unit repairs was never done

**Fix:** Masked in `40-services.sh` (above the package-manager branching, so every family reaches it). **State the evidence precisely:** the cycle is a **STATIC** `systemd-analyze` finding — PID 1 logged no cycle and no deleted job on either a pre-mask or post-mask boot, and masking does **not** silence `systemd-analyze`, which reads unit files rather than enablement state. So the sweep still reports it after this change, and that is not a regression. The justification for masking is that we should not ship repairs for tools we do not use — it runs `systemd-sysusers`, `rechunker-group-fix` and `systemd-tmpfiles` on every boot of every variant for a problem we do not have — **not** an observed runtime failure. Masked rather than deleted so it survives a re-copy of the common payload; do not unmask without first checking the image is still chunkah-built
