---
symptom: "`grouper:tuna` installs, and GNOME Initial Setup stops on an empty Typing page with Next off and the language \"Unspecified\". The live installer had the language unselected and the keyboard set to Dari (run 46218273140)"
area: "installer"
legacy_row: 102
---

# `grouper:tuna` installs, and GNOME Initial Setup stops on an empty Typing page with Next …

**Symptom:** `grouper:tuna` installs, and GNOME Initial Setup stops on an empty Typing page with Next off and the language "Unspecified". The live installer had the language unselected and the keyboard set to Dari (run 46218273140)

**Measured cause:** A composefs sysroot has no `/usr`, so `add-live-entry.sh` found no `en_US.utf8` and set no `locale.LANG`. The live session ran with `C.UTF-8`

**Fix:** tunaOS#5185: `medium-live-setup` looks for `en_US.utf8` in the live root, and the harness types a city on the Time Zone page of Ubuntu. Run 46233709017 passes all seven stages
