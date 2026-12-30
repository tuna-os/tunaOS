---
symptom: "The installer publish step pushes the image, then fails with `unsupported image-specific operation on artifact with type \"application/vnd.tunaos.installer.config.v1+json\"` before it signs (brussels:xfce publish run 47712464094)."
area: "installer"
---

# The installer publish step pushes the image, then fails with …

**Symptom:** The installer publish step pushes the image, then fails with `unsupported image-specific operation on artifact with type "application/vnd.tunaos.installer.config.v1+json"` before it signs (brussels:xfce publish run 47712464094).

**Measured cause:** The installer image is an OCI artifact with its own config media type. `skopeo inspect --format '{{.Digest}}'` reads an image config, so skopeo refuses it. The push itself succeeds.

**Fix:** The push writes its own digest with `skopeo copy --digestfile`, and the step compares that with the built manifest ([#5551](https://github.com/tuna-os/tunaOS/pull/5551)). `tests/test_installer_publish_reads_the_pushed_digest.py` holds it. Query an artifact digest with `skopeo inspect --raw` or a digest file, never with `--format`.
