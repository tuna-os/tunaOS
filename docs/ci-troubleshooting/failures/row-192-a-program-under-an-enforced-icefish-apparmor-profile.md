---
symptom: "A program under an enforced Icefish AppArmor profile cannot write below its home, or logs `apparmor=\"DENIED\"` with `name=\"/dev/dri/\"`, while the profile has rules for `/home/*/**` and `/dev/dri/**` ([#5487](https://github.com/tuna-os/tunaOS/issues/5487))"
area: "general"
legacy_row: 192
---

# A program under an enforced Icefish AppArmor profile cannot write below its home, or logs …

**Symptom:** A program under an enforced Icefish AppArmor profile cannot write below its home, or logs `apparmor="DENIED"` with `name="/dev/dri/"`, while the profile has rules for `/home/*/**` and `/dev/dri/**` ([#5487](https://github.com/tuna-os/tunaOS/issues/5487))

**Measured cause:** Found by review and by a traced GTK 4.22 window, not by a run. AppArmor compares the resolved path. Icefish links `/home`, `/root`, `/opt`, `/srv` and `/mnt` into `/var`, so a rule for `/home` never matches. `/dir/**` needs one more character, so it does not match `/dir/`, and the program cannot list that directory. The gate also started the frontend with `HOME=/root`. File modes stop that access before AppArmor sees it, so no event shows.

**Fix:** Name the path in `/var`. Add `/dir/ r,` next to `/dir/**`. The gate now sets `HOME` to the home of `liveuser`. `tests/test_icefish_apparmor_install_path.py` rejects a rule for a linked path and a tree rule that does not let the program list its directory.
