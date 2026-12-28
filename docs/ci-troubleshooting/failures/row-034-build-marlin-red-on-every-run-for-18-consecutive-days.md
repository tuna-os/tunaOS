---
symptom: "**Build Marlin red on every run for 18+ consecutive days**, both arches, and `just build marlin <flavor>` fails identically locally: `error: failed to run custom build command for 'selinux-sys v0.6.15'` → `selinux-sys: Failed to find 'selinux/selinux.h'`"
area: "build"
legacy_row: 34
---

# Build Marlin red on every run for 18+ consecutive days, both arches, and …

**Symptom:** **Build Marlin red on every run for 18+ consecutive days**, both arches, and `just build marlin <flavor>` fails identically locally: `error: failed to run custom build command for 'selinux-sys v0.6.15'` → `selinux-sys: Failed to find 'selinux/selinux.h'`

**Root cause:** Renovate bumped `downloads.bootc` to **v1.16.11** on 2026-09-03. That release added `selinux = { workspace = true }` to `crates/lib/Cargo.toml` as a **hard, non-optional** dependency — no feature flag to turn it off. Confirmed against the tags: `selinux-sys` is absent from v1.16.8/9/10's `Cargo.lock` and present in v1.16.11's. `selinux-sys`'s build script needs `selinux/selinux.h`. **Arch does not ship it: `libselinux` is not in the official repos at all** (`pacman -Si libselinux` → "package not found"). So there is nothing to add to `Containerfile.arch`'s bootc-builder stage. Not a tunaOS regression: an upstream dependency change that is unbuildable on a non-SELinux distro. Note also that the failures predate 09-03, so at least one *earlier* cause is still unidentified. This row explains the current one, not the whole 18-day streak.

**Fix:** Pinned back to **v1.16.10** as a **CEILING**. It is the opposite of the FLOOR pin for tacklebox directly below it in the same file, and the comment says so. A reader who takes one for the other reintroduces this with a well-meant bump. We verified this: `Containerfile.arch`'s bootc-builder stage builds on a clean `archlinux:latest` at **both** versions — v1.16.11 fails as above, v1.16.10 completes. A full `just build marlin niri` then reached `BUILD_EXIT=0`. **A pin alone would not have held** — Renovate would re-bump it next run, which is how it arrived. So `renovate.json` carries a matching `allowedVersions: "<=1.16.10"`, and `tests/test_bootc_version_ceiling.py` pins both files and requires them to agree. The rule's description must name the exit condition (bootc makes selinux optional, or Arch ships libselinux), because a ceiling with no stated way out becomes permanent by accident
