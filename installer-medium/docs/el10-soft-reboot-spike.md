# EL10 soft-reboot spike: findings for #4909

## Result (2026-12-12)

`albacore:gnome` cannot reach the installed GDM through a soft reboot with the mechanism that this repository has. EL10 keeps a normal reboot. Two independent facts from the source give this result. Each fact is enough.

The probe in `hooks/el10-soft-reboot-probe` now checks the condition that matters. It returns exit 10 on each EL10 cell. It also reports the live arguments that an installed boot must not carry.

This host has no KVM and no QEMU. The "done when" test of the issue stays open. It needs a QEMU run to GDM, SELinux in `enforcing` mode, no failed units, and a clean cold boot.

## Finding 1: ostree refuses a plain ostree target

EL10 is plain ostree, not composefs. `installer-medium/evidence/images.json` records `albacore:gnome` as `composeFsBackend=false`. The file `usr/lib/ostree/prepare-root.conf` of that image contains:

```
[composefs]
enabled = no

[sysroot]
readonly = true
```

`installer-medium/docs/cells.md` gives all `yellowfin`, `albacore`, `skipjack` and `wahoo` cells the `grub/ostree` layout.

`ostree admin prepare-soft-reboot INDEX` calls `ostree_sysroot_deployment_prepare_next_root()` in `src/libostree/ostree-sysroot-deploy.c`. That function starts `ostree admin impl-prepare-soft-reboot`. The implementation is `_ostree_prepare_soft_reboot()` in `src/libostree/ostree-soft-reboot.c`. Its first check is:

```
if (rootfs_config->composefs_enabled != OT_TRISTATE_YES)
  return glnx_throw (error, "soft reboot not supported without composefs");
```

This code is at ostree main commit `5e825f1304c727862642a518861d94306e6ab96d`. All releases from v2025.3 to v2026.7 have it. The function then calls `otcore_mount_rootfs()` and needs `using_composefs` to be true. It does not bind-mount a plain ostree deployment.

So this command cannot prepare a plain ostree deployment as `/run/nextroot`. This is not an unread path. The code refuses this layout before it mounts anything.

A second constraint is in `ostree_sysroot_deployment_can_soft_reboot()`. The target deployment must have the same boot checksum as the booted deployment. Its kernel arguments must also match, without the `ostree=` argument. A block copy of the same image digest can meet the first condition only after the installer registers the copy in the booted sysroot. The installer does not do that.

## Finding 2: a soft reboot would boot the installed system as live

The live boot entry carries `tunaos.live`. `systemd-soft-reboot.service` keeps the kernel. It does not run the initrd again. `/proc/cmdline` therefore survives the soft reboot with the live arguments.

Many units in this medium use that argument as their condition:

- `ConditionKernelCommandLine=tunaos.live` on `medium-live-root.service`, `medium-live-setup.service`, `medium-live-relabel-scope.service`, `medium-live-session-focus.service`, `fishermand.service`, the four `fishermand-*.socket` units, `medium-install-post@.service`, `medium-seed-zram.service`, `90medium-sr0`, and the frontend autostart guards.
- `ConditionKernelCommandLine=!tunaos.live` on the drop-ins for `bootloader-update`, `bootc-fetch-apply-updates`, `uupd`, `flatpak-preinstall`, `brew-setup`, `remove-installer`, and other units.
- `medium-e2e-ssh.service` is the exception. It deliberately runs in the live system and in the installed system.

The install is a block copy of the live medium. The post-install step removes the `medium-live` boot entry. It cannot change the command line of the kernel. A soft reboot into that copy would then start the live session and the installer in the installed system. It would also stop the normal update units.

An installed boot must have no live argument in `/proc/cmdline`. The e2e harness now checks this in stage 5 for xfs cells. `stages.EL10_CMDLINE_CHECK` names the check. `run_e2e.live_kernel_args()` finds the live arguments, and `apply_el10_cmdline_check()` fails the stage when one is present.

`rd.luks.uuid=` is not a live argument. The installed boot entry needs it to open an encrypted root, so the check must not reject it.

## Finding 3: kexec is not a route

The probe reports `kernel.kexec_load_disabled`. The issue records the Dakota rules: `kernel.kexec_load_disabled=1`, the failed `dakota-secure-boot check` when kexec is enabled, and no `kexec-tools` in the live image.

This tree has no kexec tooling in `installer-medium/` and no EL10 image change that enables kexec. Nothing here weakens that invariant. kexec stays out of the plan.

## Finding 4: two questions need a VM

This host has no KVM. So these items have no measurement here:

- SELinux on EL10: the relabel state and the policy load across a soft reboot. The live root has an overlay and a relabel unit. The installed system has its own labels on the copied disk. The first QEMU run must record `getenforce`, `systemctl --failed`, and `ausearch -m avc` after the transition.
- Live session state: the live root is a tmpfs overlay (`medium-live-root.service`). The tmpfs `/home`, the autologin user, and the NetworkManager state are not on the copied disk. They do not carry over. But `/run` and some mounts do survive a soft reboot. The frontends must say that the live session data does not move to the installed system.

## Decision

EL10 keeps a normal reboot. `systemctl reboot` into the installed disk loads the kernel and the command line from the boot entry that the post-install fixups wrote. That entry has no `tunaos.live` argument. ADR 0018 allows this result: a failed soft-reboot spike does not block retirement.

This change adds no soft-reboot handoff. A handoff needs one of these:

- A bootc or ostree change that prepares a different, freshly installed sysroot as `/run/nextroot` for a plain ostree deployment. Upstream refuses this layout today.
- An installer-specific caller of the initrd setup for the copied disk. It also needs a deployment registration in the booted sysroot, and an installed-userspace rule that ignores the live arguments.

Both options need new mechanism. They are not a script around `ostree admin prepare-soft-reboot`. The probe's exit 10 path is the installer behaviour until one of them exists.

## What changes the answer

- EL10 moves to the composefs backend. Fisherman refuses composefs on xfs today (`composefs_requires_fsverity`). With composefs, `prepare-soft-reboot` can prepare a registered deployment of the booted sysroot.
- Upstream ostree adds a non-composefs nextroot path.
- A measured boot chain gives a safe way to replace the kernel command line. kexec is not that way while `kernel.kexec_load_disabled=1` holds.

## What exists in the repository

- `hooks/el10-soft-reboot-probe <installed-root>` exits 0 only for a composefs target with the kernel modules that are in use, a `systemctl` that knows `soft-reboot`, and systemd. Each EL10 target gets exit 10 because it is not composefs. The probe also reports the live-only kernel arguments (`tunaos.live*`, `utah.live*`, `rd.live.*`, `root=live:*`) and `kernel.kexec_load_disabled`. Exit 0 does not prove a handoff: ostree also needs the target deployment registered in the booted sysroot. The probe checks the target backend only.
- `tests/test_el10_soft_reboot_probe.py` covers the decisions with fake roots and fake command lines.
- `scripts/installer-e2e/stages.py` names the cmdline check for xfs cells. `scripts/installer-e2e/run_e2e.py` fails stage 5 when the installed boot still carries a live argument.

No real soft reboot, SELinux check, or cold-boot check ran.