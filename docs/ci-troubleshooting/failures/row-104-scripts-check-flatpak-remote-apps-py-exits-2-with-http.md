---
symptom: "`scripts/check-flatpak-remote-apps.py` exits 2 with `HTTP Error 403: Forbidden` while reading `https://tunaos.org/flatpak/index/static`; `curl` of the same URL answers 200"
area: "general"
legacy_row: 104
---

# `scripts/check-flatpak-remote-apps.py` exits 2 with `HTTP Error 403: Forbidden` while …

**Symptom:** `scripts/check-flatpak-remote-apps.py` exits 2 with `HTTP Error 403: Forbidden` while reading `https://tunaos.org/flatpak/index/static`; `curl` of the same URL answers 200

**Measured cause:** The CDN in front of tunaos.org refuses the default `Python-urllib` user agent

**Fix:** The script sends its own `User-Agent`. If it recurs, `curl -sI` the URL with that agent and compare the status
