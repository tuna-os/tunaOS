---
symptom: "Installer stage 7: `bootc switch` fails with `fsetxattr(security.selinux): Invalid argument` on EL10 (`wahoo`, `skipjack:gnome`, `albacore:gnome`, `yellowfin:gnome`, run 52766345781, #6532)"
area: "installer"
---

# The harness ran `bootc` in a domain that cannot write a new SELinux label

**Symptom:** `Writing content object: Setting xattrs: fsetxattr(security.selinux): Invalid argument` about two minutes into `bootc switch`, on an Enforcing guest (runs 52766345781 and 52874197288).

**Cause:** the harness ran `/bin/sh -c 'bootc switch ...'` in a transient unit, so `bootc` stayed in `unconfined_service_t`. Writing a label that the loaded policy does not have needs `mac_admin`, which `install_t` has (`anaconda.te` in [fedora-selinux/selinux-policy](https://github.com/fedora-selinux/selinux-policy/tree/c10s), branch `c10s`). `/usr/bin/bootc` is `install_exec_t`; `unconfined_t` and `init_t` move to `install_t` when they execute it, `unconfined_service_t` does not.

Installed systems do not take that path: `uupd.service` sets `SELinuxContext=system_u:unconfined_r:unconfined_t:s0`, a user's `sudo bootc` is `unconfined_t`, and `bootc-fetch-apply-updates` is masked. A new unit that calls `bootc` from a script does take it: let systemd execute `bootc`, or set the `SELinuxContext` that `uupd.service` sets.

**Fix:** stage 7 starts `bootc` with its own `systemd-run --wait --pipe` (`watched_bootc_switch`). The switch diagnostics now record the SELinux mode, the label of `/usr/bin/bootc` and the kernel's SELinux messages.

**Not measured:** which file and label of the newer image the booted policy does not have.
