---
symptom: "guppy:xfce strict install fails in the GUI: `useradd: Warning: missing or non-executable shell '/bin/bash'` then `useradd: cannot create directory /var`, `creating user: useradd (--root /mnt/fisherman-target/state/deploy/<hash>) … exit status 12` (iso-builder run [43562471545](https://github.com/tuna-os/iso-builder/actions/runs/43562471545))"
area: "installer"
---

# guppy:xfce strict install fails in the GUI …

**Symptom:** guppy:xfce strict install fails in the GUI: `useradd: Warning: missing or non-executable shell '/bin/bash'` then `useradd: cannot create directory /var`, `creating user: useradd (--root /mnt/fisherman-target/state/deploy/<hash>) … exit status 12` (iso-builder run [43562471545](https://github.com/tuna-os/iso-builder/actions/runs/43562471545))

**Measured cause:** The install is composefs-native (`state/deploy/<64-hex>`), not an ostree-layout defect: that deploy root holds only `etc` and `var`, so the missing `/bin/bash` warning is expected. fisherman dropped `--create-home` there, but useradd also creates the home when `login.defs` says `CREATE_HOME yes`. Measured in layer 0 of `ghcr.io/tuna-os/guppy:xfce`: `etc/login.defs` has `CREATE_HOME yes` and `etc/default/useradd` has `HOME=/var/home`. useradd then tries to mkdir `/var/home/<user>` under `--root` and exits 12.

**Fix:** fisherman passes `--no-create-home` on the composefs branch ([tuna-os/fisherman#484](https://github.com/tuna-os/fisherman/pull/484), test with a `Falsification:` line). The first boot builds the home from the tmpfiles.d snippet. The fix reaches the overlay only through the republished XFCE Flatpak (next row).
