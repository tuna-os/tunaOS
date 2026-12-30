---
symptom: "Every Icefish desktop would print `TUNAOS_DESKTOP_CONTRACT_FAIL reason=rpak_not_found` and `rpak_contract_missing` from `verify-desktop-experience --runtime`; CI stays green because `icefish/tests/install-boot.nix` only reports the result (review of [#6198](https://github.com/tuna-os/tunaOS/pull/6198), found by reading the Nix module)"
area: "boot"
legacy_row: 266
---

# Every Icefish desktop would print `TUNAOS_DESKTOP_CONTRACT_FAIL reason=rpak_not_found` …

**Symptom:** Every Icefish desktop would print `TUNAOS_DESKTOP_CONTRACT_FAIL reason=rpak_not_found` and `rpak_contract_missing` from `verify-desktop-experience --runtime`; CI stays green because `icefish/tests/install-boot.nix` only reports the result (review of [#6198](https://github.com/tuna-os/tunaOS/pull/6198), found by reading the Nix module)

**Measured cause:** Icefish runs the shared checker from the current tree but packages neither rpak nor its stamp, so a check added for the Containerfile bases could never pass there

**Fix:** `check_rpak_runtime` reports rpak as unsupported when os-release has `ID=nixos`. Test: `tests/regressions/test_issue_4115_icefish_has_no_rpak.py`. When you add a runtime check, decide what it does on Icefish
