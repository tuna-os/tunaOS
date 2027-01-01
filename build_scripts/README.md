# build_scripts/ layout

The naming scheme is self-documenting along two axes:

- **Directories = code path.** Which Containerfile/stage runs a script is
  visible from its location.
- **Numeric prefixes = execution order.** Numbered scripts are the common
  base-image phases, run in ascending order by the base Containerfiles
  (`Containerfile.el10`, `Containerfile.ubuntu`, `Containerfile.debian`).

```
build_scripts/
├── lib.sh                     # shared library — sourced by everything as
│                              #   /run/context/build_scripts/lib.sh
├── lib/                       # side-effect-free modules exposed by lib.sh
│   ├── platform.sh            # OS/image detection (tunaos_detect_platform)
│   ├── packages.sh            # package adapters, retries, wishlist, RPM guards
│   ├── reporting.sh           # CI warnings, bootc lint, package manifest
│   ├── custom_packages.py     # parse and validate custom/packages.yaml
│   └── service-policy.sh      # unit, display-manager, and login policy
├── ci-dnf-bin/                # PATH-shadowing wrapper for bihar dnf cache
│   └── dnf                    #   when /run/ci-dnf-cache is mounted, injects
│                              #   --setopt=cachedir and keepcache=1 (skips
│                              #   `clean all|packages`, --version, -h, --help)
│
│   # ── base-image phases (run in numeric order) ─────────────────────
├── 00-copy-files.sh           # overlay system_files into the image
├── 01-workarounds.sh          # temporary hacks (goal: empty)
├── 10-base-packages.sh        # core package set
├── 20-packages.sh             # main package set
├── 26-packages-post.sh        # post-package config (branding, plymouth…)
├── 40-services.sh             # systemd service enablement
├── 90-image-info.sh           # os-release / image metadata
├── 99-cleanup.sh              # final cleanup (always last)
│
│   # ── called directly by Containerfiles, not part of the numeric run ──
├── install-remora.sh           # install the pinned remora binary
├── install-rpak.sh             # install the pinned rpak Flatpak CLI wrapper
├── update-kernel-and-boot-files.sh  # Skipjack: finish a kernel and boot file
│                              #   upgrade; called by 10-base-packages.sh
├── install-uupd.sh             # install the pinned uupd binary and units
├── free-uid-1000.sh           # remove the stock account at UID 1000 so a
│                              #   live ISO can place its own user there.
│                              #   Takes no distro flags, so any Containerfile
│                              #   calls it in one line. Containerfile.arch
│                              #   does; el10 and ubuntu reach it through
│                              #   01-workarounds.sh.
│
├── desktop/                   # desktop stage (per-DE Containerfile targets)
│   ├── install-desktop.sh     #   manifest-driven installer (dnf/pacman/…)
│   │                          #   reads manifests/desktops/<de>.yaml,
│   │                          #   generated from tunaos.toml
│   ├── configure-desktop-runtime.sh  # Ubuntu path: DM + contract wiring
│   ├── niri.sh xfce.sh        #   the last Ubuntu per-DE installers; being
│   │                          #   retired in favour of install-desktop.sh
│   │                          #   (docs/VISION.md). Containerfile.ubuntu is their
│   │                          #   only caller — gnome, kde, cosmic and
│   │                          #   pantheon are on the manifest path.
│   ├── zfs.sh                 #   grouper gnome-zfs flavor add-on
│   ├── kcm-ublue.sh
│   ├── tuna-flatpak-remote.sh
│   ├── flatpak-preinstall.sh
│   ├── apt-monospace-font.sh  #   Debian/Ubuntu GNOME: no Adwaita Mono package
│   ├── tuna-greeter.sh        #   marlin, wolffish: Tuna login screen
│   └── tuna-gdm-theme.sh      #   layers the variant accent over GDM styles
│                              #   manifests reference helpers by bare name
├── overlay/                   # Containerfile.overlay, keyed by OVERLAY_TYPE
│   ├── hwe.sh                 #   OVERLAY_TYPE=hwe
│   ├── nvidia.sh              #   OVERLAY_TYPE=nvidia
│   └── cachyos.sh             #   OVERLAY_TYPE=cachyos (marlin)
│
├── checks/                    # build/runtime contracts (fail loudly)
│   ├── verify-desktop-experience.sh  # build: session/DM/launcher/unit
│   │                          #   validation; --runtime: serial markers
│   └── e2e-runtime-checks.sh  # snosi-derived installed-system TAP checks,
│                              #   baked to /usr/libexec/tunaos/ by
│                              #   install-e2e-runtime-checks.sh. They run
│                              #   only when the boot has tunaos.e2e, and
│                              #   scripts/iso-e2e.sh harvests them.
│
├── bootc/                     # Ubuntu/Debian bootcification (finalize, …)
└── apply-custom.sh            # Containerfile.custom entry point
```

Conventions:

- New base phase? Pick a free number that reflects its position; keep gaps
  so later insertions don't force renumbering.
- New desktop? Add a `[desktops.<name>]` profile to `tunaos.toml` — no
  script needed. `python3 scripts/config.py generate` writes the gitignored
  `manifests/desktops/<name>.yaml` that `desktop/install-desktop.sh` reads.
  Ubuntu still needs a `desktop/<name>.sh` until it migrates to the manifest
  path.
- Scripts source the shared library via the absolute build-context path
  (`/run/context/build_scripts/lib.sh`), so scripts can move between
  subdirectories without breaking.
- Manifest `post_install` entries are bare filenames resolved against
  `build_scripts/desktop/`.

Reporting helpers can be loaded directly from `lib/reporting.sh`. Loading this
module only defines `warn_on_fail`, `lint_image`, and `emit_packages_manifest`.
Callers supply image metadata (`IMAGE_NAME`, `MAJOR_VERSION_NUMBER`,
`DESKTOP_FLAVOR`, `PKG_MGR`) when they call a helper. Existing build stages keep
sourcing `lib.sh`, which loads the module and retains platform detection.

A script can source the package helpers directly from `lib/packages.sh`. This
module only defines the package-manager adapters, retry/wishlist functions, the
Fedora version probe, and the Rawhide rpmdb guards. Callers supply `PKG_MGR`
and image metadata (`IMAGE_NAME`, `MAJOR_VERSION_NUMBER`, `IS_FEDORA`) when they
invoke a helper.

`tests/test_build_library_contract.py` checks the exported flags and functions
on RPM, Debian, Arch, openSUSE, and Gentoo fixtures, with and without a cache.
It also checks that platform, package, and reporting modules load without
source-time initialization.

`lib.sh` is a facade. Put a new function in a `lib/` module and source it from
`lib.sh`. The same test file fails when `lib.sh` gains a function.

When `/run/ci-dnf-cache` (or `TUNAOS_CI_DNF_CACHEDIR`) is a directory and appears
as an active mountpoint in `/proc/self/mountinfo` (or `TUNAOS_CI_DNF_MOUNTINFO` in
tests), `lib.sh` prepends `build_scripts/ci-dnf-bin` to `PATH` so `dnf` calls
(including `dnf_retry`) pass `--setopt=cachedir=... --setopt=keepcache=1` to the
real `dnf` without editing `/etc/dnf/dnf.conf` in the image. `ci-dnf-bin/dnf`
repeats the `/proc/self/mountinfo` check so an existing unmounted directory
(such as an empty `/run/ci-dnf-cache` left in a `SKIP_RECHUNK=1` image) passes
through unchanged, as do `dnf clean all`, `dnf clean packages` (`99-cleanup.sh`
runs the first), and `--version`/`-h`/`--help`.
