---
symptom: "`not ok - SSH host keys were generated` on **every** installed system, on **every** flavor — measured on all five marlin flavors at ~11s, each on a LUKS install that otherwise passed end to end"
area: "boot"
legacy_row: 35
---

# `not ok - SSH host keys were generated` on every installed system, on every flavor — …

**Symptom:** `not ok - SSH host keys were generated` on **every** installed system, on **every** flavor — measured on all five marlin flavors at ~11s, each on a LUKS install that otherwise passed end to end

**Root cause:** Not a timing artifact, unlike rows 33's pair. The guard was `systemctl list-unit-files sshd.service ssh.service`, which matches a unit that is **present but DISABLED**. Production images ship openssh and then deliberately turn it off (the `safe_disable sshd.service`/`ssh.service`/`.socket` calls in `40-services.sh`), so `sshd-keygen` never runs and `/etc/ssh/ssh_host_*_key` legitimately does not exist. The assertion was asserting against the image's own design

**Fix:** Gate on whether sshd actually **runs** — `is-enabled` or `is-active` on any of the four unit spellings — rather than on whether it is installed. That keeps the check meaningful exactly where it matters: the dev ISOs, where `ENABLE_SSHD=1` and that daemon is the harness's only way into the guest, so a missing host key is fatal. A skipped check now **says so** in the serial log, because a production image with sshd off and a dev ISO whose sshd failed to enable both end up with no host keys and only that line separates them. **Third assertion in this one file found permanently red for a reason unrelated to what it claims to test** (see rows 33 and 29): a check that always says the same thing cannot report a regression, so a permanently-red check is not a known issue — it is a dead gate, and the file now has tests pinning all three against returning to that state
