---
symptom: "`qualify-hummingbird-oci.yml`: `tuna` candidate fails with `No match for argument: tuna-desktop-1.0.0~beta.3-1.bfin1` while control builds; `cosmic` and `gnome` report `package-set-differs` (run 51924833259, [#5926](https://github.com/tuna-os/tunaOS/issues/5926))"
area: "desktop"
legacy_row: 293
---

# `qualify-hummingbird-oci.yml`: `tuna` candidate fails with …

**Symptom:** `qualify-hummingbird-oci.yml`: `tuna` candidate fails with `No match for argument: tuna-desktop-1.0.0~beta.3-1.bfin1` while control builds; `cosmic` and `gnome` report `package-set-differs` (run 51924833259, [#5926](https://github.com/tuna-os/tunaOS/issues/5926))

**Measured cause:** The OCI repo `tunaos-packages:hummingbird-x86_64` (`sha256:8c0812d7…`) is not a copy of the `tunaos-repo` mirror: its index has only `tuna-desktop` beta.4 (the profile pins beta.3), lacks `.fc43` builds the mirror has, and carries newer builds and extra packages that shadow `utah-packages`. These indexes do not explain every `cosmic` difference: classes E to H are wholly or partly undetermined

**Fix:** Not fixed. Close the gap in tuna-os/tunaos-packages, run the workflow again, and investigate any difference that remains. Per-package classes: [HUMMINGBIRD-OCI-QUALIFICATION.md](../../HUMMINGBIRD-OCI-QUALIFICATION.md#result-run-51924833259)

**Seen again:** run 52887037765, package digest `sha256:2b17863a…`, has the same `tuna` error and the same `cosmic` and `gnome` package names and versions.
