---
symptom: "wolffish first boot enables about 100 units nobody asked for: `bootc-image-factory-build.service` starts and fails, `podman.socket`, `avahi-daemon` and `systemd-oomd` run ([#5479](https://github.com/tuna-os/tunaOS/issues/5479))"
area: "boot"
---

# wolffish first boot enables about 100 units nobody asked for …

**Symptom:** wolffish first boot enables about 100 units nobody asked for: `bootc-image-factory-build.service` starts and fails, `podman.socket`, `avahi-daemon` and `systemd-oomd` run ([#5479](https://github.com/tuna-os/tunaOS/issues/5479))

**Measured cause:** Wolfi ships only `90-systemd.preset`, with no `disable *`, so `systemctl preset-all` enables every unit with an `[Install]` section. A catch-all alone would also disable `polkit-agent-helper.socket`, and `disable greetd.service` (there for COSMIC) removes xfce's and niri's display manager.

**Fix:** `99-tunaos-wolffish-default.preset` disables the rest; `50-tunaos-wolffish.preset` names what wolffish needs; `install-desktop.sh` writes `40-tunaos-greetd.preset` where greetd is the display manager. A new unit a desktop needs must be named. `tests/test_wolffish_presets.py`.
