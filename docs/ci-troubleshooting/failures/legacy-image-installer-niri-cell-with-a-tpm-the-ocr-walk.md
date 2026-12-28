---
symptom: "Image installer, niri cell with a TPM: the OCR walk presses Continue on the \"Disk encryption\" page again and again (`ocr: step N page 'encryption'` up to 40), then \"the install did not start\" (karnataka pod, medium run 45822993049)"
area: "installer"
---

# Image installer, niri cell with a TPM: the OCR walk presses Continue on the "Disk …

**Symptom:** Image installer, niri cell with a TPM: the OCR walk presses Continue on the "Disk encryption" page again and again (`ocr: step N page 'encryption'` up to 40), then "the install did not start" (karnataka pod, medium run 45822993049)

**Measured cause:** The niri frontend opens that page on "Passphrase" with empty entries. The entry is below its label, so the walk typed into the "Passphrase" radio row, and Continue stayed off. Its account page names the second entry "Password again", not "Confirm password"

**Fix:** With `--tpm` the walk presses the "TPM" row when the page shows "Enter passphrase" and then types no passphrase there; it also types into "Password again"
