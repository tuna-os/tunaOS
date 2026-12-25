# Hardware support

System requirements and per-platform hardware status. For which *image* fits
your hardware (HWE kernels, NVIDIA, ARM), see the
[User Guide](USER-GUIDE.md) and the tag reference in
[IMAGE-TAGS.md](IMAGE-TAGS.md).

## System requirements

| Component | Minimum | Recommended |
|-----------|---------|-------------|
| **CPU** | x86_64, ARM64 | x86_64, ARM64 |
| **RAM** | 4 GB | 8 GB+ |
| **Storage** | 20 GB | 50 GB+ |

## ARM laptop status

| Hardware | Status | Docs |
|----------|--------|------|
| ThinkPad X13s Gen 1 (Snapdragon 8cx Gen 3 / SC8280XP) | Preview, unverified on hardware. `bonito:gnome-x13s` is an overlay on `bonito:gnome`; CI rebuilds it after each `bonito:gnome` promotion and checks its payload inventory. No boot, install or upgrade on an X13s yet | [X13s support](X13S-SUPPORT.md), [User Guide](USER-GUIDE.md#thinkpad-x13s-preview-unverified-on-hardware) |
| Snapdragon X Elite laptops | Not supported; X13s results do not apply to these systems | — |
| Apple Silicon (M1, M2) | In progress via [Asahi Linux](https://asahilinux.org/) — see note below | [bootc-installer-asahi](https://github.com/tuna-os/bootc-installer-asahi) |
| Apple Silicon (M3 and newer) | Not supported. Asahi has no released GPU driver for these Macs; [ADR 0020](adr/0020-apple-silicon-kernel-and-mesa-stack.md) covers the options | — |

> **Apple Silicon status.** [ROADMAP.md](../ROADMAP.md) is the canonical source.
> It lists Apple Silicon support as 🟡 **in progress**
> ([#781](https://github.com/tuna-os/tunaOS/issues/781)), so this row says the
> same thing instead of a flat "Supported". Today the `-asahi` images build and
> CI gates them (Bonito & Grouper, 36/36 verified,
> [#776](https://github.com/tuna-os/tunaOS/issues/776)), and the installer track
> has D0–D2 and D4 done. Not yet in place: the macOS installer app (D3), any tagged
> release of `bootc-installer-asahi`, and any validation on real Apple hardware.
> That repo's deepest test is qemu + U-Boot, which it describes as "the deepest
> fidelity achievable without Apple hardware". You install by hand on
> the Asahi installer path, and if you have M1/M2 hardware to test on, #781 is the
> place to help.
>
> Images with the Aurora Silicon stack
> ([ADR 0020](adr/0020-apple-silicon-kernel-and-mesa-stack.md)) are not
> published. Their `boot.bin` update after `bootc upgrade` is tested on scratch
> disk layouts, and once in an x86_64 VM. It is **unproven** on a Mac.

### First boot on an Apple Silicon Mac: checklist

No tunaOS image has a recorded boot on a Mac. If you try one, check these and
report each as works, fails or not tried. Keep macOS installed, and back it up
first.

- Record the Mac's model and board name, the image reference and digest
  (`bootc status`), and the kernel (`uname -r`).
- The Mac reaches the desktop with no typed boot options, and does so again
  after a restart. You can still start macOS.
- `systemctl --failed` lists nothing.
- The internal display runs at its own resolution, and brightness changes.
- Keyboard and trackpad work.
- Wi-Fi joins a network. Bluetooth pairs a device.
- Speakers, headphone jack and microphone work. Start at low volume, and stop
  if the speakers distort.
- The camera shows a picture.
- Closing the lid suspends, and opening it resumes with Wi-Fi and sound.
- The battery level is shown and it charges.
- A USB device works on each port. An external display shows a picture.
- After `bootc upgrade` and a restart the Mac still boots. `bootc rollback`
  also boots.

For what Aurora has tested on your model, see the
[Aurora hardware validation board](https://github.com/aurora-silicon/hardware-validation).
Its results are for Aurora's own images, not for tunaOS.

> Bonito's `-asahi` images (`gnome`, `cosmic`, `kde`, `niri`, `xfce`) use the
> [Aurora Silicon](https://github.com/aurora-silicon) stack on Fedora 45 instead
> of Asahi's packages. The 36/36 result above is from an Asahi image and does not
> cover them. All five are unproven on hardware, and their `boot.bin` does not
> follow `bootc upgrade`
> ([ADR 0020](adr/0020-apple-silicon-kernel-and-mesa-stack.md)). The `-asahi`
> images of Grouper and Stingray (`gnome`, `kde`, `xfce`) use Aurora's Ubuntu
> 26.04 packages. None of them is proven on hardware either.

## Supported hardware (Intel Macs with the Apple T2 chip)

| Hardware | Status | Image |
|----------|--------|-------|
| Intel Mac with the Apple T2 security chip (2018-2020 MacBook Pro, MacBook Air, iMac, Mac mini) | Builds and boots; **not yet validated on real T2 hardware** | `bonito:gnome-t2` (x86_64) |

The T2 overlay swaps Fedora's kernel for the [T2 Linux](https://wiki.t2linux.org/)
project's COPR build, which carries the bridge, keyboard, trackpad and audio
patches those machines need. The profile is data (`[hardware.t2]` in `tunaos.toml`).
`build_scripts/overlay/hardware-profile.sh` applies it and checks the result: a kernel
not installed from that COPR fails the build, and no such image ships.

What that status means, precisely. The flavor builds, passes the desktop
contract, boots in the CI gate and publishes, first measured in run
[34768771243](https://github.com/tuna-os/tunaOS/actions/runs/34768771243) on
2026-09-13. Nobody has run it on a T2 Mac. The gate boots the image under
QEMU, which exercises the kernel and the desktop, and says nothing at all
about Apple's bridge hardware.

**Wi-Fi and Bluetooth need firmware this image cannot carry.** Apple does not
let anyone redistribute the Broadcom firmware, so it is absent on purpose.
The installer extracts it from the machine's own macOS partition and transfers
it during installation. An image booted without that step has no Wi-Fi. The
overlay ships `iwd` and points NetworkManager at it. That is the backend recommended by
the T2 Linux project for these chips.

If you have a T2 Mac to test on, that is the missing evidence.
