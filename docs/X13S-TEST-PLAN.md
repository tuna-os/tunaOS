# ThinkPad X13s test plan

These steps test `bonito:gnome-x13s` on a real ThinkPad X13s Gen 1 from an
external USB disk. They cover W5 (without encryption), W6 and W7 of
[#3368](https://github.com/tuna-os/tunaOS/issues/3368). Nobody has run them yet.
The tools were tested with simulated input only.

The internal disk is never written. To go back, remove the USB disk and restart.

## What you need

- The laptop, its charger, and Secure Boot turned off in the firmware setup.
- A USB disk of 32 GB or more that you can erase. Use a USB SSD, not a slow stick.
- An arm64 Linux system with `podman` to write the disk. The X13s itself is fine.
- About 20 GB free on that system. Save your work before you start.

Do not open the camera and do not run `modprobe qcom_camss`. With this kernel, the
first picture can reset the laptop.

## 1. Make the disk

Start with the older image of 26 December, so that step 4 tests a real update.
Find the name of the USB disk with `lsblk`, then run:

```bash
curl -fLO https://raw.githubusercontent.com/tuna-os/tunaOS/main/scripts/x13s-test-disk.sh
sudo bash x13s-test-disk.sh /dev/sdX ghcr.io/tuna-os/bonito:gnome-x13s-20261226
```

The script refuses a disk that is not USB or is in use, and asks before it erases.
Keep the digest that it prints.

## 2. First start

Restart, press F12 and choose the USB disk. Write down how long it takes to reach
the first screen. Make a user and connect to Wi-Fi.

Do not put this older image to sleep: it has no sleep fix.

## 3. Note the kernel

```bash
uname -r
sudo bootc status
```

## 4. Update

```bash
sudo bootc switch ghcr.io/tuna-os/bonito:gnome-x13s
sudo systemctl reboot
```

The laptop must start from the USB disk again, with a newer kernel. Then run the
report, which changes nothing and prints no address or serial number:

```bash
sudo /usr/libexec/tunaos/x13s-report | tee x13s-report.md
```

If the command does not exist, the published image is older than the change that
added it. Stop here and say so in the issue.

## 5. Checks by hand

Write pass, fail or not tested for each.

| Check | How |
|---|---|
| Screen and brightness | Move the brightness slider |
| Keyboard, touchpad, touchscreen | Type, click and scroll; touch only on models that have it |
| Wi-Fi | Turn it off and on; it connects again |
| Bluetooth | Pair headphones or a mouse, restart, connect again |
| Speakers | Start at a low volume and play a sound |
| Headphones and microphone | Play a sound, then record your voice |
| Battery | Remove the charger and connect it; the icon follows |
| USB-C | Use both ports, and turn the plug over |
| External screen | Connect one over USB-C |
| Sleep | Close the lid for one minute and open it. Do this three times |
| Sleep again | Sleep for ten minutes on battery; note the battery level before and after |

The system runs from a USB disk here, and sleep can disconnect it. So a failed
sleep test says less than a passed one.

After the sleep tests, run the report again. A reset during sleep is a result too:
write down when it happened.

## 6. Go back

```bash
sudo bootc rollback
sudo systemctl reboot
uname -r
```

The kernel must be the one from step 3. Check the screen, keyboard and Wi-Fi.

## 7. Report

Add a comment to [#3368](https://github.com/tuna-os/tunaOS/issues/3368) with the
digest, both kernel versions, both reports and the table from step 5.

## Not covered

- Installation with a passphrase. `bootc install to-disk` can only encrypt with a
  TPM, which Linux does not see on this laptop. This needs the installer.
- The camera, until the kernel has the two fixes.
- Secure Boot, the modem and the fingerprint reader.
