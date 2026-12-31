---
symptom: "`snapper:gnome` installed system: `no greeter appeared in 910 s` (cdrom), or `the screen is blank after the login; no session of tester` (usb), with the account present and no wizard; image-installer run 51566245507 ([#5661](https://github.com/tuna-os/tunaOS/issues/5661))"
area: "installer"
legacy_row: 262
---

# `snapper:gnome` installed system: `no greeter appeared in 910 s` (cdrom), or …

**Symptom:** `snapper:gnome` installed system: `no greeter appeared in 910 s` (cdrom), or `the screen is blank after the login; no session of tester` (usb), with the account present and no wizard; image-installer run 51566245507 ([#5661](https://github.com/tuna-os/tunaOS/issues/5661))

**Measured cause:** Both lanes: GDM started the greeter 12 times (`gdm-greeter`, `gdm-greeter-2`), each session closed within 0.9 s with `GdmDisplay: Session never registered, failing`, then `maximum number of display failures reached. Giving up.` (uptime 676 s cdrom, 691 s usb). The usb harness saw one of these sessions as a ready greeter and typed the login later. **This run did not show why the session ends** (row 271 measured it later). Read and ruled out: the account, its password and `/home/tester` exist; `gdm`, `snapd`, `snapper-connect` report active and no unit is listed as failed; no wizard ran; the DENIED lines in the serial logs are all `snap.pipewire.*`, but those logs start long after GDM gave up, so they rule out nothing about the greeter. Not read: the greeter processes' own journal (the record had only `-u gdm`), and when the `Regenerate security profiles` changes started (the last one shown was still running) or whether they repeat on a later boot.

**Fix:** Row 271: the `gdm` AppArmor profile denied the greeter the exec of `/usr/bin/snap`. Proven by scheduled `image-installer` run 52116840296: the greeter appears and `tester` logs in on cdrom and usb. To find the cause, the Snapper section of `blank-diagnosis` now holds seat0 and GDM first, the journal of the first greeter session (`== greeter`) and the profile series with the start times of `snapper-connect` and `gdm` (`== profile series`); stage 5 records `seat0-before-login`; audit lines no longer fill `login-summary`. Test: `tests/regressions/test_issue_5661_snapper_diagnosis_shows_the_greeter.py`.
