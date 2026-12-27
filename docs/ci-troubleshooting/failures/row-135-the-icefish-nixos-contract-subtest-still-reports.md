---
symptom: "The Icefish (NixOS) contract subtest still reports `missing required path: /usr/share/wayland-sessions/*gnome*.desktop` (and gvfsd, keyring, user units) after #5265 taught `verify-desktop-experience.sh` to resolve `/usr` paths through `/run/current-system/sw`, `PATH` and `XDG_DATA_DIRS`"
area: "desktop"
legacy_row: 135
---

# The Icefish (NixOS) contract subtest still reports …

**Symptom:** The Icefish (NixOS) contract subtest still reports `missing required path: /usr/share/wayland-sessions/*gnome*.desktop` (and gvfsd, keyring, user units) after #5265 taught `verify-desktop-experience.sh` to resolve `/usr` paths through `/run/current-system/sw`, `PATH` and `XDG_DATA_DIRS`

**Measured cause:** The NixOS image did not install that file. `icefish-base.nix` installed a copy at icefish/vendor/verify-desktop-experience.sh (now deleted). The git blob of the copy (`c7fbaab7`) is the checker before #5265 (`git show 45f50765` names it as the pre-image). The copy arrived with the icefish subtree move (`31386940`) and nothing tied it to the original

**Fix:** The copy is gone. `flake.nix` sets `icefish.desktopContract = ./build_scripts/checks/verify-desktop-experience.sh`, and the module installs that file. `tests/regressions/test_issue_5242_icefish_ships_shared_contract.py` fails on a copy of any `build_scripts/checks` script under `icefish/`.
