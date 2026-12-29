---
symptom: "Failed to resolve typealiasactual statement"
area: build
---

# Skipjack: semodule cannot compile the upgraded container module

**Symptom.** A `skipjack` build (seen on `skipjack:tuna`) stops in
`build_scripts/selinux-policy-store.sh`. `semodule` reports
`Failed to resolve typealiasactual statement` at `modules/200/container/cil`.

**Cause.** The Skipjack upgrade in `build_scripts/10-base-packages.sh` held
`selinux-policy*` but upgraded `container-selinux`. The newer module did not
compile against the older policy modules (commit 48d50501 records the failure).

**Fix.** Upgrade `selinux-policy*` too, and run `selinux-policy-store.sh` and
its check right after the upgrade. `lib/base-edits.sh` leaves the module store
and the compiled policy out of the restore, so it cannot remove new modules or
put the old policy back (#6079).
