---
symptom: "A Wolfi (wolffish) image has an empty /var/lib/db/sbom: no per-package SBOMs"
area: "build"
---

# Wolfi's per-package SBOMs are lost in the /var wipe

**Symptom.** A Wolfi (wolffish) image has an empty /var/lib/db/sbom: no per-package SBOMs.

**Cause.** Wolfi packages record their SBOM in `/var/lib/db/sbom`, and
`build_scripts/bootc/ostree-layout.sh` wipes `/var`. The apk database itself is
in `/usr/lib/apk` and survives.

**Fix.** `ostree-layout.sh` moves the SBOMs to `/usr/lib/sysimage/apk-sbom`
before the wipe and links `/var/lib/db/sbom` back, at build time and through
`tmpfiles.d/apk-sbom.conf` (tunaOS#5348).
`tests/bats/test_bootc_ostree_layout.bats` runs the script against a fixture.
