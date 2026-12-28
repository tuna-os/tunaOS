---
symptom: "marlin:cosmic installs, then first boot shows a text `marlin login:` on tty1 instead of the COSMIC greeter (#4537, iso-builder run [43519052730](https://github.com/tuna-os/iso-builder/actions/runs/43519052730)); the runtime contract still passed"
area: "installer"
---

# marlin:cosmic installs, then first boot shows a text `marlin login:` on tty1 instead of …

**Symptom:** marlin:cosmic installs, then first boot shows a text `marlin login:` on tty1 instead of the COSMIC greeter (#4537, iso-builder run [43519052730](https://github.com/tuna-os/iso-builder/actions/runs/43519052730)); the runtime contract still passed

**Measured cause:** The Arch manifest named `greetd` as the display manager. Arch's greetd ships the stock `agreety --cmd /bin/sh` config. `cosmic-greeter.service`, which runs greetd with `/etc/greetd/cosmic-greeter.toml`, was enabled by nothing. The contract accepted `greetd.service` for COSMIC and read the greetd config only for xfce.

**Fix:** `[desktops.cosmic-arch]` names `cosmic-greeter`. The contract now also fails a COSMIC image whose greetd session command is agreety. Guarded by `tests/test_arch_cosmic_display_manager.py`.
