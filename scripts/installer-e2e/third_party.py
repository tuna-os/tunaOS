#!/usr/bin/env python3
"""Boot the hybrid medium through third-party tools (tunaOS#5908).

Four lanes, one after the other. Each makes a virtual disk, boots it in QEMU
(OVMF) as a USB disk, and passes only when the installer page shows and every
PARTUUID of the medium resolves in the live session:

    ventoy-iso    Ventoy on the disk, the ISO copied onto it, normal (ISO) mode
    ventoy-grub2  the same disk layout, Ventoy's GRUB2 mode
    bmaptool      `bmaptool copy` writes the ISO to the disk
    caligula      `caligula burn` writes the ISO to the disk

The two writer lanes first require that `sfdisk --json` still finds a GPT with
an ESP on the written disk. A failed lane never stops the next one.

A lane in KNOWN_FAILURES boots and fails for a recorded reason. Only that
signature is tolerated, and it is reported as `known-failure`, never as a
pass. A pass of such a lane fails the run, so the entry does not outlive it.

Usage:
    third_party.py --medium OUT.ISO --work DIR [--lane NAME] [--dry-run]
    third_party.py --medium OUT.ISO --work DIR --lane NAME --make-disk FILE

Run as a normal user with passwordless sudo: losetup, mount and the writers
need root, QEMU does not. --dry-run prints the lanes and touches nothing.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import shlex
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

import ocr_fallback
import run_e2e
from driver import DriverError

LANES = ("ventoy-iso", "ventoy-grub2", "bmaptool", "caligula")
ESP_TYPE = "C12A7328-F81F-11D2-BA4B-00A0C93EC93B"
# A version and the sha256 of its release asset change together.
VENTOY_VERSION = "1.1.19"
VENTOY_SHA256 = "7eaa775fc5ecaef75ee81b5f0e98c976560db8e1d4032190ea8d70144da1e4a9"
VENTOY_URL = (
    f"https://github.com/ventoy/Ventoy/releases/download/v{VENTOY_VERSION}/ventoy-{VENTOY_VERSION}-linux.tar.gz"
)
CALIGULA_VERSION = "0.5.0"
CALIGULA_SHA256 = "470da9381d2ac44bbd54485ac8c8afcc23fd2aecbce98cd1aba815d1ef5ed3ed"
CALIGULA_URL = f"https://github.com/ifd3f/caligula/releases/download/v{CALIGULA_VERSION}/caligula-x86_64-linux"
# Room on the virtual disk beyond the ISO, as a real stick has: Ventoy's own
# 32 MB partition and the exFAT tables, or free space after a raw write.
DISK_SPARE = 1 << 30
# Text of gnome-setup's language page. Its "Welcome" title changes language
# every 8 s; the search placeholder stays. No leading S: OCR reads it with the
# cursor as "fearch".
PAGE_TEXT = ("earch languages", "welcome")

# A lane that boots and fails for a recorded reason, with no small fix. Empty
# now. An entry is lane: {"where", "text", "reason"}: `where` is what holds the
# signature ("screen", the picture of the stopped boot, or "serial", the serial
# log). All of `text` must be there; white space is ignored, because tesseract
# splits words.
KNOWN_FAILURES: dict = {}


def table_problem(sfdisk_json):
    """Why `sfdisk --json` output is no GPT with an ESP; None when it is one."""
    try:
        table = json.loads(sfdisk_json)["partitiontable"]
    except (json.JSONDecodeError, KeyError, TypeError):
        return "sfdisk found no partition table"
    if table.get("label") != "gpt":
        return f"the partition table is {table.get('label')!r}, not gpt"
    if not any(p.get("type", "").upper() == ESP_TYPE for p in table.get("partitions", [])):
        return "the GPT has no EFI System partition"
    return None


def partuuids(sfdisk_json):
    """The PARTUUIDs of a table, as /dev/disk/by-partuuid names them."""
    return [p["uuid"].lower() for p in json.loads(sfdisk_json)["partitiontable"]["partitions"]]


def partuuid_probe(uuids, by_partuuid="/dev/disk/by-partuuid"):
    """A shell line that prints each of `uuids` that does not resolve."""
    if not uuids:
        raise ValueError("no PARTUUID to look for: the probe would always pass")
    names = " ".join(shlex.quote(u) for u in uuids)
    return f"for u in {names}; do [ -e {shlex.quote(by_partuuid)}/$u ] || echo $u; done"


def ventoy_image_name(lane):
    """The file name on the Ventoy disk. `_vtgrub2` selects GRUB2 mode."""
    return {"ventoy-iso": "tunaos.iso", "ventoy-grub2": "tunaos_vtgrub2.iso"}[lane]


def ventoy_config(image):
    """ventoy.json that boots `image` with no key press."""
    return {
        "control": [
            {"VTOY_DEFAULT_IMAGE": f"/{image}"},
            {"VTOY_MENU_TIMEOUT": "3"},
            {"VTOY_SECONDARY_BOOT_MENU": "0"},
        ]
    }


def writer_command(tool, medium, device, bmap, caligula):
    """The command line that writes `medium` to `device` with `tool`."""
    if tool == "bmaptool":
        return ["bmaptool", "copy", "--bmap", str(bmap), str(medium), str(device)]
    if tool == "caligula":
        return [
            str(caligula), "burn", str(medium), "-o", str(device),
            "--hash", "skip", "--compression", "none",
            "--interactive", "never", "--force", "--root", "never",
        ]
    raise ValueError(f"no writer {tool!r}")


def fetch(url, sha256, dest):
    """Download `url` to `dest`; remove it and stop on a checksum mismatch."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(url, timeout=300) as response, dest.open("wb") as out:
        shutil.copyfileobj(response, out)
    with dest.open("rb") as data:
        got = hashlib.file_digest(data, "sha256").hexdigest()
    if got != sha256:
        dest.unlink()
        raise RuntimeError(f"{url}: sha256 is {got}, pinned {sha256}")
    return dest


def medium_table(medium):
    return subprocess.run(
        ["sfdisk", "--json", str(medium)], capture_output=True, text=True, check=False
    ).stdout


def sudo(*command, **kwargs):
    kwargs.setdefault("timeout", 1800)
    check = kwargs.pop("check", True)
    return subprocess.run(["sudo", *map(str, command)], text=True, check=check, **kwargs)


@contextlib.contextmanager
def loop_device(disk):
    device = sudo("losetup", "--find", "--show", "--partscan", disk, capture_output=True).stdout.strip()
    try:
        yield device
    finally:
        sudo("sync")
        sudo("losetup", "--detach", device, check=False)


def make_ventoy_disk(opts, lane, device):
    """Install Ventoy on `device` and copy the ISO onto its data partition."""
    work = Path(opts.work)
    release = work / f"ventoy-{VENTOY_VERSION}"
    if not release.is_dir():
        archive = fetch(VENTOY_URL, VENTOY_SHA256, work / "ventoy.tar.gz")
        with tarfile.open(archive) as tar:
            tar.extractall(work, filter="data")
    # Ventoy2Disk.sh makes no file system when the partition node is away for a
    # moment ("/dev/loop2p1 NOT exist"), and still exits 0 (run 53086464831). -i
    # refuses a disk that has Ventoy; -I does not.
    for action in ("-i", "-I", "-I"):
        # The installer asks twice before it erases the disk.
        sudo("sh", "Ventoy2Disk.sh", action, device, cwd=release, input="y\ny\n")
        sudo("udevadm", "settle")
        kind = sudo("blkid", "-p", "-s", "TYPE", "-o", "value", f"{device}p1", capture_output=True, check=False).stdout
        if kind.strip() == "exfat":
            break
    else:
        raise DriverError(f"Ventoy2Disk.sh made no exFAT file system on {device}p1")
    mount = work / "ventoy-mnt"
    mount.mkdir(exist_ok=True)
    sudo("mount", f"{device}p1", mount)
    try:
        image = ventoy_image_name(lane)
        sudo("cp", opts.medium, mount / image)
        sudo("mkdir", "-p", mount / "ventoy")
        sudo(
            "tee", mount / "ventoy/ventoy.json",
            input=json.dumps(ventoy_config(image)), stdout=subprocess.DEVNULL,
        )
    finally:
        sudo("umount", mount)


def make_written_disk(opts, lane, device):
    """Write the ISO with a CLI writer; the GPT and the ESP must survive."""
    work = Path(opts.work)
    bmap, caligula = work / "medium.bmap", work / "caligula"
    if lane == "bmaptool":
        make_bmap = Path(__file__).resolve().parents[2] / "installer-medium/publish/make-bmap.sh"
        subprocess.run(["bash", str(make_bmap), str(opts.medium), str(bmap)], check=True, timeout=1800)
    else:
        fetch(CALIGULA_URL, CALIGULA_SHA256, caligula).chmod(0o755)
    sudo(*writer_command(lane, opts.medium, device, bmap, caligula))
    sudo("sync")
    sudo("partprobe", device, check=False)
    problem = table_problem(sudo("sfdisk", "--json", device, capture_output=True, check=False).stdout)
    if problem:
        raise DriverError(f"after the write: {problem}")


def installer_page(png):
    """True when OCR reads the installer's first page off the screenshot."""
    text = ocr_fallback.ocr_text(png)
    return any(word in text for word in PAGE_TEXT)


def known_failure(lane, picture, serial):
    """The reason when this stopped boot is the lane's known failure, else None."""
    known = KNOWN_FAILURES.get(lane)
    if not known:
        return None
    if known["where"] == "screen":
        seen = ocr_fallback.ocr_text(picture) if picture is not None else ""
    else:
        seen = serial.read_text(errors="replace") if serial.is_file() else ""
    seen = "".join(seen.split()).lower()
    if all("".join(part.split()).lower() in seen for part in known["text"]):
        return known["reason"]
    return None


def check_guest(ssh_run, port, key, uuids, shot, blank, page, stamp_timeout, pause=10):
    """The verdict of one booted live session: installer page and PARTUUIDs."""
    deadline = time.monotonic() + stamp_timeout
    while True:
        rc, _ = ssh_run(port, key, run_e2e.STAMP_LOOKUP, timeout=60)
        if rc == 0 or time.monotonic() > deadline:
            break
        time.sleep(pause)
    picture = shot()
    if rc != 0:
        return {"status": "fail", "error": "no installer page: no readiness stamp"}
    # A frontend can write its stamp before its window shows. A desktop alone
    # is not enough: the bmaptool picture of run 51691625326 had no window.
    for _ in range(12):
        desktop = picture is not None and not blank(picture)
        if desktop and page(picture):
            break
        time.sleep(pause)
        picture = shot()
    else:
        missing = "no installer window" if desktop else "the screen shows no desktop"
        return {"status": "fail", "error": f"readiness stamp, but {missing}"}
    rc, out = ssh_run(port, key, partuuid_probe(uuids), timeout=60)
    if rc != 0 or out.strip():
        return {"status": "fail", "error": f"PARTUUID does not resolve: {out.split() or f'ssh exit {rc}'}"}
    return {"status": "pass", "partuuids": uuids}


def boot_disk(opts, lane, disk, uuids):
    """Boot `disk` as a USB disk and check the live session."""
    work = Path(opts.work)
    shots = work / "screenshots"
    shots.mkdir(exist_ok=True)
    target = work / f"target-{lane}.qcow2"
    subprocess.run(["qemu-img", "create", "-f", "qcow2", str(target), "64G"], check=True)
    code, variables = run_e2e.OVMF_FILES[False]
    vars_copy = work / f"ovmf-vars-{lane}.fd"
    shutil.copyfile(variables, vars_copy)
    command = run_e2e.build_qemu_cmd(
        disk, target, work, opts.ssh_port, "usb", code,
        kvm=opts.kvm,
        ovmf_vars=vars_copy,
        serial=f"serial-{lane}.log",
        extra=run_e2e.ssh_access_args(Path(f"{opts.ssh_key}.pub").read_text()),
    )
    vm = subprocess.Popen(command)

    def shot(name="installer-page"):
        ppm = shots / f"{lane}-{name}.ppm"
        try:
            run_e2e.Qmp(work / "qmp.sock").screendump(ppm)
        except (DriverError, OSError) as exc:
            print(f"screenshot {name}: {exc}", file=sys.stderr)
            return None
        return run_e2e.to_png(ppm, ppm.with_suffix(".png"))

    # The Ventoy menu and a boot that stops are visible on the screen only.
    seen = {"at": time.monotonic(), "n": 0}

    def progress():
        if time.monotonic() - seen["at"] >= 30:
            seen["at"], seen["n"] = time.monotonic(), seen["n"] + 1
            shot(f"boot-{seen['n']:02d}")

    try:
        try:
            run_e2e.wait_ssh(opts.ssh_port, opts.ssh_key, vm=vm, progress=progress)
        except DriverError as exc:
            picture = shot("boot-failed")
            # A QEMU that has exited is a fault of the run, not of the medium.
            reason = None
            if vm.poll() is None:
                reason = known_failure(lane, picture, work / f"serial-{lane}.log")
            if reason is None:
                raise
            return {"status": "known-failure", "reason": reason, "error": str(exc)}
        return check_guest(
            run_e2e.ssh_run, opts.ssh_port, opts.ssh_key, uuids, shot, run_e2e.blank, installer_page, opts.stamp_timeout
        )
    except subprocess.TimeoutExpired:
        shot("boot-failed")
        raise
    finally:
        run_e2e.stop(vm)
        target.unlink(missing_ok=True)


def make_disk(opts, lane, disk):
    """Make the virtual disk of LANE in the file DISK."""
    with Path(disk).open("wb") as out:
        out.truncate(Path(opts.medium).stat().st_size + DISK_SPARE)
    with loop_device(disk) as device:
        make = make_ventoy_disk if lane.startswith("ventoy-") else make_written_disk
        make(opts, lane, device)


def run_lane(opts, lane, uuids):
    disk = Path(opts.work) / f"disk-{lane}.raw"
    try:
        make_disk(opts, lane, disk)
        return boot_disk(opts, lane, disk, uuids)
    finally:
        # One disk at a time: each is as large as the medium.
        disk.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--medium", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--lane", action="append", choices=LANES, help="default: every lane")
    parser.add_argument("--ssh-port", type=int, default=2222)
    parser.add_argument("--ssh-key", default="id_ed25519")
    parser.add_argument("--stamp-timeout", type=int, default=run_e2e.STAMP_TIMEOUT)
    parser.add_argument("--no-kvm", dest="kvm", action="store_false", help="force TCG emulation")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--make-disk", metavar="FILE",
        help="only make the disk of the one --lane in FILE and boot nothing (run_e2e.py --medium FILE --boot usb)",
    )
    opts = parser.parse_args(argv)
    lanes = opts.lane or list(LANES)
    if opts.make_disk and len(lanes) != 1:
        parser.error("--make-disk needs exactly one --lane")
    if opts.dry_run:
        for lane in lanes:
            print(f"lane {lane}: {opts.medium} -> virtual USB disk; check installer page and PARTUUIDs")
        return 0
    table = medium_table(opts.medium)
    problem = table_problem(table)
    if problem:
        print(f"the medium itself: {problem}", file=sys.stderr)
        return 1
    if opts.make_disk:
        Path(opts.work).mkdir(parents=True, exist_ok=True)
        make_disk(opts, lanes[0], opts.make_disk)
        return 0
    evidence = Path(opts.work) / "evidence"
    evidence.mkdir(parents=True, exist_ok=True)
    results = {"ventoy": VENTOY_VERSION, "caligula": CALIGULA_VERSION, "lanes": {}}
    for lane in lanes:
        try:
            record = run_lane(opts, lane, partuuids(table))
        except (DriverError, RuntimeError, OSError, subprocess.SubprocessError, tarfile.TarError) as exc:
            record = {"status": "fail", "error": str(exc)}
        if record["status"] == "pass" and lane in KNOWN_FAILURES:
            record = {**record, "status": "fail", "error": "unexpected pass: remove the lane from KNOWN_FAILURES"}
        results["lanes"][lane] = record
        note = " ".join(filter(None, (record.get("reason"), record.get("error"))))
        print(f"{lane}: {record['status']} {note}".rstrip(), flush=True)
        # Written after each lane, so a cancelled job keeps what it has.
        (evidence / "third-party.json").write_text(json.dumps(results, indent=2))
    return 0 if all(r["status"] in ("pass", "known-failure") for r in results["lanes"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
