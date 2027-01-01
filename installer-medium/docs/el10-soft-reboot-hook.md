# EL10 block copy plus soft-reboot: hook contract for #4909

EL10 bases stay on xfs, so seed and migrate cannot apply. The install path
copies blocks. Then it hands control to the installed system. A normal
reboot is the current handoff: the soft-reboot spike found no safe
mechanism for EL10. See `el10-soft-reboot-spike.md` for the source and the
result.

## Block copy

The copy is not an initrd hook. `fishermand` runs `systemd-repart` with
`CopyBlocks=` definitions on the medium's PARTUUIDs. The root lands in
LUKS2 with a transient key. The daemon then enrolls the user passphrase, if there
is one, and a recovery key. With a TPM only, the recovery key replaces the install
key. In `SysInstall.Run` the frontend enrolls the recovery key instead. The daemon
then mounts the copy, writes its UUIDs, removes the live entry, and grows the root. See `fisherman/internal/repart` and
`internal/postfix` in `tuna-os/fisherman` at the `fisherman_ref` that
`tunaos.toml` pins.

The `hooks/initrd-90medium-install/hooks.d/` slot stays for the btrfs
seed/migrate work of #4908. EL10 needs no hook there.

## Handoff

`fishermand` decides the takeover mode. In `tuna-os/fisherman` at the
`fisherman_ref` that `tunaos.toml` pins (`58dd8cd3`),
`handoff.Decide()` returns `soft_reboot` for an EL base, but
`handoff.Handoff()` returns `ErrDeferred` for `soft_reboot`. `DecideHandoff()`
never passes the EL fact. It returns `migrate` on a btrfs seed medium that can
move the running system, and `reboot` otherwise. So the pinned daemon asks for
a normal reboot on every EL10 cell. That can change with the pin: read the
source again when `fisherman_ref` moves.

A normal reboot loads the kernel and the command line from the boot entry
that the post-install fixups wrote. That entry has no `tunaos.live`.

The probe `hooks/el10-soft-reboot-probe` guards a future soft-reboot
change. It exits 10 on every EL10 cell, because their target is plain
ostree and ostree's `prepare-soft-reboot` is composefs-only.

## Out of scope

#4909 owns the soft-reboot mechanism or the measured decision to stay on
a normal reboot. It does not own the copy tool: the daemon owns that.