---
symptom: "Installer stage 7: `bootc switch failed:` ... `Setting xattrs: fsetxattr(security.selinux): Invalid argument` (`yellowfin:gnome`, run 52575176467, #5394)"
area: "installer"
---

# `yellowfin:gnome`: `bootc switch` cannot set an SELinux label

**Symptom:** Installer stage 7: `bootc switch failed:` ... `Setting xattrs: fsetxattr(security.selinux): Invalid argument` (`yellowfin:gnome`, run 52575176467, #5394)

Stage 7 (`switch-rollback`) fails on the cdrom and usb boots. The job log cut the error before its cause.

**Measured error** (`switch-output` in `cdrom-stages.json` and `usb-stages.json`, about 120 s into the switch):

```text
error: Switching: Switching (ostree): Pulling: Importing: Writing merged filesystem to mtree: Writing content object: Setting xattrs: fsetxattr(security.selinux): Invalid argument
```

The guest was Enforcing, kernel `6.12.0-281.el10`, booted from `sha256:c8c4dd466f5d2ecb500a75159b7dc61129c4e575d80dd8f5b2eb4ce6658f512e`. The candidate was `ghcr.io/tuna-os/yellowfin@sha256:9a7d63b114f8d94bcdf09f4ddd6333294a48d5925e4f989f9d144c7a7c761787`.

**Cause:** unproven. The record does not name the file or the label. A likely explanation, not measured: the candidate has a label that the policy loaded in the running system does not know, so the kernel refuses it. The policy store change for [#6079](https://github.com/tuna-os/tunaos/issues/6079) is one thing that could make the two policies differ; the artifact does not show which image has it.

**Fix:** the job log now keeps the end of a long stage error (`short_error` in `scripts/installer-e2e/failed_lane_log.py`). The switch failure is not fixed. To prove the cause, compare the candidate's `security.selinux` xattrs with the policy of the baseline image (`setfiles -c <baseline policy> <candidate file_contexts>`).
