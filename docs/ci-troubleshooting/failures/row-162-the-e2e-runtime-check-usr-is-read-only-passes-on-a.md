---
symptom: "The e2e runtime check \"/usr is read-only\" passes on a NixOS image whether or not `/usr` is writable ([#5242](https://github.com/tuna-os/tunaOS/issues/5242))"
area: "general"
legacy_row: 162
---

# The e2e runtime check "/usr is read-only" passes on a NixOS image whether or not `/usr` …

**Symptom:** The e2e runtime check "/usr is read-only" passes on a NixOS image whether or not `/usr` is writable ([#5242](https://github.com/tuna-os/tunaOS/issues/5242))

**Measured cause:** The check ran `test ! -w /usr/bin`. A NixOS composefs image holds only `usr/lib/…` under `/usr`, so `/usr/bin` does not exist and `test ! -w` on a missing path is always true: the assertion could not fail. `verify-base-contract.sh --runtime` already resolves through `bootc`/`systemctl` and needed no change.

**Fix:** The check now probes `/usr`, which every base has. `tests/bats/test_e2e_runtime_usr_readonly_nonfhs.bats` runs the shipped line and fails if the probed path is not `/usr`. The build-time contract in `verify-base-contract.sh` still lists FHS paths; a NixOS path table and the NixOS CI run of the suite stay open on #5242.
