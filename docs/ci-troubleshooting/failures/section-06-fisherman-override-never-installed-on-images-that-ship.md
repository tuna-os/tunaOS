---
symptom: "`FISHERMAN_OVERRIDE` never installed on images that ship no fisherman (2026-08-07)"
area: "installer"
---

# 6. `FISHERMAN_OVERRIDE` never installed on images that ship no fisherman (2026-08-07)
**Affected:** all three `guppy` cells (Gentoo). Measured on `guppy:xfce`,
run 31131624108.

**Symptom:**

```
ERROR: fisherman not found on live image (VARIANT=guppy FLAVOR=xfce)
ERROR: and TBOX_E2E_IMAGE is unset, so the generic bootc path cannot name
       an image ref
exit code 3
```

**The misleading part.** The run spans 23:34 to 01:44, which reads exactly
like a 65-minute Gentoo build plus the 3600s `TUNAOS_E2E_INSTALL_TIMEOUT`. It
is not: the LUKS step ran for **55 seconds**. Everything before it was the
build. Check the step's own start/end times before concluding a timeout.

**Root cause.** `run_install()` in `scripts/iso-e2e.sh` had two statements
~260 lines apart: a hard `return 3` if `/usr/local/bin/fisherman` is absent,
and — far below it — the `scp` + `install` that puts `FISHERMAN_OVERRIDE`
at exactly that path. The check ran first, so an image shipping no fisherman
died without ever installing the binary the workflow had just built for it,
with "Build fisherman in a golang container" green immediately above.

**Fix.** Install the override before the check. That is also what the flag
means: *use this fisherman*, not *use this fisherman provided the image
already had one*. The error path now also distinguishes "the override path
does not exist on the runner" from "the file exists, so the scp/install
failed".

**What the reorder took with it.** The generic (non-tunaOS) bootc path keyed
off that same check — *no fisherman on the image* **and** `TBOX_E2E_IMAGE` set.
Once the override lands first, the first half is never true again, so a caller
naming a generic image would have taken the fisherman path and installed a
tunaOS ref resolved from `VARIANT`/`FLAVOR` instead. The image is therefore
probed **once, before** the override, and that probe is what the diversion
reads; the check after the override is only there to prove the override landed.

**Two more consequences of an image that ships nothing.** `install -D` cannot
create `/usr/local/bin` on the ostree layout: `-D` uses `mkdir -p`, `/usr/local`
is a symlink to a `../var/usrlocal` the image does not contain, and `mkdir -p`
refuses to create *through* a dangling symlink (`cannot create directory
'/usr/local': File exists` — the same failure `customize-live.sh` documents at
the symlink it makes at build time). Canonicalise with `readlink -m` first.

And the missing fisherman is itself a defect worth naming: the flatpak carrying
it carries the installer GUI, so that ISO has no installer a human could use —
`customize-live.sh` only downgrades the failed install to a warning because the
media is dev/E2E. The cell continues on the caller's binary and emits a
`::warning::` saying it did **not** cover that ISO's own installer.
