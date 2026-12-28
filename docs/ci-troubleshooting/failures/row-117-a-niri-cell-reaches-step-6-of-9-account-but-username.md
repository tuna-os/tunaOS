---
symptom: "A niri cell reaches \"Step 6 of 9 · Account\", but Username and both Password entries stay empty and Continue stays off. Stage 2 fails with \"the install did not start after 40 steps; last page 'account'\" (image-installer run 46703632252, all four niri cells)"
area: "installer"
legacy_row: 117
---

# A niri cell reaches "Step 6 of 9 · Account", but Username and both Password entries stay …

**Symptom:** A niri cell reaches "Step 6 of 9 · Account", but Username and both Password entries stay empty and Continue stays off. Stage 2 fails with "the install did not start after 40 steps; last page 'account'" (image-installer run 46703632252, all four niri cells)

**Measured cause:** On the full-screen niri card, tesseract reads the negated labels as `UI`, `rd` and `ag`, so `label_at` finds no label and the walk types nothing (`usb-2-ocr-07.png`)

**Fix:** When the first read of an account or encryption page has no form label, `ocr_fallback.form_words` reads the page again with `format=gray,negate,eq=contrast=2`. `tests/fixtures/installer-e2e/account-page-niri.png` holds the page
