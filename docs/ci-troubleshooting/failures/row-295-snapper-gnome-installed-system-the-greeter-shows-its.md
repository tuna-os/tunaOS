---
symptom: "`snapper:gnome` installed system: the greeter shows its top bar and no login dialog, the typed login does nothing (`the screen is blank after the login`, `seat0 has gdm-greeter`), and the journal has `JS ERROR: Error: Argument child may not be null` in `_updateLogo` (`loginDialog.js`) (#5661, image-installer run 51796566060, both lanes, booted `sha256:0047f412…`, built from `56afba964`, which includes `f8bbd5aa8`). Row 271's fix did not by itself give a login: the run has no `profile=\"gdm\"` denial and the greeter session stays up"
area: "installer"
legacy_row: 295
---

# `snapper:gnome` installed system: the greeter shows its top bar and no login dialog, the …

**Symptom:** `snapper:gnome` installed system: the greeter shows its top bar and no login dialog, the typed login does nothing (`the screen is blank after the login`, `seat0 has gdm-greeter`), and the journal has `JS ERROR: Error: Argument child may not be null` in `_updateLogo` (`loginDialog.js`) (#5661, image-installer run 51796566060, both lanes, booted `sha256:0047f412…`, built from `56afba964`, which includes `f8bbd5aa8`). Row 271's fix did not by itself give a login: the run has no `profile="gdm"` denial and the greeter session stays up

**Measured cause:** `snapper/branding.py` set `org.gnome.login-screen logo` to `/usr/share/pixmaps/<project>-snapper.svg` and put the file into `gnome-desktop-runtime`. The greeter is gnome-shell in the `ubuntu-desktop-session` snap, whose layout binds `/usr/share/backgrounds` from that runtime but exposes only `ubuntu-logo-text-dark.svg` under `/usr/share/pixmaps`. Ubuntu's `gdm-loginDialog-Load-the-logo-image-synchronously.patch` returns NULL for a file it cannot open, and `add_child(null)` throws inside `LoginDialog._init`. The `greeter-dconf-defaults` and `/etc/.pwd.lock` messages of the same boot are not in this stack

**Fix:** Put the logo in the runtime snap's `usr/share/backgrounds` and point the key there. Unproven until an image-installer run logs in
