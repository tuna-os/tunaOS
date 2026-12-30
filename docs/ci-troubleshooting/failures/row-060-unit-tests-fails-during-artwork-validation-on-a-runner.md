---
symptom: "`Unit Tests` fails during artwork validation on a runner reporting `Landlock ABI 10 or later is required to deny all network access; found ABI 7`, followed by `Process completed with exit code 128`"
area: "workflow"
legacy_row: 60
---

# `Unit Tests` fails during artwork validation on a runner reporting …

**Symptom:** `Unit Tests` fails during artwork validation on a runner reporting `Landlock ABI 10 or later is required to deny all network access; found ABI 7`, followed by `Process completed with exit code 128`

**Root cause:** `scripts/branding/make-lettermarks.py` fetched the pinned Baloo 2 font from `raw.githubusercontent.com` on a cache miss; network-restricted runners cannot make that first-run request

**Fix:** Vendor the exact pinned font under `scripts/branding/assets/`, keep its OFL license beside it, and verify its SHA-256 before rendering
