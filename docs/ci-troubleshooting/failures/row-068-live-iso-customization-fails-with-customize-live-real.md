---
symptom: "Live ISO customization fails with `customize-live-real.sh: Permission denied` and exit 126 (PR #3407, run 39096138132)"
area: "installer"
legacy_row: 68
---

# Live ISO customization fails with `customize-live-real.sh: Permission denied` and exit …

**Symptom:** Live ISO customization fails with `customize-live-real.sh: Permission denied` and exit 126 (PR #3407, run 39096138132)

**Root cause:** The copied script keeps mode 0644; only its wrapper is executable

**Fix:** Run the copied script through Bash. The wrapper regression runs a non-executable script and checks arguments, source data, and exit status. Metadata-only mode writes the source receipt; detection-only mode tests live-media markers. Overlay staging tags include the run and attempt so concurrent publishers cannot mix receipts
