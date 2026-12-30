---
symptom: "AlmaLinux base flavor reports a newer selinux-policy than SELinux compiles"
area: "build"
---

# #6079: the AlmaLinux base flavor had no policy store step or gate

AlmaLinux base flavor reports a newer selinux-policy than SELinux compiles.

## Symptom

On `albacore:base` or `yellowfin:base`, `rpm -q selinux-policy-targeted` can
report a newer policy than the modules in
`/etc/selinux/targeted/active/modules/100`, and the build stays green.

## Cause

`build_scripts/selinux-policy-store.sh` and its gate ran from
`install-desktop.sh`, `Containerfile.overlay` and the Skipjack block of
`10-base-packages.sh`. The AlmaLinux branch of that script also runs package
transactions, and the `base` stage of `Containerfile.el10` has no later step.
Found by reading the callers; a mismatched published `base` image was not
measured.

## Fix

The AlmaLinux branch runs the store script and then the gate, after its last
transaction and `base_edits_restore`.

A base whose policy is not upgraded has no package modules in
`/var/lib/selinux`, so the store script does nothing and the gate compares the
base's store. Measured on 2026-12-29 on the amd64 layers of the two AlmaLinux
digests pinned in `tunaos.toml` (`10@sha256:1006130a…`, policy 42.1.27;
`10-kitten@sha256:c93d7108…`, policy 42.1.30): 1091 of 1091 module files match
the package, none missing, different or extra.

Test: `tests/regressions/test_issue_6079_almalinux_runs_the_policy_store.py`.
