---
symptom: "`config-packages.py plan htop` fails with `KeyError: 'declaration_sha256'` (#3805)"
area: "build"
---

# `config-packages.py plan htop` fails with `KeyError: 'declaration_sha256'` (#3805)

**Symptom:** `config-packages.py plan htop` fails with `KeyError: 'declaration_sha256'` (#3805)

**Measured cause:** A live plan on 2026-10-28 fetched signed APT indexes, then failed as it copied evidence. The planner required fields for a build source on base sources too. The native collector supplies these fields only for build sources.

**Fix:** Copy common evidence for every source. Require declaration and remote-keyring hashes only for a build source. Tests must use the native collector's result shape.
