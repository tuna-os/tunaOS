---
symptom: "built initramfs canonical asset mismatch: usr/share/plymouth/themes/tropical-fish/tropical-fish.plymouth"
area: "installer"
---

# The splash row fails on a system installed from the medium

**Symptom:** In `image-installer.yml` run 52775386550 (`yellowfin:gnome`), the
visual receipt's `splash` assertion was `failed` on the CD-ROM and USB lanes:

```text
built initramfs canonical asset mismatch: usr/share/plymouth/themes/tropical-fish/tropical-fish.plymouth
```

The frames of the same restart showed the canonical fish.

**Cause:** the image has two valid forms of this file. Read from the published
`yellowfin:gnome` `v2` image (built 2026-12-19):

| Where | sha256 (first 16) | `Name=` |
|---|---|---|
| repo source | `23fceb1a059e91c9` | `@TUNAOS_PROJECT_NAME@ Tropical Fish` |
| initramfs of the image | `23fceb1a059e91c9` | `@TUNAOS_PROJECT_NAME@ Tropical Fish` |
| `/usr/share/plymouth/themes/` of the image | `8eb299042f126e9a` | `TunaOS Tropical Fish` |

`26-packages-post.sh` runs dracut before `90-image-info.sh` fills the token.
`installer-medium/Containerfile.live` runs dracut again on the finished root, and
the installed system boots that initramfs, which then holds the filled file. The
check accepted only the source bytes. The receipt did not record the guest's
digest, so the form in the guest is inferred from these two build steps.

**Fix:** `splash_consumer` in `scripts/install-checkpoints.py` accepts the source
bytes or the source with `[project].name` filled in, and nothing else. A mismatch
now names the digest that it found. Test:
`test_the_splash_config_in_the_initramfs_is_the_source_or_its_rendering`.
