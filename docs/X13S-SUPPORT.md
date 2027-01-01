# ThinkPad X13s support

**Status:** preview; nobody has booted, installed, upgraded or rolled back
`bonito:gnome-x13s` on a ThinkPad X13s. The image is a thin overlay on
`bonito:gnome`. CI makes a new overlay after each promotion of
`bonito:gnome` and records the parent digest in an image label. The build
fails if its inventory gate finds a `MISSING` item. That gate proves the
payload is in the image. It does not prove that the laptop boots.

To try it, read
[ThinkPad X13s (preview, unverified on hardware)](USER-GUIDE.md#thinkpad-x13s-preview-unverified-on-hardware)
in the User Guide.

This page is for the X13s Gen 1 from Lenovo (`lenovo,thinkpad-x13s`).
It uses the Qualcomm SC8280XP / Snapdragon 8cx Gen 3 SoC. This page excludes
laptops with Snapdragon X Elite and all other Windows-on-ARM laptops.

Issues: [qualification epic #3368](https://github.com/tuna-os/tunaOS/issues/3368)
and [W1 #3377](https://github.com/tuna-os/tunaOS/issues/3377).

## How CI builds the image

- `Containerfile.overlay` starts from
  `ghcr.io/tuna-os/bonito:gnome@<index digest>`. It runs
  `build_scripts/overlay/hardware-profile.sh`, which applies
  `[hardware.x13s]` from `tunaos.toml`. The image has no other changes.
- Two labels record the parent:
  `org.tunaos.hardware-overlay.base-digest` holds the index digest of the
  `bonito:gnome` image, and `org.tunaos.hardware-overlay.base-image` holds
  its name.
- After the Promote workflow promotes `bonito:gnome`, it starts
  `build-bonito.yml` with `flavor=gnome-x13s`. The nightly and `all`
  matrices do not build hardware flavors.
- The flavor sets `build_iso = true`. CI makes an experimental X13s live ISO
  with `tacklebox build --x13s-live` (`scripts/lib/hardware-live.sh`). A
  promotion build makes it only on the weekly build day of Bonito. A manual
  `flavor=gnome-x13s` dispatch builds every artifact that the flavor enables.
  The ISO boot gate in QEMU stops at the ADSP barrier. It is not a test on
  the laptop.

Users make the ISO with the browser builder or TunaOS Media Writer. CI does not
publish a prebuilt ISO. The live overlay of this flavor carries the installer.
`download.tunaos.org` no longer has the old X13s ISOs.

Read the parent digest of the published image:

```bash
skopeo inspect --override-arch arm64 docker://ghcr.io/tuna-os/bonito:gnome-x13s \
  | jq '.Labels["org.tunaos.hardware-overlay.base-digest"]'
```

The inventory gate checks the firmware files, kernel modules, kernel
configuration, initramfs drivers, devicetree and kernel arguments. The report
goes to `/usr/share/tunaos/hardware-x13s.txt` and to the build log.

### Inventory fix: `pcie_qcom`

Build Bonito run
[42266581085](https://github.com/tuna-os/tunaOS/actions/runs/42266581085)
failed on `MISSING pcie_qcom`. `CONFIG_PCIE_QCOM` is a `bool` option, so
Fedora builds it into the kernel. It never appears in `modules.builtin`. The
fix removes `pcie_qcom` from `require.modules`. `CONFIG_PCIE_QCOM` stays in
`require.kconfig`, so the gate still checks the driver.

## Work packages

| Package | State | Evidence or blocker |
|---|---|---|
| W1 image profile | Source complete; CI-verified without hardware | `[hardware.x13s]` and `hardware-profile.sh`; #3377; the inventory gate runs in each build |
| W2 early-boot payload | Source complete; CI-verified without hardware | Firmware, dracut configuration, initramfs drivers and DTB are in the inventory gate. No proof that the drivers work on the laptop |
| W3 kernel arguments and DTBs | Source complete; CI-verified without hardware | The gate checks `kargs.d` and the `devicetree` file in the image. First install and later deployments need W5 and W7 |
| W4 live artifact | CI-built; not booted on hardware | Tacklebox has `OrchestrateX13sLive` (tuna-os/tacklebox#449, #497). The `gnome-x13s` flavor builds an experimental live ISO with `tacklebox build --x13s-live`. A cold boot of the media needs the laptop |
| W5 plain and LUKS install | Not started; needs hardware | Needs W4 media, an external SSD and the LUKS prompt on the laptop |
| W6 hardware qualification | Hardware only | Display, input, Wi-Fi, Bluetooth, audio, battery, suspend, Secure Boot, EL2 DTB |
| W7 update and rollback on the device | Hardware only | Kernel-changing `bootc upgrade`, reboot, rollback, reboot |
| W8 guidance | Partly complete | This page, [HARDWARE.md](HARDWARE.md) and the User Guide section. Claims on tunaos.org wait for W4–W7 results |

## W1 image profile

`bonito:gnome-x13s` is an ARM64-only stage-3 child of `bonito:gnome`. The
profile is data: `[hardware.x13s]` in `tunaos.toml`, applied by the generic
`build_scripts/overlay/hardware-profile.sh` through `Containerfile.overlay`.
It keeps the distribution's stock kernel and creates no QCOW2. The overlay
rejects non-ARM64 builds and package managers the profile does not list, then
writes its inventory to `/usr/share/tunaos/hardware-x13s.txt` and the
image-build log.

The inventory records:

- the kernel version and Fedora kernel packages;
- the SC8280XP-relevant kernel configuration and a missing-symbol count;
- representative early-boot, display, input, remoteproc, network and audio
  modules;
- every X13s DTB in the kernel payload;
- the board firmware list, including compressed Fedora filenames and explicit
  missing entries.

## W2 bootable payload

Two flavors carry the profile. Only `bonito:gnome-x13s` builds today; the
`marlin:gnome-x13s` build stays off. `bonito:gnome-x13s` uses ostree and
GRUB. `marlin:gnome-x13s` uses composefs and systemd-boot, the layout for a
laptop that shares its ESP with postmarketOS
([bootc-migrate#461](https://github.com/tuna-os/bootc-migrate/issues/461)).
Each item copies what postmarketOS boots this laptop with:

| Item | bonito (Fedora) | marlin (Arch Linux ARM) |
|---|---|---|
| GPU firmware (`qcom/a660_*`), DSP, audio topology and battery firmware (`qcom/sc8280xp/LENOVO/21BX/`) | `qcom-firmware` | `linux-firmware-qcom` |
| Device tree | `/usr/lib/modules/$kver/devicetree`. ostree writes a `devicetree` line into each boot entry. | The kernel is wrapped in systemd-stub with the DTB in a `.dtbauto` section. The stub selects it by hardware ID. bootc's composefs entries have no `devicetree` line. |
| `arm64.nopauth clk_ignore_unused pd_ignore_unused systemd.tpm2_wait=0` | `/usr/lib/bootc/kargs.d/10-x13s.toml` | same |
| Display, keyboard, NVMe and USB drivers before the root unlocks | `/usr/lib/dracut/dracut.conf.d/90-x13s.conf`, from the postmarketOS `modules-initfs` list, plus the dracut `crypt` module | same |

The same dracut file leaves out drivers for GPUs that this laptop does not
have, and their firmware. The overlay takes the marlin DTB from the installed
`linux-aarch64` package version and stops if the repository has a different
version. It rebuilds the initramfs and writes the inventory. The build fails
if the inventory has a `MISSING` line.

Some options are optional, and the report shows them as `OPTIONAL-MISSING`.
Arch Linux ARM's `linux-aarch64` 7.2.11 does not have these three:
`CONFIG_I2C_HID_OF_ELAN` (the touchscreen on touchscreen models),
`CONFIG_REGULATOR_QCOM_PM8008` (the camera) and `CONFIG_SQUASHFS_ZSTD` (live
ISO only). The keyboard and touchpad use `CONFIG_I2C_HID_OF`, which is present.

## Requirements found on a real laptop

These come from a live boot of an Ohio (`tuna-os/ohio`) X13s ISO on one
laptop on 2026-12-30. No TunaOS image was booted there.

The same laptop then ran Ohio from its internal disk (results in
[#3368](https://github.com/tuna-os/tunaOS/issues/3368)). The fixes below come from
there. They are in the source of this image. None is proven on a TunaOS image.

| Requirement | What `bonito:gnome-x13s` does |
|---|---|
| Do not wait for a TPM. An encrypted Ohio disk ended in emergency mode | `systemd.tpm2_wait=0` in the kernel arguments |
| Sleep and wake. The laptop reset until the internal disk kept its link | `90-x13s-nvme-wakeup.rules`. Fedora's 7.3.10 source also has the kernel fix (`keepalive` on CN1 and PCI0 in `interconnect/qcom/sc8280xp.c`), so the rule may be unnecessary. It can cost battery in sleep. Remove it only after a sleep test without it |
| Start the DSPs for sound, battery status and USB-C, and do it before a USB root disk is mounted | `early_drivers` and `firmware` in `[hardware.x13s.initramfs]`. See [the failure entry](ci-troubleshooting/failures/3368-x13s-dsp-firmware-not-in-initramfs.md) |
| Keep apps away from the hardware video encoder, which resets the laptop | `72-x13s-video-encoder.rules`. Decoding stays on |
| Set a Bluetooth address; the chip has none | `x13s-bt-address.service` makes one from the machine ID. `/etc/x13s/bt-address.conf` overrides it |
| Keep one Wi-Fi address; the card has none | `90-x13s-wifi.conf` uses one address for each network |
| Camera | Off: `x13s-camera.conf` blocks `qcom_camss` (see below) |

**The camera is off on purpose.** On kernel 7.3.11 the first picture reset the
laptop until two fixes were added. They were sent to the kernel lists on
2026-12-29. Ohio's arm64 kernel carries them. Fedora's 7.3.10 and 7.3.11 sources do
not: the `camss` node in `sc8280xp.dtsi` has no `required-opps`. Remove the file
when the kernel in the image has both fixes. The picture path then uses udmabuf:
`CONFIG_UDMABUF` is in `require.kconfig`, and systemd's `70-uaccess.rules` grants
`/dev/udmabuf` to the logged-in user.

To test the image on a laptop, follow [X13S-TEST-PLAN.md](X13S-TEST-PLAN.md).

## Stock Fedora payload measured before admission

The following records an inspection made before admission using the ARM64
parent image. This is not evidence from a completed `bonito:gnome-x13s` build.
The source profile resolved on 2026-10-17 to:

```text
ghcr.io/tuna-os/bonito:gnome (linux/arm64)
sha256:ed8e5af1a2e1352d3612741c848f1aea856875ec01658745f03c3735432a1abd

quay.io/fedora/fedora-bootc:44 (linux/arm64)
sha256:5d8c73520a3fa7753b5ad8958ad4d553283ba7e5902d054cc4e88078e0522d08
```

The inspected parent payload used Fedora kernel `7.2.11-200.fc44.aarch64` and
contained both X13s DTBs:

```text
/usr/lib/modules/7.2.11-200.fc44.aarch64/dtb/qcom/sc8280xp-lenovo-thinkpad-x13s.dtb
/usr/lib/modules/7.2.11-200.fc44.aarch64/dtb/qcom/sc8280xp-lenovo-thinkpad-x13s-el2.dtb
```

The configuration symbols then listed in `[hardware.x13s.require]` were all enabled as built-ins
or modules, including `CONFIG_PCIE_QCOM`, `CONFIG_DRM_MSM`,
`CONFIG_QCOM_Q6V5_PAS`, `CONFIG_ATH11K_PCI`, `CONFIG_SND_SOC_SC8280XP` and
`CONFIG_SQUASHFS_ZSTD`. Representative module objects for MSM display, NVMe,
I2C-HID, WCN6855 Wi-Fi, PMIC GLINK, battery management, Qualcomm remoteproc and
SC8280XP audio are present. The result gives no reason to replace the Fedora
kernel.

Fedora's parent payload supplies the WCN6855 Wi-Fi files and the compressed QCA
files for board Bluetooth. It did not contain the X13s
`qcom/sc8280xp/LENOVO/21BX/` DSP/topology directory or `qcom/a660_*` GPU
firmware. The profile adds `qcom-firmware` for these files. The inventory
gate fails the build if one of them is absent.

Each `bonito:gnome-x13s` build writes the full report into the image and the
build log. Use the published image for current data. The measurement above
is a dated record from before the first build.

## DTB boot-path decision for W4

W4 will retain Fedora's shim and GRUB path and use Fedora 44's
`kernel-dtb-loader` vmlinuz. Its systemd-stub selects a kernel-embedded DTB by
CHID while GRUB continues to supply the initramfs and command line. This keeps
the selected DTB version-matched to its kernel and avoids a standalone
`DTBLOADERAA64.EFI` with a fixed ESP DTB.

Tacklebox must stage the `kernel-dtb-loader` vmlinuz from the same kernel build
that supplies the image modules and must preserve the ARM64 `BOOTAA64.EFI`
chain. Generic ARM64 QEMU can prove that this image still boots. It cannot
prove that SC8280XP selects the DTB. It also cannot prove support for X13s.

Primary design evidence:

- [Fedora 44 automatic DTB selection](https://fedoraproject.org/wiki/Changes/Automatic_DTB_selection_for_aarch64_EFI_systems)
- [X13s notes from Fedora](https://fedoraproject.org/wiki/Thinkpad_X13s)
- [upstream X13s status and required boot arguments](https://github.com/jhovold/linux/wiki/X13s)
- [postmarketOS early-module inventory](https://gitlab.postmarketos.org/postmarketOS/pmaports/-/blob/main/device/community/device-lenovo-21bx/modules-initfs)
- [postmarketOS firmware inventory](https://gitlab.postmarketos.org/postmarketOS/pmaports/-/blob/main/device/community/device-lenovo-21bx/firmware.files)

## W3: boot arguments and DTBs across the lifecycle

The mechanism is generic: any profile with `kargs` or a `devicetree` gets it.

| Stage | Kernel arguments | DTB |
|---|---|---|
| Live ISO | Tacklebox reads each live image's `kargs.d` by bootc's rules and puts them before the recipe's own `kargs` (tuna-os/tacklebox#428), so each entry of a group ISO gets its own image's arguments. | marlin: in the kernel's `.dtbauto`, which tacklebox copies. bonito: tacklebox copies `/usr/lib/modules/<kver>/devicetree` into the live and ESP entries (tuna-os/tacklebox#428). |
| Install | `bootc install` adds `kargs.d`; fisherman runs `bootc install` and only appends its own arguments. | bonito: ostree copies `devicetree` into the deployment's `/boot` and writes the `devicetree` line. marlin: bootc copies the wrapped kernel. |
| Upgrade | bootc applies the difference between the old and new image's `kargs.d`. | Each image build places the DTB for its own kernel. A kernel that a derived image installs gets its DTB from `/usr/lib/kernel/install.d/04-tunaos-devicetree.install` (dnf) or the `95-tunaos-devicetree-*.hook` pacman hooks. Both run `/usr/libexec/tunaos/hardware-devicetree`. |
| Rollback | The old entry keeps its own options line. | The old entry keeps its own `devicetree` (ostree) or wrapped kernel (composefs). |

The DTB carrier follows the installer's backend decision. A bootupd GRUB
payload means ostree and the `devicetree` file, even with composefs enabled.
The GRUB `devicetree` command works only with Secure Boot off.
`efi=noruntime` is not in the profile. Upstream documents it as a conditional
firmware workaround, so a machine that needs it adds it locally, and bootc keeps
local arguments across upgrades.

## Try it on an X13s that runs postmarketOS

Do not use bootc-migrate on this laptop yet. It does not recognise an apk
system or a LUKS root. Its in-place mode empties `/boot`, which on
postmarketOS is the ESP with the kernel, the DTB and the boot entry. It has
no undo for package systems yet. Use these stages instead. Each stage keeps
postmarketOS bootable.

1. **Back up.** Copy these to an external disk: an image of the ESP and the
   LUKS header (`cryptsetup luksHeaderBackup`). Also copy the partition table
   (`sfdisk -d`), the output of `efibootmgr -v` and your home directory.
2. **Boot from USB.** On the X13s, write the image to a USB disk with
   `bootc install to-disk`. Give the USB device, never the NVMe disk. Start
   the laptop from the F12 boot menu. Check the display, keyboard, touchpad,
   Wi-Fi, Bluetooth, audio, battery and suspend. To go back, remove the disk.
3. **Install next to postmarketOS.** Boot from the USB disk. Shrink the
   postmarketOS file system, its LUKS mapping and its partition. In the free
   space, make a new ESP, an ext4 `/boot` and a LUKS root for TunaOS. Install
   with `bootc install to-filesystem` and `--karg rd.luks.uuid=<new LUKS UUID>`.
   Then add a firmware boot entry for the new ESP. The postmarketOS ESP and
   its systemd-boot entry do not change.
4. **Go back or commit.** To go back, put postmarketOS first in the boot order.
   Delete the TunaOS partitions and its boot entry. Then grow the postmarketOS
   partition, LUKS mapping and file system again. To commit, copy your data
   and remove the postmarketOS partitions.

## Safety boundary

This repository does not write to real hardware, boot it, or change its
partitions or firmware. The procedure above is for the owner of the laptop.
TunaOS makes no Secure Boot, modem, camera, audio, suspend or installer claim
until physical results exist.
