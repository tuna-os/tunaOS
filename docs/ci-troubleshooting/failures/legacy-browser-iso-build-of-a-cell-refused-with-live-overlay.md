---
symptom: "Browser ISO build of a cell refused with `live overlay base digest mismatch: overlay built against sha256:…, selected base is sha256:…` shortly after that cell's nightly build"
area: "installer"
---

# Browser ISO build of a cell refused with …

**Symptom:** Browser ISO build of a cell refused with `live overlay base digest mismatch: overlay built against sha256:…, selected base is sha256:…` shortly after that cell's nightly build

**Measured cause:** `live-overlay.yml` ran only weekly or by hand, and Promote moves the bare tag every build. skipjack:gnome was promoted within two hours of a manual overlay publish, so the overlay's `org.tunaos.live-overlay.base-digest` named the previous base and tacklebox (fail-closed since #425) refused it.

**Fix:** Promote's `Live overlay` job dispatches `live-overlay.yml` for its cell with the index digest it wrote. If the tag has moved past that index, the overlay run notes it and builds from the current base; `publish-compatible-index` binds only bases the tag still names. If the dispatch step reports `live-overlay.yml is disabled_manually`, the variant run can still stay green. GitHub workflow state controls activation, not a YAML switch. Keep it disabled until strict frontend proof is reviewed. Enabling dispatch does not prove frontend adoption; check the actual installed identity as described below.
