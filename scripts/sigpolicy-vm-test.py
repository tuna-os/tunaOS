#!/usr/bin/env python3
"""VM test of the device signature policy (#4695, SECURITY.md precondition 2).

A disposable VM, installed from a published variant image, gets
build_scripts/bootc/sigpolicy.sh with a throwaway key. `bootc upgrade` and
`bootc switch --enforce-container-sigpolicy` must accept a signed image and
refuse an unsigned one and one signed with another key.

The images are copies in a registry on this host (plain HTTP on port 80), each
with its own config label and so its own digest. The VM reaches it under the
real published name: /etc/hosts gives the address and registries.conf
allows HTTP. A registries.conf mirror would not do: containers/image reads
registries.d for the address it contacts, so the shipped entry would be unused.

sigpolicy-vm.yml runs this. --fixtures-only stops before the VM.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LABEL = "io.tunaos.sigpolicy-vm"
# The namespace that sigpolicy.sh writes scopes for.
NAMESPACE = "ghcr.io/tuna-os"
MANIFEST_TYPES = (
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
)
CASES = (
    "switch-accepts-signed",
    "upgrade-rejects-unsigned",
    "upgrade-rejects-wrong-key",
    "switch-rejects-unsigned",
    "switch-rejects-wrong-key",
    "upgrade-accepts-signed",
)
# The containers/image messages. A wrong key must not read as "no signature":
# that would mean the signature attachment was never fetched.
REJECTIONS = {
    "unsigned": r"A signature was required, but no signature exists",
    "wrongkey": r"cryptographic signature verification failed|invalid signature",
}


class CaseFailure(RuntimeError):
    pass


def check_rejection(kind: str, code: int, output: str, before: dict, after: dict) -> None:
    if code == 0:
        raise CaseFailure(f"bootc accepted the {kind} image")
    if not re.search(REJECTIONS[kind], output):
        raise CaseFailure(f"bootc failed, but not with the {kind} signature error:\n{output}")
    if before != after:
        raise CaseFailure(f"a refused image changed the deployments: {before} -> {after}")


def require_all_cases(results: dict[str, str]) -> None:
    missing = [case for case in CASES if results.get(case) != "passed"]
    if missing:
        raise CaseFailure(f"cases not passed: {', '.join(missing)}")


def pilot():
    """The installed-lifecycle pilot: its slot parser and its way to start sshd."""
    path = ROOT / "scripts/installed-lifecycle-pilot.py"
    spec = importlib.util.spec_from_file_location("installed_lifecycle_pilot", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class Registry:
    def __init__(self, address: str, repository: str):
        self.address, self.repository = address, repository
        self.base = f"http://{address}/v2/{repository}"

    def request(self, url: str, method: str = "GET", data: bytes | None = None, headers=None):
        request = urllib.request.Request(url, data=data, method=method, headers=headers or {})
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.headers, response.read()

    def manifest(self, tag: str) -> tuple[str, bytes]:
        headers, body = self.request(
            f"{self.base}/manifests/{tag}", headers={"Accept": ", ".join(MANIFEST_TYPES)}
        )
        return headers["Content-Type"], body

    def tag(self, tag: str, media_type: str, body: bytes) -> str:
        self.request(f"{self.base}/manifests/{tag}", "PUT", body, {"Content-Type": media_type})
        return "sha256:" + hashlib.sha256(body).hexdigest()

    def blob(self, body: bytes) -> str:
        digest = "sha256:" + hashlib.sha256(body).hexdigest()
        headers, _ = self.request(f"{self.base}/blobs/uploads/", "POST", b"")
        location = urllib.parse.urljoin(self.base, headers["Location"])
        separator = "&" if "?" in location else "?"
        self.request(
            f"{location}{separator}digest={digest}",
            "PUT",
            body,
            {"Content-Type": "application/octet-stream"},
        )
        return digest

    def variant(self, source_tag: str, name: str) -> tuple[str, bytes, str]:
        """Tag a copy of source_tag that differs only in one config label."""
        media_type, body = self.manifest(source_tag)
        manifest = json.loads(body)
        _, config_body = self.request(f"{self.base}/blobs/{manifest['config']['digest']}")
        config = json.loads(config_body)
        config.setdefault("config", {}).setdefault("Labels", {})
        config["config"]["Labels"][LABEL] = name
        config_body = json.dumps(config).encode()
        manifest["config"].update(digest=self.blob(config_body), size=len(config_body))
        body = json.dumps(manifest).encode()
        return media_type, body, self.tag(name, media_type, body)


def make_fixtures(registry: Registry, source_tag: str, work: Path, identity: str) -> dict:
    """Two images signed with the release key, one unsigned, one signed with another."""
    images = {
        name: registry.variant(source_tag, name) for name in ("t0", "t1", "unsigned", "wrongkey")
    }
    env = {**os.environ, "COSIGN_PASSWORD": ""}
    for key in ("release", "wrong"):
        subprocess.run(
            ["cosign", "generate-key-pair", "--output-key-prefix", str(work / key)],
            env=env,
            check=True,
        )
    # sign-key.sh itself, so the signature has the form a publish writes. The
    # copy has no keys/ directory: it would check the real public key.
    for relative in ("icefish/ci/sign-key.sh", ".github/scripts/cosign-retry.sh"):
        (work / "tree" / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / relative, work / "tree" / relative)
    for name, key in (("t0", "release"), ("t1", "release"), ("wrongkey", "wrong")):
        subprocess.run(
            [
                "bash",
                str(work / "tree/icefish/ci/sign-key.sh"),
                f"{registry.address}/{registry.repository}@{images[name][2]}",
                "--allow-http-registry",
                # A throwaway signature stays out of the public Rekor log.
                "--tlog-upload=false",
                f"--sign-container-identity={identity}",
            ],
            env={**env, "COSIGN_PRIVATE_KEY": (work / f"{key}.key").read_text()},
            check=True,
        )
    return images


class Guest:
    def __init__(self, key: Path, port: int, vm: subprocess.Popen | None = None):
        self.vm = vm
        self.argv = [
            "ssh",
            "-F",
            "/dev/null",
            "-i",
            str(key),
            "-p",
            str(port),
            "-o",
            "BatchMode=yes",
            "-o",
            "StrictHostKeyChecking=no",
            "-o",
            "UserKnownHostsFile=/dev/null",
            "-o",
            "ConnectTimeout=5",
            "root@127.0.0.1",
        ]

    def run(self, command: str, *, stdin: str = "", check: bool = True, timeout: int = 900):
        done = subprocess.run(
            [*self.argv, command],
            input=stdin,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if check and done.returncode:
            raise CaseFailure(
                f"guest command failed ({done.returncode}): {command}\n{done.stdout}{done.stderr}"
            )
        return done

    def wait(self, previous_boot: str = "", timeout: int = 1800) -> str:
        deadline = time.monotonic() + timeout
        last = "no answer"
        while time.monotonic() < deadline:
            if self.vm and self.vm.poll() is not None:
                raise CaseFailure(f"QEMU exited with {self.vm.poll()}; see serial.log")
            try:
                done = self.run("cat /proc/sys/kernel/random/boot_id", check=False, timeout=30)
                if done.returncode == 0 and done.stdout.strip() != previous_boot:
                    return done.stdout.strip()
                last = done.stderr.strip() or "still on the previous boot"
            except subprocess.TimeoutExpired:
                last = "ssh timed out"
            time.sleep(5)
        raise CaseFailure(f"the VM did not answer over SSH: {last}")


def start_vm(disk: Path, work: Path, port: int, serial: Path, kvm: bool) -> subprocess.Popen:
    module = pilot()

    def first(paths):
        return next(path for path in paths if Path(path).exists())

    backend = module.LocalQemuBackend
    overlay, variables = work / "overlay.qcow2", work / "vars.fd"
    subprocess.run(
        ["qemu-img", "create", "-q", "-f", "qcow2", "-F", "qcow2", "-b", str(disk), str(overlay)],
        check=True,
    )
    shutil.copy(first(backend.UEFI_VARS_CANDIDATES), variables)
    return subprocess.Popen(
        [
            first(backend.QEMU_CANDIDATES),
            "-machine",
            f"q35,accel={'kvm' if kvm else 'tcg'}",
            "-cpu",
            "host" if kvm else "max",
            "-m",
            "6144",
            "-smp",
            "4",
            "-drive",
            f"if=pflash,format=raw,readonly=on,file={first(backend.UEFI_CODE_CANDIDATES)}",
            "-drive",
            f"if=pflash,format=raw,file={variables}",
            "-drive",
            f"file={overlay},if=virtio,format=qcow2",
            "-netdev",
            f"user,id=net0,hostfwd=tcp:127.0.0.1:{port}-:22",
            "-device",
            "virtio-net-pci,netdev=net0",
            "-display",
            "none",
            "-monitor",
            "none",
            "-serial",
            f"file:{serial}",
            *module.start_sshd_args(),
        ],
        stdin=subprocess.DEVNULL,
    )


# 10.0.2.2 is this host, as QEMU user networking shows it to the guest.
SETUP = """set -euxo pipefail
echo '10.0.2.2 ghcr.io' >>/etc/hosts
printf '[[registry]]\\nlocation = "@NAMESPACE@"\\ninsecure = true\\n' \\
    >/etc/containers/registries.conf.d/999-sigpolicy-vm.conf
# An automatic update would stage an image between two assertions.
for unit in uupd.timer bootc-fetch-apply-updates.timer rpm-ostreed-automatic.timer; do
    systemctl mask --now "$unit"
done
cd /var/tmp/sigpolicy
TUNAOS_ENFORCE_SIGPOLICY=1 TUNAOS_SIGPOLICY_KEY=$PWD/release.pub \\
    TUNAOS_SIGPOLICY_REPOS=$PWD/published-repositories.tsv bash sigpolicy.sh
cat /etc/containers/policy.json /etc/containers/registries.d/tunaos-sigstore.yaml
"""


def run_cases(
    guest: Guest,
    registry: Registry,
    images: dict,
    work: Path,
    output: Path,
    results: dict,
    state: dict,
) -> None:
    """Run the cases in order. state["phase"] names what is running, for the report."""
    slot_digest = pilot().slot_digest
    name = f"ghcr.io/{registry.repository}"
    switch = f"bootc switch --enforce-container-sigpolicy {name}"

    def slots() -> dict:
        status = json.loads(guest.run("bootc status --format=json").stdout)["status"]
        # slot_digest gives bare hex; the registry digests carry the algorithm.
        digests = {slot: slot_digest(status.get(slot)) for slot in ("booted", "staged", "rollback")}
        return {slot: digest and f"sha256:{digest}" for slot, digest in digests.items()}

    def bootc(case: str, command: str):
        state["phase"] = case
        results[case] = "failed"  # until it passes
        done = guest.run(command, check=False)
        text = f"$ {command}\n{done.stdout}{done.stderr}exit {done.returncode}\n"
        (output / f"{case}.log").write_text(text)
        print(text, flush=True)
        return done.returncode, text

    def accepts(case: str, command: str, image: str) -> None:
        code, text = bootc(case, command)
        staged = slots()["staged"]
        if code or staged != images[image][2]:
            raise CaseFailure(
                f"{case}: signed image {images[image][2]} not staged (staged {staged})\n{text}"
            )
        results[case] = "passed"

    def refuses(case: str, command: str, kind: str) -> None:
        before = slots()
        code, text = bootc(case, command)
        check_rejection(kind, code, text, before, slots())
        results[case] = "passed"

    state["phase"] = "boot"
    first_boot = guest.wait()
    state["phase"] = "setup"
    guest.run("mkdir -p /var/tmp/sigpolicy")
    for source in (
        ROOT / "build_scripts/bootc/sigpolicy.sh",
        ROOT / "build_scripts/lib/published-repositories.tsv",
        work / "release.pub",
    ):
        guest.run(f"cat >/var/tmp/sigpolicy/{source.name}", stdin=source.read_text())
    setup = guest.run("bash -s", stdin=SETUP.replace("@NAMESPACE@", NAMESPACE), check=False)
    log = setup.stdout + setup.stderr
    (output / "setup.log").write_text(log)
    if setup.returncode:
        raise CaseFailure(f"setup in the VM failed ({setup.returncode}):\n{log}")

    registry.tag("track", *images["t0"][:2])
    accepts("switch-accepts-signed", f"{switch}:track", "t0")
    state["phase"] = "reboot into the signed image"
    guest.run("systemctl reboot", check=False)
    guest.wait(first_boot)
    if slots()["booted"] != images["t0"][2]:
        raise CaseFailure(f"the VM did not boot the signed image: {slots()}")

    # `bootc upgrade` follows :track, which now moves under the machine.
    for case, kind in (
        ("upgrade-rejects-unsigned", "unsigned"),
        ("upgrade-rejects-wrong-key", "wrongkey"),
    ):
        registry.tag("track", *images[kind][:2])
        refuses(case, "bootc upgrade", kind)
    for case, kind in (
        ("switch-rejects-unsigned", "unsigned"),
        ("switch-rejects-wrong-key", "wrongkey"),
    ):
        refuses(case, f"{switch}:{kind}", kind)
    registry.tag("track", *images["t1"][:2])
    accepts("upgrade-accepts-signed", "bootc upgrade", "t1")


def save_diagnostics(guest: Guest, output: Path) -> None:
    """What the guest says about a failure. Never replaces the failure itself."""
    for name, command in (
        ("guest-bootc-status.json", "bootc status --format=json"),
        ("guest-journal.log", "journalctl -b --no-pager"),
    ):
        try:
            done = guest.run(command, check=False, timeout=60)
            text = done.stdout + done.stderr
        except (OSError, subprocess.SubprocessError) as error:
            text = f"not collected: {error}\n"
        (output / name).write_text(text)


def report_failure(output: Path, phase: str, error: Exception) -> None:
    """Keep the reason in the artifact and in the check's annotation."""
    reason = f"{phase}: {str(error) or type(error).__name__}"
    trace = "".join(traceback.format_exception(error))
    (output / "failure.txt").write_text(f"{reason}\n\n{trace}")
    # An annotation is short. The first line says what failed, the end says why.
    if len(reason) > 3000:
        reason = f"{reason.splitlines()[0][:500]}\n...\n{reason[-2500:]}"
    escaped = reason.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    print(f"::error::{escaped}", flush=True)


def run(args: argparse.Namespace, results: dict, state: dict) -> None:
    registry = Registry(args.registry, args.repository)
    # The private keys stay here, outside the uploaded directory.
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as temporary:
        work = Path(temporary)
        images = make_fixtures(registry, args.source_tag, work, f"ghcr.io/{args.repository}")
        digests = {name: image[2] for name, image in images.items()}
        (args.output_dir / "images.json").write_text(json.dumps(digests, indent=2))
        if args.fixtures_only:
            shutil.copy(work / "release.pub", args.output_dir / "release.pub")
            return
        state["phase"] = "start the VM"
        vm = start_vm(
            args.disk.resolve(),
            work,
            args.ssh_port,
            args.output_dir.resolve() / "serial.log",
            not args.no_kvm,
        )
        try:
            guest = Guest(args.ssh_key.resolve(), args.ssh_port, vm)
            try:
                run_cases(guest, registry, images, work, args.output_dir, results, state)
                require_all_cases(results)
            except Exception:
                save_diagnostics(guest, args.output_dir)
                raise
        finally:
            vm.kill()
            vm.wait()
    print("all signature policy cases passed")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", default="127.0.0.1:80")
    parser.add_argument("--repository", default="tuna-os/yellowfin")
    parser.add_argument("--source-tag", default="published")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--disk", type=Path)
    parser.add_argument("--ssh-key", type=Path)
    parser.add_argument("--ssh-port", type=int, default=2222)
    parser.add_argument("--fixtures-only", action="store_true")
    parser.add_argument("--no-kvm", action="store_true", help="emulate the VM (slow)")
    args = parser.parse_args()
    if not args.fixtures_only and not (args.disk and args.ssh_key):
        parser.error("--disk and --ssh-key are required without --fixtures-only")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    results: dict[str, str] = {}
    state = {"phase": "fixtures"}
    try:
        run(args, results, state)
    except Exception as error:
        report_failure(args.output_dir, state["phase"], error)
        raise
    finally:
        report = {case: results.get(case, "not run") for case in CASES}
        (args.output_dir / "results.json").write_text(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
