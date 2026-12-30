---
symptom: "`python3 scripts/branding/check-artwork.py` ends in `ModuleNotFoundError: No module named 'uharfbuzz'` and a `CalledProcessError`; `--write` with an emoji that has no drawing leaves `system_files/usr/share/tunaos/{logos,lettermarks,fastfetch}` empty"
area: "general"
legacy_row: 64
---

# `python3 scripts/branding/check-artwork.py` ends in …

**Symptom:** `python3 scripts/branding/check-artwork.py` ends in `ModuleNotFoundError: No module named 'uharfbuzz'` and a `CalledProcessError`; `--write` with an emoji that has no drawing leaves `system_files/usr/share/tunaos/{logos,lettermarks,fastfetch}` empty

**Root cause:** The script ran the generators without checking `requirements-branding.txt`, and `--write` deleted the committed artwork before generating. Measured with system Python 3.15 and no branding requirements

**Fix:** The script names the missing packages and the `pip install -r requirements-branding.txt` command, and `--write` generates into a scratch folder and replaces the committed files only after every generator succeeds
