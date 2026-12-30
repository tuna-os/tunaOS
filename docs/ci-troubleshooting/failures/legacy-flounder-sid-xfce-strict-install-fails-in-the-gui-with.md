---
symptom: "flounder-sid:xfce strict install fails in the GUI with `Bootloader: systemd`, `Initializing ostree layout`, `error: Installing to filesystem: bootupd is required for ostree-based installs` (iso-builder run [43571943575](https://github.com/tuna-os/iso-builder/actions/runs/43571943575)); grouper:xfce passes the same step"
area: "installer"
---

# flounder-sid:xfce strict install fails in the GUI with `Bootloader: systemd` …

**Symptom:** flounder-sid:xfce strict install fails in the GUI with `Bootloader: systemd`, `Initializing ostree layout`, `error: Installing to filesystem: bootupd is required for ostree-based installs` (iso-builder run [43571943575](https://github.com/tuna-os/iso-builder/actions/runs/43571943575)); grouper:xfce passes the same step

**Measured cause:** The recipe was right (`bootloader=systemd`, composefs). The browser build binds `live-overlay:flounder-xfce-sid` (the published image is `flounder:xfce-sid`, the same tag rule as #4497), and that overlay carried an older XFCE bundle: the walkthrough JSON names installer digest `375556f3…`, grouper's passing run names `ee0ccd0b…`. The older bundle did not honour `composeFsBackend`, so bootc took the ostree path with the systemd-boot loader.

**Fix:** Rebuild the overlay: `live-overlay.yml -f variant=flounder-sid -f flavors=xfce`. `skopeo inspect --config` on `live-overlay:flounder-xfce-sid` must show `org.tunaos.live-overlay.installer` `org.tunaos.InstallerXfce@ee0ccd0b…`. Re-run 43577830751 with that overlay installed on both legs and logged in on the plain leg.
