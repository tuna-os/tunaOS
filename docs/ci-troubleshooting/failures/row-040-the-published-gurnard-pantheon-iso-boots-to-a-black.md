---
symptom: "The published **gurnard-pantheon** ISO boots to a **black screen** — `stddev=0` on every captured frame across three `--published` harness runs, including one with a 420s boot settle. No sshd on production media to diagnose from inside"
area: "installer"
legacy_row: 40
---

# The published gurnard-pantheon ISO boots to a black screen — `stddev=0` on every captured …

**Symptom:** The published **gurnard-pantheon** ISO boots to a **black screen** — `stddev=0` on every captured frame across three `--published` harness runs, including one with a 420s boot settle. No sshd on production media to diagnose from inside

**Root cause:** `live-iso/common/src/customize-live.sh`'s desktop detection has branches for plasma, niri, cosmic and xfce, and `DESKTOP` **defaults to `gnome`** — there was no pantheon branch. So a Pantheon image ran `desktop-gnome.sh`, which writes **GDM** autologin. Verified by mounting the published ISO: `/etc/gdm/custom.conf` is present carrying `AutomaticLoginEnable=True` / `AutomaticLogin=liveuser`; **no gdm, gdm3, sddm or greetd is shipped at all**; `lightdm` is the only display manager and `/etc/systemd/system/display-manager.service` → `lightdm.service`; `/etc/lightdm/` has **no autologin** anywhere; and `liveuser` **does** exist. The account was fine — nothing logged it in, so no session ever started

**Fix:** Added a `pantheon` detection branch (matches `wayland-sessions/pantheon-wayland.desktop` or `xsessions/pantheon.desktop`) and a `desktop-pantheon.sh` adapter that writes **LightDM** autologin to `/etc/lightdm/lightdm.conf.d/`, picks `autologin-session` from a session file that actually exists (pointing it at a missing session reproduces the same black screen by another route), and installs the standard installer autostart entry. Nine tests drive the **real** detection block against fake session roots and were confirmed to fail when the branch is reverted; one asserts the adapter's *code* never writes gdm config while its header may still explain the mistake. **The shape to remember:** a detection default is a silent fallback — an unrecognised desktop does not fail, it becomes gnome, and every downstream assumption follows from that wrong answer
