---
symptom: "`Installers build fisherman from tuna-os/fisherman` fails on `main` with `cosmic: no fisherman git source found -- the manifest shape changed` and the same error for kde, niri and xfce (run 43227889331)"
area: "installer"
legacy_row: 74
---

# `Installers build fisherman from tuna-os/fisherman` fails on `main` with …

**Symptom:** `Installers build fisherman from tuna-os/fisherman` fails on `main` with `cosmic: no fisherman git source found -- the manifest shape changed` and the same error for kde, niri and xfce (run 43227889331)

**Root cause:** bootc-installer#351 (2026-11-11) moved the fisherman module of those four manifests to `shared/flatpak/fisherman.json`. The manifests now name that file as a string module entry. The module builds from a `type: dir` source, `../../fisherman`, which is the `fisherman` submodule. The check read only inline modules with a `git` source, so it found nothing and failed closed

**Fix:** `check-installer-fisherman-pins.py` reads all five manifests, including gnome's `flatpak/org.bootcinstaller.Installer.json`, and follows string module entries. For a `type: dir` source it finds the matching `.gitmodules` entry and audits the committed gitlink at `prod`. A `dir` source that is not a submodule, or a path outside the repository, fails the check

**Later (2026-12-31):** fisherman moves into the `fisherman/` folder of tuna-os/installer, with its history. A `dir` source that is that folder also passes: the check reads installer `dev` and looks for the floor commit there.
