---
symptom: "A PR that edits Containerfile.debian, build_scripts/lib/packages.sh or install-desktop.sh conflicts in config/package-observations/flounder-target-amd64.json"
area: "build"
---

# A PR that edits a pinned build script conflicts in the flounder target observation

**Symptom:** A PR that edits Containerfile.debian, build_scripts/lib/packages.sh or install-desktop.sh conflicts in config/package-observations/flounder-target-amd64.json (#5968 measured it in 5 of 26 conflicting PRs).

**Measured cause:** The file records the SHA-256 and size of nine build files (`configuration_files`), two extracts, and an `observed_at` time. `tunaos.toml` pins the SHA-256 of the file itself as `target_observation_sha256`. Any PR that changes one of those inputs must refresh the file, so the JSON and one line of `tunaos.toml` change together. 29 of 907 commits since 2026-12-08 changed the JSON. The refresh, `scripts/refresh-package-observation.py --write`, runs offline and prints which inputs changed, so the reviewer reads the diff.

**Fix:** Not generated on `main`. The `tunaos.toml` pin is how a PR proves that someone read the changed inputs, and a file written after the merge would remove that review. After a conflict, merge `main`, then run `python3 scripts/refresh-package-observation.py --write` and commit both files. Open question for a follow-up: keep `observed_at` unchanged when no input changed, so that a refresh that finds no change writes no bytes.
