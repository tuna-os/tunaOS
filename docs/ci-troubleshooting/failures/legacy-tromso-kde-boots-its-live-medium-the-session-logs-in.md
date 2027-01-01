---
symptom: "tromso:kde boots its live medium, the session logs in, and live-boot fails with `no readiness stamp`. Both lanes log `medium-live-installer[...]: error: GPG: Unable to export keys: GPGME: No data` about 20 s after login, and `flatpak-appstream-refresh.service` fails with the same line on every boot (image-installer runs 48688801373, 48707206633)"
area: "installer"
---

# tromso:kde boots its live medium, the session logs in, and live-boot fails with …

**Symptom:** tromso:kde boots its live medium, the session logs in, and live-boot fails with `no readiness stamp`. Both lanes log `medium-live-installer[...]: error: GPG: Unable to export keys: GPGME: No data` about 20 s after login, and `flatpak-appstream-refresh.service` fails with the same line on every boot (image-installer runs 48688801373, 48707206633)

**Measured cause:** The build host's flatpak bakes the medium's store and never reads the image's `remotes.d`, so the image's flatpak adds tromso's extra FlatPark remote at its first command on the medium. The live clock reads 2011-11-11, BuildStream's file date, so gpg refused the FlatPark key (made in 2026): `key 87283E7A6DFC22BC was created 5334 days in the future`, `no valid user IDs`. The import yields no key, and every `flatpak run` stops there. In a container with a real clock the same image imports both keys

**Fix:** `bake-flatpaks.sh` runs the live image's own flatpak (`flatpak remotes --system`) against the baked store on the build host, so the image's `remotes.d` is applied before the medium boots ([#5685](https://github.com/tuna-os/tunaOS/pull/5685)). `tests/bats/test-installer-medium.bats` checks the step for tromso:kde
