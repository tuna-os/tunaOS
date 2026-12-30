---
symptom: "yellowfin-xfce on the GPU runner now selects the live row and starts the install, then both legs freeze at 64% with `Installing bootloader via bootupd` as the last log line for over an hour (iso-builder run 43597245663; the 1800 s deadline of run 43581611367 ended at the same line)"
area: "installer"
legacy_row: 84
---

# yellowfin-xfce on the GPU runner now selects the live row and starts the install, then …

**Symptom:** yellowfin-xfce on the GPU runner now selects the live row and starts the install, then both legs freeze at 64% with `Installing bootloader via bootupd` as the last log line for over an hour (iso-builder run 43597245663; the 1800 s deadline of run 43581611367 ended at the same line)

**Root cause:** Measured: the layers wrote (`OS deployed, installing bootloader`), the guest is idle and the installer shows no error. [INFERENCE] bootupd or a child of it waits; no other desktop has reached this step on the GPU runner, so a runner-specific guest cause is open. The cause is not measured

**Fix:** The live report prints the install process tree, each bootupd/efibootmgr process's wchan and kernel stack, the bootc and EFI journal lines and efivarfs at 900 s, 1500 s and 2400 s of uptime. The next GPU run names the waiter
