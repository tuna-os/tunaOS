---
symptom: "EL10 GNOME images (`yellowfin:gnome`, `albacore:gnome`) report `selinux-policy-targeted` 43.1, but the compiled policy lacks types such as `systemd_homed_t`, `powerprofiles_t` and `kmscon_t`. No build step failed ([#6079](https://github.com/tuna-os/tunaOS/issues/6079))"
area: "build"
legacy_row: 307
---

# EL10 GNOME images (`yellowfin:gnome`, `albacore:gnome`) report …

**Symptom:** EL10 GNOME images (`yellowfin:gnome`, `albacore:gnome`) report `selinux-policy-targeted` 43.1, but the compiled policy lacks types such as `systemd_homed_t`, `powerprofiles_t` and `kmscon_t`. No build step failed ([#6079](https://github.com/tuna-os/tunaOS/issues/6079))

**Measured cause:** The EL10 bases are composed with `store-root=/etc/selinux` in `/etc/selinux/semanage.conf`, so libsemanage compiles from `/etc/selinux/targeted/active/modules/100`. The RPM writes its modules to `/var/lib/selinux/targeted/active/modules/100`, and `semodule -B` kept compiling the base's older copy. Published images of 2026-12-19 (x86_64): 218 of 851 module files matched the package on `yellowfin:gnome` (217 on `albacore:gnome`), 507 (508) differed, 126 were missing (63 modules), and `mysql` was in use but not in the package.

**Fix:** `build_scripts/selinux-policy-store.sh` replaces `modules/100` with the package's modules when `store-root` is `/etc/selinux`, deletes the `/var/lib/selinux` copy and runs `semodule -n -B`. `build_scripts/checks/verify-selinux-policy-store.sh` fails the build when a file `rpm -q --dump selinux-policy-targeted` lists is missing or differs in size or digest, or when a file in use is not in the package. Both run before `selinux-home-labels.sh` at the end of `install-desktop.sh`, in `Containerfile.overlay`, and after the Skipjack upgrade in `10-base-packages.sh`. Held by `tests/regressions/test_issue_6079_el10_policy_modules_match_the_installed_package.py`. Not yet run on a built image: the first CI build of an EL10 GNOME cell is the evidence, and an enforcing boot and login on each EL10 variant is still needed because 63 modules become active.
