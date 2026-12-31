---
symptom: "A build stops with `ERROR: verify-flatpak-remotes:` and `Flatpak would install what it serves unsigned` ([#5266](https://github.com/tuna-os/tunaOS/issues/5266))"
area: "desktop"
---

# A build stops on a Flatpak remote with no signature requirement

**Symptom:** A build stops with `ERROR: verify-flatpak-remotes:` and `Flatpak would install what it serves unsigned` ([#5266](https://github.com/tuna-os/tunaOS/issues/5266))

The build stops in `99-cleanup.sh` or in the desktop hook `tuna-flatpak-remote.sh`. The full line is `<file>: remote '<name>' (<url>) has no GPGKey` (or `has no SignatureLookaside`), and then `TUNAOS_FLATPAK_REMOTES_FAIL`.

**Measured cause:** The remote is configured, but its `.flatpakrepo` file does not require a signature. Each remote needs `GPGKey`. A remote with `Url=oci+...` also needs `SignatureLookaside`. A fork meets this when `[flatpak_preinstall] remote_url` names an unsigned file. `tests/regressions/test_issue_5266_unsigned_flatpak_remote.py` reproduces it.

**Fix:** Sign what the remote serves and put the missing key in its `.flatpakrepo` file. To ship no remote of your own, set `remote_url = ""` and remove the apps with `remote = "tuna-os"`. Do not add an exception to the check.
