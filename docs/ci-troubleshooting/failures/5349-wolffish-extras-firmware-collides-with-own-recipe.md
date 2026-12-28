---
symptom: "/usr/lib/firmware holds no amdgpu or iwlwifi files"
area: "build"
---

# #5349: wolffish firmware comes from the tunaOS recipe, not Chainguard `extras`

## Symptom

- A wolffish system has the kernel drivers for its Wi-Fi or GPU, and
  /usr/lib/firmware holds no amdgpu or iwlwifi files. The kernel recipe
  (tunaos-packages#1125) ships no firmware.
- A change that adds a second `linux-firmware*` install to
  `Containerfile.wolfi`, from Chainguard's `extras` repository, fails
  `tests/regressions/test_issue_6314_wolffish_takes_linux_firmware_from_the_tunaos_repository.py`
  (`assert not <re.Match ... match='linux-firmware-a'>`).

## Cause

The first answer to #5349 (PR #6321) installed nine `linux-firmware*` splits
from `https://packages.cgr.dev/extras` after the base stage. While that PR was
open, #6314 landed the own recipe
(`wolfi/recipes/linux-firmware.yaml` in tuna-os/tunaos-packages). The base
stage now installs one `linux-firmware` package from the digest-pinned
`wolfi-packages` repository and checks its layout at build time. Both installs
together would put two packagings of the same files into the image.

## Fix

Keep the base stage's own-repository install as the only firmware source. Do
not add an `extras` repository, key or `linux-firmware-*` split. The build
checks `/usr/lib/firmware` (zstd files, uncompressed `amd-ucode` microcode),
and the regression test above fails when an `extras` source comes back.

## Not covered

The firmware is proven only by the image build checks. Wolffish on physical
hardware is unproven.
