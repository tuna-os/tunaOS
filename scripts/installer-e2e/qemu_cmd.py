"""The QEMU command line of one installer e2e boot (split out of run_e2e.py).

Pure builders: no process is started and nothing is read except /dev/kvm.
run_e2e.py re-imports every name, so `run_e2e.build_qemu_cmd` and the other
names keep working.
"""

from __future__ import annotations

import os
from pathlib import Path

# The QMP socket of the screen recorder, next to the stage socket.
RECORD_QMP = "qmp-record.sock"


def build_netdev(ssh_port, offline=True):
    """SLIRP netdev value; restrict=on keeps the SSH forward, drops egress."""
    restrict = ",restrict=on" if offline else ""
    return f"user,id=net0{restrict},hostfwd=tcp:127.0.0.1:{ssh_port}-:22"


def kvm_args(kvm=True):
    """Hardware accel when /dev/kvm allows it, TCG fallback otherwise.

    kvm=False (--no-kvm) forces TCG even where /dev/kvm exists."""
    node = Path("/dev/kvm")
    # The CPU model matters: EL10 userspace needs x86-64-v3, and QEMU's
    # default model (qemu64) is x86-64-v1, so an EL10 cell cannot start init
    # on it. `host` passes the runner's CPU through; `max` is the TCG
    # equivalent.
    if kvm and node.exists() and os.access(node, os.R_OK | os.W_OK):
        return ["-accel", "kvm", "-cpu", "host"]
    return ["-accel", "tcg", "-cpu", "max"]


# The whole OVMF build (code and variables in one image) for GPU cells: under
# `-bios` its variables live in RAM, so an EFI variable write is no block
# write. With a pflash variable store, the install's bootloader step (EFI boot
# entries) is a synchronous block write in a vCPU thread, whose wait runs
# QEMU's main-loop work there too, virtio-gpu's virgl GL among it: QEMU then
# logs "eglMakeCurrent failed: EGL_BAD_ACCESS" and the guest's GL output
# stops (bonito:niri hosted runs 46172959439 and 46158455238: the first fault
# in the bootloader step, both lanes). Run 46180862395 with this image: no
# fault in either lane. The cost: the boot entry does not outlive the
# restart into the installed system, which boots by the removable path.
OVMF_RAM_VARS = "/usr/share/ovmf/OVMF.fd"

# The two halves of Ubuntu's ovmf package, by --secure-boot. `ms` is the
# variable store with the Microsoft keys enrolled and Secure Boot active;
# `secboot` is the build that stops when QEMU has no SMM (README.Debian of
# ovmf 2024.02-2ubuntu0.10, tunaOS#4955).
OVMF_FILES = {
    False: ("/usr/share/OVMF/OVMF_CODE_4M.fd", "/usr/share/OVMF/OVMF_VARS_4M.fd"),
    True: ("/usr/share/OVMF/OVMF_CODE_4M.secboot.fd", "/usr/share/OVMF/OVMF_VARS_4M.ms.fd"),
}

SECURE_BOOT_NEEDS_NO_VIRGL = (
    "--secure-boot does not work with --virgl: a virgl lane boots "
    f"-bios {OVMF_RAM_VARS}, which has no Secure Boot variable store"
)


def firmware_args(ovmf_code, ovmf_vars=None, virgl=False):
    """OVMF as two pflash drives: the code read-only, the variables writable.

    `-bios OVMF_CODE_4M.fd` does not start: the file is the code half of a
    split build ("qemu: could not load PC BIOS", run 45557106112). The
    variable store is a per-lane copy, so the boot entry that the install
    writes is still there after the reboot into the installed system.
    GPU cells (virgl) boot OVMF_RAM_VARS instead.
    """
    if virgl:
        return ["-bios", OVMF_RAM_VARS]
    out = ["-drive", f"if=pflash,format=raw,unit=0,readonly=on,file={ovmf_code}"]
    if ovmf_vars:
        out += ["-drive", f"if=pflash,format=raw,unit=1,file={ovmf_vars}"]
    return out


def build_qemu_cmd(
    medium,
    target_disk,
    work,
    ssh_port,
    boot,
    ovmf_code,
    offline=True,
    tpm_sock=None,
    virgl=False,
    kvm=True,
    extra=(),
    ovmf_vars=None,
    serial=None,
    record=False,
    disk_cache=None,
    secure_boot=False,
):
    """QEMU command booting the medium bytes as CD-ROM or as a USB disk."""
    if secure_boot and virgl:
        raise ValueError(SECURE_BOOT_NEEDS_NO_VIRGL)
    work = Path(work)
    target_device = "virtio-blk-pci,drive=target,serial=TARGET"
    if boot == "disk":
        # Stage 7 reboots this disk-only VM in place. The USB lane failed at
        # that reboot while CD-ROM passed with identical digests (run
        # 49576158474); make the installed disk first in QEMU's boot order
        # instead of relying on the lane-specific OVMF BootOrder.
        target_device += ",bootindex=0"
    cmd = [
        "qemu-system-x86_64",
        "-machine",
        # Only SMM may write the variable store, so the guest cannot turn
        # Secure Boot off behind the firmware's back.
        *(["q35,smm=on", "-global", "driver=cfi.pflash01,property=secure,value=on"] if secure_boot else ["q35"]),
        # cosmic-comp is killed for memory in 4 GiB (installer-smoke.yml, run
        # 31216208138); the live root is a tmpfs overlay on top of that.
        "-m",
        "8192",
        "-smp",
        "4",
        *kvm_args(kvm),
        *firmware_args(ovmf_code, ovmf_vars, virgl=virgl),
        # q35 has no USB controller of its own: without one QEMU stops with
        # "No 'usb-bus' bus found for device 'usb-tablet'".
        "-device",
        "qemu-xhci,id=xhci",
        "-device",
        "usb-tablet",
        "-netdev",
        build_netdev(ssh_port, offline),
        "-device",
        "virtio-net-pci,netdev=net0",
        "-drive",
        # --disk-cache=unsafe skips flushes: the disk is disposable.
        f"file={target_disk},format=qcow2,if=none,id=target" + (f",cache={disk_cache}" if disk_cache else ""),
        "-device",
        target_device,
        "-serial",
        f"file:{work}/{serial or f'serial-{boot}.log'}",
        "-qmp",
        f"unix:{work}/qmp.sock,server=on,wait=off",
    ]
    if record:
        # The recorder has a monitor of its own: QEMU serves one client per
        # QMP socket, and ten screendumps a second on the stage socket would
        # queue the stages' own commands behind them.
        cmd += ["-qmp", f"unix:{work}/{RECORD_QMP},server=on,wait=off"]
    if boot == "cdrom":
        cmd += ["-cdrom", str(medium)]
    elif boot == "usb":
        cmd += [
            "-drive",
            f"file={medium},format=raw,if=none,id=usb,readonly=on",
            "-device",
            "usb-storage,drive=usb,serial=MEDIUM,id=medium",
        ]
    elif boot != "disk":
        raise ValueError(f"boot must be cdrom, usb or disk, got {boot!r}")
    if tpm_sock:
        cmd += [
            "-chardev",
            f"socket,id=chrtpm,path={tpm_sock}",
            "-tpmdev",
            "emulator,id=tpm0,chardev=chrtpm",
            "-device",
            "tpm-crb,tpmdev=tpm0",
        ]
    if virgl:
        # QEMU 8.2 screendump has no console surface for a GL scanout ("no
        # surface", karnataka pod, medium run 45822993049). egl-headless still
        # copies each frame into that surface for the VNC server, so the
        # screenshots come from a VNC socket (Qmp.screendump).
        cmd += ["-display", "egl-headless,gl=on", "-device", "virtio-vga-gl"]
        cmd += ["-vnc", f"unix:{work}/vnc.sock"]
    else:
        cmd += ["-display", "none", "-vga", "virtio"]
    cmd.extend(extra)
    return cmd
