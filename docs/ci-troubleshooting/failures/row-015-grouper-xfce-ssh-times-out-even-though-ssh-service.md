---
symptom: "grouper:xfce — SSH times out even though `ssh.service` starts fine"
area: "desktop"
legacy_row: 15
---

# grouper:xfce — SSH times out even though `ssh.service` starts fine

**Symptom:** grouper:xfce — SSH times out even though `ssh.service` starts fine

**Root cause:** Not a fisherman/install bug at all: `lightdm.service` fails to start repeatedly in the live session (pre-existing xfce/lightdm packaging gap on grouper, exposed for the first time now that fix #7/#8 make grouper's dev/E2E ISOs actually build and boot with SSH); the VM shuts itself down from the crash loop before the install step is ever reached

**Fix:** Not fixed — out of scope for the fisherman migration. Use a grouper flavor whose desktop actually boots (kde/niri) to verify the composefs install path instead
