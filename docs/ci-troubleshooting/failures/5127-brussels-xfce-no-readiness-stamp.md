---
symptom: "no readiness stamp below $XDG_RUNTIME_DIR"
area: "installer"
---

# brussels:xfce image-installer: no readiness stamp on USB and CD (#5127, #6449)

**Symptom:** Image-installer run 52637888595 (`main`, 2026-12-29) fails stage 1
(`live-boot`) for `brussels:xfce` on both USB and CD:
`no readiness stamp below $XDG_RUNTIME_DIR`. No later stage runs, so the run
says nothing about the screen reader (#5127).

**Measured cause:** unknown. The `image-installer-brussels-xfce` artifact shows:

- The medium boots to the "Brussels Live (try or install)" entry and answers SSH.
- The `1-live-boot` pictures show a text console and no desktop. USB shows
  `fs-verity (sda2, inode 788111): Error -4 getting verity descriptor size`.
  CD shows the same error on `loop1p2`, inode 788120, then write I/O errors on
  `loop1`.
- `greetd.service`, `seatd.service` and `zswap-setup@default\x2dswap.service`
  are failed. USB also lists `medium-sr0@sr0.service` as not found and failed.
  `display-manager` is `failed`. `medium-live-setup` is `active`.
- The `liveuser` session does not stay up. The journal tail repeats
  `xfce4-session: Cannot open display: .` after
  `xfwl4 on the user bus /run/user/1000/bus`.
- The autostart entry `org.tunaos.installer-live.desktop` and the Flatpak
  `org.tunaos.InstallerXfce` are present. No frontend process is running.
- The artifact records no image digest.

The guest diagnostics hold no `greetd`, `seatd` or `xfwl4`
error text, because `liveuser` cannot read the system journal (`sudo` asks for a
password). The files do not show whether the fs-verity error is related.

**Fix:** none yet, tracked in #6449. The next step is to get the system journal of `greetd` and `seatd` from a live
boot of this medium, and find why they fail.
