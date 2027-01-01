---
symptom: "TUNAOS_BRANDING_FAIL ... failed=fastfetch"
area: "build"
---

# Sibling images fail branding with `failed=fastfetch` (#6216)

**Symptom.** A sibling image (seen in the Plain E2E of tuna-os/ohio, run
51727971338) prints
`TUNAOS_BRANDING_FAIL ... failed=fastfetch`, although
fastfetch shows the sibling name, the project and the base.

**Cause.** `render-sibling-branding.py` writes `part of <project>` in the
`system` module and the base in a `built on` module. `check_fastfetch` in
`verify-sibling-branding.sh` still required the one string
`part of <project>, built on <base>`. The test stubs typed that old line by
hand, so they stayed green.

**Fix.** The check reads the `system` and `built on` lines separately. The
tests use `tests/fixtures/fastfetch-stub.py`, which prints what the rendered
`config.jsonc` says. A sibling gets the fix by moving its `branding/tunaos.pin`.
