---
symptom: "zypper cannot install the factory's `quickshell` on Tumbleweed: ``nothing provides 'libQt6Gui.so.6(Qt_6.11.2_PRIVATE_API)(64bit)' needed by the to be installed quickshell-0.3.0-1.x86_64`` ([run 51730100125](https://github.com/tuna-os/tunaOS/actions/runs/51730100125))"
area: "general"
legacy_row: 270
---

# zypper cannot install the factory's `quickshell` on Tumbleweed: ``nothing provides …

**Symptom:** zypper cannot install the factory's `quickshell` on Tumbleweed: ``nothing provides 'libQt6Gui.so.6(Qt_6.11.2_PRIVATE_API)(64bit)' needed by the to be installed quickshell-0.3.0-1.x86_64`` ([run 51730100125](https://github.com/tuna-os/tunaOS/actions/runs/51730100125))

**Measured cause:** Quickshell links Qt's private API, so a build fits one Qt release. Tumbleweed had moved to Qt 6.12.1

**Fix:** `Containerfile.opensuse` compiles DMS and its Quickshell runtime in the image build, against the Qt that the image gets (`build_scripts/opensuse/build-dms.sh`). `verify-branding-niri.sh` fails the build when a library of the runtime does not resolve
