---
symptom: "`hummingbird:cosmic` fails in the before-install codec step: `package libavcodec-free-9.0.1-2.hum1.bfin.x86_64 from utah-packages requires libjxl.so.0.12()(64bit), but none of the providers can be installed` and `cannot install both libjxl-1:0.11.2 from tunaos-hummingbird and libjxl-1:0.12.0 from utah-packages` (run 48183224659)"
area: "desktop"
legacy_row: 137
---

# `hummingbird:cosmic` fails in the before-install codec step …

**Symptom:** `hummingbird:cosmic` fails in the before-install codec step: `package libavcodec-free-9.0.1-2.hum1.bfin.x86_64 from utah-packages requires libjxl.so.0.12()(64bit), but none of the providers can be installed` and `cannot install both libjxl-1:0.11.2 from tunaos-hummingbird and libjxl-1:0.12.0 from utah-packages` (run 48183224659)

**Measured cause:** utah moved `ffmpeg-free` to a libjxl 0.12 soname bump. `tunaos-hummingbird` (priority 5) beats utah (priority 6) and has only libjxl 0.11.2

**Fix:** The `install-hummingbird-utah-codecs` operation also excludes `libjxl*` from `tunaos-hummingbird`. Test: `tests/regressions/test_issue_2513_hummingbird_cosmic_resolves_with_utah.py` (tunaOS#5599)
