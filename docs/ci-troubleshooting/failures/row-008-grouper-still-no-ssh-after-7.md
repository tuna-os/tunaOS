---
symptom: "grouper: still no SSH after #7"
area: "general"
legacy_row: 8
---

# grouper: still no SSH after #7

**Symptom:** grouper: still no SSH after #7

**Root cause:** `Containerfile.ubuntu` never declared `ARG ENABLE_SSHD` — podman silently drops undeclared build-args, so it never reached `40-services.sh`'s apt branch

**Fix:** Added the same `ARG`/`ENV ENABLE_SSHD` pair its sibling Containerfiles (debian, el10, arch, overlay) already have
