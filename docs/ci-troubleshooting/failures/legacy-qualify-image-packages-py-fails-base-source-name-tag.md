---
symptom: "`qualify-image-packages.py` fails `base source <name>:<tag>@sha256:…: command failed (1)` on every route"
area: "build"
---

# `qualify-image-packages.py` fails `base source <name>:<tag>@sha256:…: command failed (1)` …

**Symptom:** `qualify-image-packages.py` fails `base source <name>:<tag>@sha256:…: command failed (1)` on every route

**Measured cause:** `skopeo inspect docker://name:tag@digest` exits 1 with `Docker references with both a tag and digest are currently not supported`. Five of the six `tunaos.toml` base images are pinned that way, and the harness fixtures used a fake `skopeo` that accepted it.

**Fix:** `verify_base_source` inspects `name@digest`. The build and `image-info.json` keep the full `name:tag@digest` string.
