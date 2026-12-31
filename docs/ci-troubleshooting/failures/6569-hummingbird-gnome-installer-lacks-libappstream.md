---
symptom: "`hummingbird:gnome` `Image installer` fails live boot with `no readiness stamp below $XDG_RUNTIME_DIR`; the journal has `gnome-setup: error while loading shared libraries: libappstream.so.5`"
area: "installer"
---

# hummingbird:gnome live installer cannot start without libappstream

**Symptom:** `hummingbird:gnome` `Image installer` fails live boot with `no readiness stamp below $XDG_RUNTIME_DIR`; the journal has `gnome-setup: error while loading shared libraries: libappstream.so.5` (run 52766345781, CD and USB).

**Measured cause:** the live journal has `/usr/bin/gnome-setup: error while loading
shared libraries: libappstream.so.5: cannot open shared object file`. gnome-setup is
built against appstream-devel (`installer-medium/frontends/gnome/build.sh`), and no
package of the hummingbird GNOME set pulled the library in.

**Fix:** `appstream` is in `required` of `[desktops.gnome.packages.hummingbird]`
(#6569). Unproven until a rebuilt image passes live boot.
