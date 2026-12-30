---
symptom: "On apt live media the live session logs in, but no installer window opens, and `live-boot` fails with `no readiness stamp`. grouper:cosmic logs `medium-live-installer: error: Not allowed to query parental controls data for user 1000`. grouper:xfce logs `org.freedesktop.PolicyKit1 was not provided by any .service files` (run 46703632252, [#5289](https://github.com/tuna-os/tunaOS/issues/5289))"
area: "installer"
legacy_row: 127
---

# On apt live media the live session logs in, but no installer window opens, and …

**Symptom:** On apt live media the live session logs in, but no installer window opens, and `live-boot` fails with `no readiness stamp`. grouper:cosmic logs `medium-live-installer: error: Not allowed to query parental controls data for user 1000`. grouper:xfce logs `org.freedesktop.PolicyKit1 was not provided by any .service files` (run 46703632252, [#5289](https://github.com/tuna-os/tunaOS/issues/5289))

**Measured cause:** Debian and Ubuntu build flatpak against libmalcontent. Each `flatpak run` asks accounts-daemon for the parental controls of the user, and accounts-daemon asks polkit. grouper:cosmic, grouper:xfce and flounder:xfce have no polkitd (`--no-install-recommends` drops it), and the medium layer did not add it. The ISO already installs it (`ensure_polkit`, iso-builder run 42689145647)

**Fix:** `Containerfile.live` runs `installer-medium/live-polkit.sh`, which installs polkitd when the image has no `org.freedesktop.PolicyKit1.service`. When `live-boot` fails, the harness also collects `~/.xsession-errors`, because X11 autostart output goes there and not to the journal. `tests/regressions/test_issue_5289_*.py` covers it
