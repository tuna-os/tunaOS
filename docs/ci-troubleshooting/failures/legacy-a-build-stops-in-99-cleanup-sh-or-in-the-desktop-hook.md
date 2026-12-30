---
symptom: "A build stops in `99-cleanup.sh` or in the desktop hook `tuna-flatpak-remote.sh` with `ERROR: verify-flatpak-remotes: …` and `TUNAOS_FLATPAK_REMOTES_FAIL` ([#4859](https://github.com/tuna-os/tunaOS/issues/4859))"
area: "desktop"
---

# A build stops in `99-cleanup.sh` or in the desktop hook `tuna-flatpak-remote.sh` with …

**Symptom:** A build stops in `99-cleanup.sh` or in the desktop hook `tuna-flatpak-remote.sh` with `ERROR: verify-flatpak-remotes: …` and `TUNAOS_FLATPAK_REMOTES_FAIL` ([#4859](https://github.com/tuna-os/tunaOS/issues/4859))

**Measured cause:** The image has a Flatpak remote that `tunaos.toml` does not configure. On bonito, Fedora's flatpak package enabled `flatpak-add-fedora-repos.service`. At first boot it added the `fedora` and `fedora-testing` remotes. Other causes: a `.flatpakrepo` drop-in in `/etc/flatpak/remotes.d` or `/usr/share/flatpak/remotes.d`, or another enabled unit that runs `flatpak remote-add`.

**Fix:** `40-services.sh` masks `flatpak-add-fedora-repos.service` on every base. Remove the package or file that the error names, or mask its unit. Add a remote in `tunaos.toml` and in the check, not in a package. Test: `tests/bats/test_flatpak_remotes.bats`.
