---
symptom: "`verify-base-contract.sh` reports `contract-items-missing items=... update-tool ...` on a NixOS image that has `bootc` ([#5242](https://github.com/tuna-os/tunaOS/issues/5242))"
area: "boot"
legacy_row: 174
---

# `verify-base-contract.sh` reports `contract-items-missing items=... update-tool ...` on a …

**Symptom:** `verify-base-contract.sh` reports `contract-items-missing items=... update-tool ...` on a NixOS image that has `bootc` ([#5242](https://github.com/tuna-os/tunaOS/issues/5242))

**Measured cause:** `_contract_first` and `_contract_all` only tested the FHS paths (`/usr/bin/bootc`). On NixOS the composefs `/usr` holds only what bootc needs; binaries and units are under `/run/current-system/sw`. Reproduced with `TUNAOS_CONTRACT_ROOT` set to a root holding only `/run/current-system/sw/bin/bootc`: old script lists `update-tool` missing.

**Fix:** `_contract_resolve` also tries the system profile for `/usr/bin`, `/usr/sbin`, `/usr/libexec` and `/usr/lib/systemd/system` candidates; the FHS path wins when both exist. Test: `tests/bats/test_base_contract_nonfhs.bats`. The e2e runtime checks and the NixOS CI regression stay open on #5242.
