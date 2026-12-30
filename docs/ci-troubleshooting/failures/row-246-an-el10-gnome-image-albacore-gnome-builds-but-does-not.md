---
symptom: "An EL10 GNOME image (`albacore:gnome`) builds but does not boot to the desktop: `dbus-broker-launch: Access denied in /etc/selinux/targeted/contexts/dbus_contexts`, and `systemd-logind` and `systemd-resolved` report `Failed to initialize SELinux labeling handle: Permission denied` (run 51444781574, [#6120](https://github.com/tuna-os/tunaOS/issues/6120))"
area: "boot"
legacy_row: 246
---

# An EL10 GNOME image (`albacore:gnome`) builds but does not boot to the desktop …

**Symptom:** An EL10 GNOME image (`albacore:gnome`) builds but does not boot to the desktop: `dbus-broker-launch: Access denied in /etc/selinux/targeted/contexts/dbus_contexts`, and `systemd-logind` and `systemd-resolved` report `Failed to initialize SELinux labeling handle: Permission denied` (run 51444781574, [#6120](https://github.com/tuna-os/tunaOS/issues/6120))

**Measured cause:** AlmaLinux published systemd 257-33.4 on 2026-12-23. Upgrading it in the build runs `systemd-tmpfiles --create`, which makes rpm-ostree's link `/var/lib/selinux -> /etc/selinux`. `99-cleanup.sh` followed the link and wrote the boot rule `d /var/lib/selinux/targeted`. The selinux-policy 43.1 from `gnome50-el10-packages` labels that path `semanage_store_t`, so the rule relabels `/etc/selinux/targeted`. Reproduced in the base image: the link, and the label under 43.1 (`selinux_config_t` under 42.1.27).

**Fix:** `99-cleanup.sh` writes no rules below `/var/lib/selinux` when it is a link. `tests/regressions/test_issue_6120_no_tmpfiles_rule_below_the_selinux_link.py` covers it.
