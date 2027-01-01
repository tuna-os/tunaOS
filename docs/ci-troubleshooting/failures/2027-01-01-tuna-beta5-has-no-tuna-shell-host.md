---
symptom: "A Tuna image with `tuna-desktop` beta.5 stops in `verify-desktop-experience.sh` because `tuna-shell-host` is missing"
area: "desktop"
---

# A Tuna image with `tuna-desktop` beta.5 stops because `tuna-shell-host` is missing

**Symptom:** A Tuna image with `tuna-desktop` beta.5 stops in `verify-desktop-experience.sh` because `tuna-shell-host` is missing. Found by reading the release, before any tunaOS image had it.

**Cause:** v1.0.0-beta.5 made Runa the shell. `packaging/arch/PKGBUILD` at that tag installs `runa-tuna` and `tuna-settings`, and no longer installs `tuna-shell-host`. The contract had one fixed list for every release.

**Fix:** `tuna_session_programs` picks the list from the version and from what is installed: `tuna-shell-host` up to beta.4, both Runa programs when either is there, and the GTK shell alone for a beta.5 package without Runa (tuna-os/tunaos-packages#1703). Test: `test_the_tuna_contract_asks_for_the_shell_of_the_installed_release` in `tests/test_tuna_admission.py`.

To compare the next release, read the program list at its tag:

```bash
git show <tag>:packaging/arch/PKGBUILD | grep 'for bin in'
```
