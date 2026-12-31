---
symptom: "Gate log `==> branding: status=fail failed=desktop.pantheon,...` (with `BRANDING_GATE=block`: `ERROR: runtime branding contract did not pass`), and `tunaos-branding-contract.service` is failed on the booted image"
area: "desktop"
---

# Gate log `==> branding: status=fail failed=desktop.pantheon,...` (with …

**Symptom:** Gate log `==> branding: status=fail failed=desktop.pantheon,...` (with `BRANDING_GATE=block`: `ERROR: runtime branding contract did not pass`), and `tunaos-branding-contract.service` is failed on the booted image

**Measured cause:** `verify-branding --runtime` found upstream branding on the running system. Each failed id names one surface; its `detail` in `verify-out/branding-report.json` (or the `TUNAOS_BRANDING_REPORT` line in `serial.log`) carries the value it read. Measured on gurnard:pantheon 263de4c818f4: `desktop.pantheon` reads `picture-uri='file:///usr/share/backgrounds/elementaryos-default'`, because elementary-default-settings' `[org.gnome.desktop.background:Pantheon]` section beats `zzzz-tunaos.gschema.override` under `XDG_CURRENT_DESKTOP=Pantheon`, and `/usr/share/backgrounds/elementaryos-default`, the greeter's no-account fallback, does not exist.

**Fix:** Fix the surface in the script that writes it (docs/BRANDING.md, "The running system", maps each id). Do not put `-` back on the unit's `ExecStart` or widen the denylist exception; a check that cannot fail cannot report a leak. Reproduce without a VM: `podman run --rm -v $PWD:/ctx:ro,z -e TUNAOS_BUILD_CONTEXT=/ctx --entrypoint bash <image> -c '/ctx/build_scripts/install-branding-contract.sh && /usr/libexec/tunaos/verify-branding --runtime'` (boot.bls, boot.efi and hostname need a booted system).
