# Draft MR: installer: Say what failed in one sentence and offer Try again

Submit `patches/0010-*.patch` to https://gitlab.gnome.org/Teams/STF/setup.
Do NOT post from an agent account; a human submits this file's content.

## Title

<!-- ste-disable: upstream commit subject, must match the patch -->
installer: Say what failed in one sentence and offer Try again
<!-- ste-enable -->

## Description

The failed-install page printed the raw error from systemd-sysinstall,
for example `io.systemd.System (EIO)`, and offered no way forward.

With this patch the page shows one sentence: the installation did not
finish and the installer may have changed the disk. A Try again button runs the
installation again with the same wipe choice. The raw error stays in the
log. The log pointer names the tunaOS daemon, so upstream may want it
configurable.

## Checklist

- Patch applies on the pinned commit in `PIN` after 0009.
- Not compiled and not run: no Rust toolchain or blueprint-compiler on the
  host that wrote this patch.
