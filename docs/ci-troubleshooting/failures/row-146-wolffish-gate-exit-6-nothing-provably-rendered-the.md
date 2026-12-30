---
symptom: "wolffish Gate exit 6 (\"nothing provably rendered\"). The screenshot shows a blue \"Create a User Account\" header on tty1, and GDM never starts (build-wolffish 48298923528, [#5350](https://github.com/tuna-os/tunaOS/issues/5350))"
area: "desktop"
legacy_row: 146
---

# wolffish Gate exit 6 ("nothing provably rendered"). The screenshot shows a blue "Create a …

**Symptom:** wolffish Gate exit 6 ("nothing provably rendered"). The screenshot shows a blue "Create a User Account" header on tty1, and GDM never starts (build-wolffish 48298923528, [#5350](https://github.com/tuna-os/tunaOS/issues/5350))

**Measured cause:** `systemd-homed-firstboot.service` runs `homectl firstboot --prompt-new-user` on tty1 when no regular account exists, ordered before `systemd-user-sessions.service`. Removing Wolfi's `nonroot` account (#5609) left no regular account

**Fix:** `Containerfile.wolfi` `base-no-de` stage: `systemctl mask systemd-homed-firstboot.service`, with an `is-enabled` = masked check. Test: `tests/regressions/test_issue_5350_wolffish_masks_the_homed_firstboot_prompt.py`
