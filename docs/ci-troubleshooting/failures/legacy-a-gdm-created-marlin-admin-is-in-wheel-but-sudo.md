---
symptom: "A GDM-created Marlin admin is in `wheel`, but sudo reports `user NOT in sudoers` (tuna-desktop#989, run 41230684089, `sudo[4083]: tunaadmin`)"
area: "desktop"
---

# A GDM-created Marlin admin is in `wheel`, but sudo reports `user NOT in sudoers` …

**Symptom:** A GDM-created Marlin admin is in `wheel`, but sudo reports `user NOT in sudoers` (tuna-desktop#989, run 41230684089, `sudo[4083]: tunaadmin`)

**Measured cause:** Arch's sudo package leaves the wheel grant commented out. Creating an admin group membership does not itself authorize sudo.

**Fix:** `Containerfile.final`, shared by all variants after rechunking, installs `/etc/sudoers.d/10-tunaos-wheel` as root:root 0440 with `%wheel ALL=(ALL:ALL) ALL`, then runs `visudo -cf` on the fragment and `visudo -c` on the whole configuration. Debian/Ubuntu retain their existing `%sudo` policy; openSUSE retains its `targetpw` defaults and its vendor sudoers mode is tightened from 0444 to 0440 for the check.
