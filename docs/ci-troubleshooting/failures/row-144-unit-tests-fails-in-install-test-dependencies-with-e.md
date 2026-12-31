---
symptom: "`Unit Tests` fails in `Install test dependencies` with `E: Failed to fetch mirror+file:/etc/apt/apt-mirrors.txt/pool/main/libs/libsndfile/libsndfile1_1.2.2-4ubuntu0.26.04.1_amd64v3.deb  404  Not Found` and exit code 100. Two runs on different PRs failed the same way (48555709219, 48582198256)"
area: "build"
legacy_row: 144
---

# `Unit Tests` fails in `Install test dependencies` with …

**Symptom:** `Unit Tests` fails in `Install test dependencies` with `E: Failed to fetch mirror+file:/etc/apt/apt-mirrors.txt/pool/main/libs/libsndfile/libsndfile1_1.2.2-4ubuntu0.26.04.1_amd64v3.deb  404  Not Found` and exit code 100. Two runs on different PRs failed the same way (48555709219, 48582198256)

**Measured cause:** The step ran `apt-get install` with the package lists from the runner image. The archive had replaced that libsndfile1 version, so the lists named a file that no longer exists.

**Fix:** The step runs `sudo apt-get update` before the install.
