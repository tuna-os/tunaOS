---
symptom: "Build Guppy `flavor=tuna` fails in the desktop stage after three attempts: `emerge: there are no ebuilds built with USE flags to satisfy \">=net-misc/freerdp-3.22.0:=[server]\"`, required by `net-misc/gnome-remote-desktop-50.2::gentoo[rdp]` (run 43631984997, job 132560526221); the earlier `binary packages have been ignored due to changed dependencies` (acct-*/flatpak) notice is harmless"
area: "desktop"
---

# Build Guppy `flavor=tuna` fails in the desktop stage after three attempts …

**Symptom:** Build Guppy `flavor=tuna` fails in the desktop stage after three attempts: `emerge: there are no ebuilds built with USE flags to satisfy ">=net-misc/freerdp-3.22.0:=[server]"`, required by `net-misc/gnome-remote-desktop-50.2::gentoo[rdp]` (run 43631984997, job 132560526221); the earlier `binary packages have been ignored due to changed dependencies` (acct-*/flatpak) notice is harmless

**Measured cause:** 99fc4bf4 added `net-misc/gnome-remote-desktop` to the guppy:tuna list for the contract's `grdctl`. Its default `rdp` flag needs `freerdp[server]`, which freerdp's IUSE leaves off. The Gentoo binhost does publish freerdp-3.32.1 builds with `server`, but the desktop stage runs `--binpkg-respect-use=y`, so they do not match local USE and emerge does not change USE itself.

**Fix:** `Containerfile.gentoo` adds `net-misc/freerdp server` to the desktop-stage `package.use/tunaos-desktops` pins. An `emerge --pretend` of the stage3 digest, base `@world` and the guppy:tuna list then resolves, with freerdp as binhost build `3.32.1-2`. Guarded by `test_gentoo_remote_desktop_enables_freerdp_server_before_desktop_emerge`.
