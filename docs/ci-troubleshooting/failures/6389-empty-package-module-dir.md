---
symptom: "0 match, 0 differ, 1091 missing, 0 not in the package"
area: "build"
---

# #6389: every Skipjack desktop but GNOME failed to build

## Symptom

The scheduled `Build Skipjack` runs from 2026-12-28 fail in `kde`, `niri`,
`xfce`, `cosmic` and `tuna`, while `base` builds. The last published
`-testing` tags of those five were from 2026-12-26. The reproduction below ends
with `selinux-policy-store: FAIL` and
`0 match, 0 differ, 1091 missing, 0 not in the package`.

## Cause

The published `skipjack:base-testing` image of 2026-12-29 (`ffcb89913`, amd64)
has an empty `/var/lib/selinux/targeted/active/modules/100`.
`selinux-policy-targeted` 42.1.28 there is still the one from the base compose,
and all 1091 module files in `/etc/selinux/targeted` match it.

`build_scripts/selinux-policy-store.sh` tested only that the directory exists.
In the desktop stage it therefore moved the empty directory over the store in
use. A GNOME transaction upgrades the policy, so the directory has files there.

The job logs were not read (they need a GitHub login). The cause was
reproduced on the root filesystem of that image, with `semodule` stubbed: the
gate passed, the store step ran, and the gate then printed the line above.

What creates the empty directory was not found. The pinned `centos-bootc` base
has no `/var/lib/selinux`.

## Fix

A package module directory with no files counts as no package modules, and the
store stays as it is.

Test: `tests/regressions/test_issue_6389_an_empty_package_module_dir_keeps_the_store.py`.
