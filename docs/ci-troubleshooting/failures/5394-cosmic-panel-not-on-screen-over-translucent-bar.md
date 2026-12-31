---
symptom: "`bonito-rawhide:cosmic` `Image installer` fails stage 6 with `the picture is no desktop: the COSMIC panel is not on the screen` while the picture shows the panel; `installer-pages` is `unverified`; stage 7 says `stage 6 found no user session` (#5394, run 51954301733)"
area: "installer"
---

# The harness does not see a translucent COSMIC panel, or the disk row under it

**Symptom:** `bonito-rawhide:cosmic` `Image installer` fails stage 6 with `the picture is no desktop: the COSMIC panel is not on the screen` while the picture shows the panel; `installer-pages` is `unverified`; stage 7 says `stage 6 found no user session` (#5394, run 51954301733)

**Measured cause:** three harness defects, on cdrom and usb; the screenshots were opened.
The panel is translucent: 57-61% of each row was within ±6 of the bar's median colour (the check needs 75%), 99% within ±18, and all columns change between rows 31 and 32. A looser match alone also takes the COSMIC greeter (98% within ±18, 2% edge).
The disk page shows `/dev/vda · 64 GiB · VirtIO` in small grey text; OCR read `ae 64 gib virtlo`, so no row matched `/dev/vda`.
Stage 7 printed the no-session message for any stage 6 failure, although `tester` was on seat0.

**Fix:** `cosmic_panel` also accepts a bar within ±18 that ends in a sharp edge; `walk_ocr` finds the disk row by `64 GiB` and `VirtIO`; stage 7 repeats the stage 6 error when a user session ran. Tests: `tests/regressions/test_issue_5394_installer_grid_fixes.py` and `test_stage_7_names_what_stage_6_missed_when_a_user_session_ran`. Dispatch run 52766345781 passed `bonito-rawhide:cosmic` on cdrom and usb, and the pictures were opened.
