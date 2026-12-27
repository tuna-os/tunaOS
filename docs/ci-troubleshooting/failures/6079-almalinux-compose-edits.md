---
symptom: "yellowfin:gnome has the compose edits of its base undone"
area: "build"
---

# #6079: yellowfin:gnome has the compose edits of its base undone

## Symptom

On `yellowfin:gnome` (AlmaLinux Kitten base), whose `systemd` is newer than the
one in its base image:

- `/usr/lib/kernel/install.conf` has lost `layout=ostree`.
- `/usr/lib/tmpfiles.d/provision.conf` creates `/root/.ssh`, not
  `/var/roothome/.ssh`.
- `systemd-firstboot.service` is enabled again.

`albacore:gnome` does not show it: its base already has the current `systemd`.
The policy-store half of #6079 is a separate fix (PR #6363).

## Cause

The base is composed by rpm-ostree, which edits and removes files that packages
own. Those files are not `%config(noreplace)`. The EL10 branch of
`build_scripts/10-base-packages.sh` installs `systemd-resolved`,
`systemd-container` and `systemd-oomd`. They need the `systemd` that the
repository has now, so the transaction upgrades `systemd` and `systemd-udev`,
and the packages write their own copies. The enabling of
`systemd-firstboot.service` comes from a scriptlet and lands in
`/etc/systemd/system`, which no package owns, so `rpm -Va` does not list it.

`IS_ALMALINUX` is false on yellowfin: `lib/platform.sh` sets
`IS_ALMALINUXKITTEN` for a `-kitten` base. A guard on `IS_ALMALINUX` alone
protects albacore only.

## Fix

The AlmaLinux branch saves the edits before its first transaction with
`base_edits_save DIR systemd-firstboot.service` and restores them after the last
one (`lib/base-edits.sh`, the helper that skipjack uses for #6085). A unit named
in the save that had no enabling link stays without one. Then
`selinux-home-labels.sh` and its check run, as for skipjack.

Test: `tests/regressions/test_issue_6079_almalinux_keeps_the_compose_edits.py`
runs the real branch against stub `dnf` and `rpm`. It failed on the previous
script (`install.conf` was `#layout=bls`) and passes now.

## Not covered

`build_scripts/desktop/install-desktop.sh` also runs package transactions, from
the desktop repositories. This change does not save and restore around them,
because no measurement says they upgrade `systemd` or any other package that
owns a compose-edited file. To check a built image:

```bash
podman run --rm <image> sh -c 'cat /usr/lib/kernel/install.conf; \
  grep roothome /usr/lib/tmpfiles.d/provision.conf; \
  systemctl is-enabled systemd-firstboot.service'
```

Expected: `layout=ostree`, a `/var/roothome` line, and `disabled` or `masked`. If
a desktop image fails this while its base flavor passes, the desktop stage needs
the same save and restore. An enforcing boot and a login on each EL10 variant
are still not run.
