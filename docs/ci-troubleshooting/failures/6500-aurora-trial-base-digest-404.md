---
symptom: "aurora on Fedora 45 (arm64)"
area: "build"
---

# Aurora trial fails on every PR: `aurora on Fedora 45 (arm64)` stops in the base pull

**Symptom:** `aurora on Fedora 45 (arm64)` and `bonito:gnome-asahi, aurora on Fedora 45 (arm64)` are red on PRs that change none of their files, and stay red after a re-run. The job stops in `Build the local image` with exit code 125.

**Measured cause:** `build_scripts/asahi/Containerfile.aurora-trial` pinned `quay.io/fedora/fedora-bootc:45` by digest, and Quay deleted the manifest (2026-12-30):

```
GET /v2/fedora/fedora-bootc/manifests/sha256:84d3b4c6…  -> 404
GET /v2/fedora/fedora-bootc/manifests/45                -> sha256:a606338c…
```

A new digest is not a fix: the one before this lasted about a day. `tunaos.toml` uses tags for `fedora-bootc:44` and `:rawhide` for the same reason.

**Fix:** the trial image reads the `:45` tag. A `renovate.json` rule sets `pinDigests: false` for it, or `config:best-practices` pins it again. `tests/regressions/test_issue_6500_aurora_trial_base_is_a_tag.py` holds both.
