---
symptom: "Failed to resolve typealiasactual statement"
area: build
---

# Skipjack: the restore after the upgrade deletes the SELinux modules

**Symptom.** A `skipjack` build (seen on `skipjack:tuna`) stops in
`build_scripts/selinux-policy-store.sh`. `semodule` reports
`Failed to resolve typealiasactual statement` at `modules/200/container/cil`.

**Cause.** `base_edits_restore` (`build_scripts/lib/base-edits.sh`) deleted the
modules in use:

1. The base has no package files in `/var/lib/selinux`, so `rpm -Va` lists them
   as `missing`.
2. The systemd upgrade links `/var/lib/selinux` to `/etc/selinux`
   ([row 246](row-246-an-el10-gnome-image-albacore-gnome-builds-but-does-not.md)).
   Those paths now exist.
3. The restore removes each one "again", through the link, from
   `/etc/selinux/targeted/active/modules/100`.

Only `modules/200/container` is left, and it cannot compile alone. The review of
PR #6427 ran this sequence on a fixture, and compiled the real packages with
`secilc` 3.10: the error appears without `modules/100`. `container-selinux`
2.248.0 and 2.251.0 both compile against the 42.1.28, 42.1.30 and 43.1 policy
modules, so the version of the held policy was not the cause. The log of the
failed build was not compared with this.

**Fix.** `lib/base-edits.sh` leaves the module store and the compiled policy out
of the restore. Do not remove that skip, with or without a held policy.
`tests/regressions/test_issue_6085_builds_update_an_old_base.py` covers it.

Separately, so that the policy in use equals the installed package (#6079), the
Skipjack upgrade now includes `selinux-policy*` and runs
`selinux-policy-store.sh` and its check.
