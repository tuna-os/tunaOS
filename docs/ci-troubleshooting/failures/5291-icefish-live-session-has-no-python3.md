---
symptom: "atspi dump: guest dump is not JSON: Expecting value: line 1 column 1 (char 0); stderr: env: 'python3': No such file or directory"
area: "installer"
---

# The harness cannot read the installer of an Icefish medium

**Symptom:** stage 1 passes and stage 2 fails with `no disk page after 0 clicks; last page: []` (image-installer run 53168591361, `icefish:gnome`, USB and CD). The log repeats `env: 'python3': No such file or directory`.

**Measured cause:** the harness runs `atspi_dump_guest.py` with the guest's `python3`, and a NixOS image has none on its PATH.

**Fix:** `icefish/pkgs/medium-payload.nix` writes `/usr/share/medium-live/guest-python.env`, which the harness already reads for Snapper. It names a store Python with PyGObject and the Atspi typelib, and the payload build imports them. `install-boot` runs the harness's own script against the live installer.

## Faults of the later stages, found by reading the code

No run has reached these. The same change fixes them:

- **An encrypted root could not be opened.** The initrd had no `systemd-cryptsetup` and no `dm_crypt`: NixOS adds them only for a declared `boot.initrd.luks.devices` entry. `boot.initrd.luks.forceLuksSupportInInitrd` adds them.
- **The installed system had no account.** NixOS's GDM never starts GNOME Initial Setup, so the first boot asked on a text console. The installer now has the user page, as on Snapper, and the harness logs in with that account.
- **No `cryptsetup` command** on the installed system, so the harness could not check the recovery key.
