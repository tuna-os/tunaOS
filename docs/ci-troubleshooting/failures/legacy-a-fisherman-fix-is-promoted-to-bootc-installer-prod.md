---
symptom: "A fisherman fix is promoted to bootc-installer `prod`, but the next `live-overlay` build still records the old `org.tunaos.live-overlay.installer` digest for the XFCE (or COSMIC) frontend"
area: "installer"
---

# A fisherman fix is promoted to bootc-installer `prod`, but the next `live-overlay` build …

**Symptom:** A fisherman fix is promoted to bootc-installer `prod`, but the next `live-overlay` build still records the old `org.tunaos.live-overlay.installer` digest for the XFCE (or COSMIC) frontend

**Measured cause:** `release.yml` published only frontends whose tree changed (`published_freshness.touches`). A bump of the `fisherman` gitlink counted for GNOME only, although the KDE, COSMIC, niri and XFCE manifests all build that submodule. Release run 43589438056 had `Publish (xfce)` and `Publish (cosmic)` skipped.

**Fix:** [tuna-os/bootc-installer#401](https://github.com/tuna-os/bootc-installer/pull/401) counts the gitlink and `shared/flatpak/fisherman.json` for the four frontends. Until it ships, republish by hand: Actions → Publish Flatpak on the newest release tag, then rebuild the overlay and check its label.
