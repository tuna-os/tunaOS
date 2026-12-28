---
symptom: "Thirteen bats tests fail on a developer workstation and pass in CI — the whole `OS detection` / `detected_os` / `print_debug_info` / `warn_on_fail` cluster in `test_lib.bats`, reporting e.g. `ALMALINUX: true` for a **fedora** `BASE_IMAGE`"
area: "build"
legacy_row: 37
---

# Thirteen bats tests fail on a developer workstation and pass in CI — the whole …

**Symptom:** Thirteen bats tests fail on a developer workstation and pass in CI — the whole `OS detection` / `detected_os` / `print_debug_info` / `warn_on_fail` cluster in `test_lib.bats`, reporting e.g. `ALMALINUX: true` for a **fedora** `BASE_IMAGE`

**Root cause:** Two faults, and the suite was not hermetic. (1) `test_lib.bats`'s `setup()` stubbed `jq` to print `almalinuxorg/almalinux-bootc` **unconditionally** — meant for one image-info.json test, but applied to every test in the file. (2) `lib.sh` read that answer straight into `BASE_IMAGE`. On any **ublue-derived workstation** `/usr/share/ublue-os/image-info.json` exists, so `lib.sh` consulted it, the stub answered "almalinux" regardless of the file, and each test's own `BASE_IMAGE` was overridden. In CI the file is absent, `jq` is never called, and everything passed — so the failures looked like developer-environment noise and were dismissed as such (by me, repeatedly, as "pre-existing on main")

**Fix:** Both fixed. The jq shim now delegates to the real `jq` — the one test that needed a canned answer writes a real JSON with a `base-image` key and never needed one — and `setup()` defaults `_IMAGE_INFO` to a path that does not exist, so host state cannot leak in. **And a genuine library bug behind it:** `lib.sh` assigned the lookup straight into `BASE_IMAGE`, so an `image-info.json` that exists but carries **no** `base-image` key set it to the empty string, destroying a caller-provided value — `// empty` returns "" and the fallback below then cannot tell "nobody told us" from "we just threw it away". Our own `90-image-info.sh` writes the key, but it runs late, so any stage sourcing `lib.sh` on a base that already ships a partial file loses what the Containerfile passed in. Now read into a scratch var and applied only when non-empty, with a regression test confirmed to fail without the fix. **Lesson:** a test that fails only on developer machines is not automatically environment noise — here it was the suite reading the developer's own OS, and a real library defect underneath
