#!/usr/bin/env python3
"""Qualify Hummingbird x86_64 against the signed OCI package repository (#5926).

Used by .github/workflows/qualify-hummingbird-oci.yml; see
docs/HUMMINGBIRD-OCI-QUALIFICATION.md. Nothing here publishes anything.

  plan       validate the flavor list and the optional digest
  fetch      download the checksum-pinned transport tool, ORAS and Cosign
  pull       verify and extract the repository; any failure exits non-zero
  isolation  prove from the shim logs that a build read only the override
  deny       as root: drop DNS for the R2 routes, later fail if any was asked for
  status     record the outcome of one arm's steps, the boot among them
  compare    diff the two arms' package sets, name the kind of failure and
             report the boot outcomes beside it
"""
from __future__ import annotations

import argparse
import importlib.util
import io
import json
import os
import re
import socket
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "ghcr.io/tuna-os/tunaos-packages"
TARGET = "hummingbird-x86_64"
ARCHITECTURE = "x86_64"
IDENTITY = ("https://github.com/tuna-os/tunaos-packages/.github/workflows/"
            "publish-build-chain-rpms.yml@refs/heads/main")
ISSUER = "https://token.actions.githubusercontent.com"
KEY = ROOT / "experiences/tuna/tideforge-public.gpg"
MIRROR = "tunaos-repo/hummingbird-20251124-x86_64"
OVERRIDE_HIT = re.compile(r"local override hummingbird/20251124-x86_64/: \S+ -> 200")
ASC_HIT = re.compile(r"local override hummingbird/20251124-x86_64/: \S+/repomd\.xml\.asc -> 200")
# The R2 package routes. Each name also covers its subdomains (r2.dev buckets).
DENIED = ("repo.tunaos.org", "download.tunaos.org", "r2.dev", "r2.cloudflarestorage.com")
IPTABLES = ("iptables", "ip6tables")
# OUTPUT sees the runner's own questions, PREROUTING those of its containers.
CHAINS = ("OUTPUT", "PREROUTING")
FLAVORS = ("cosmic", "gnome", "tuna")
# cosmic needs a DRM render node, which hosted runners lack, so it is not booted.
BOOTED_FLAVORS = ("gnome", "tuna")
# Not the pin in scripts/diagnostics/rpm_rehearsal.json: that revision (8f57b637)
# accepts one layer only. This tag has had a repodata layer plus the tree since
# tunaos-packages#1124, so it needs a revision that reads both.
TRANSPORT_COMMIT = "4702917c11f73a0b8f8ccca97197b43906bcb37e"
TRANSPORT_SHA256 = "2ea2874654719cfb7fe80c1e8ff7bf60bb82667f87829593fe2819c991396e2a"


def load(name: str, path: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def pins() -> dict:
    return json.loads((ROOT / "scripts/diagnostics/rpm_rehearsal.json").read_text())


def tool_sources() -> dict[str, tuple[str, str]]:
    config = pins()
    cosign, oras = config["cosign_version"], config["oras_version"]
    return {
        "transport.py": ("https://raw.githubusercontent.com/tuna-os/tunaos-packages/"
                         f"{TRANSPORT_COMMIT}/scripts/oras_distribution.py", TRANSPORT_SHA256),
        "cosign": (f"https://github.com/sigstore/cosign/releases/download/v{cosign}/cosign-linux-amd64",
                   config["cosign_sha256"]),
        "oras.tar.gz": (f"https://github.com/oras-project/oras/releases/download/v{oras}/"
                        f"oras_{oras}_linux_amd64.tar.gz", config["oras_archive_sha256"]),
    }


def fetch_tools(destination: Path) -> None:
    download = load("run_rpm_rehearsal", "scripts/diagnostics/run_rpm_rehearsal.py").fetch
    destination.mkdir(parents=True)
    for name, (url, checksum) in tool_sources().items():
        data = download(url, checksum)
        if name == "oras.tar.gz":
            with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
                data, name = archive.extractfile("oras").read(), "oras"
        (destination / name).write_bytes(data)
        (destination / name).chmod(0o755)


def reference(digest: str) -> str:
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise ValueError(f"expected sha256:<64 hex>, got {digest!r}")
    return f"{REPOSITORY}@{digest}"


def flavors(value: str) -> list[str]:
    chosen = json.loads(value)
    if not isinstance(chosen, list) or not chosen or any(f not in FLAVORS for f in chosen):
        raise ValueError(f"flavors must be a non-empty JSON list of {FLAVORS}, got {value!r}")
    return chosen


def pull(digest: str, tools: Path, destination: Path, evidence: Path) -> None:
    """Cosign, then the producer's transport, then native signatures. No fallback."""
    ref = reference(digest)
    consumer = load("install_oci_rpm_repository", "scripts/install-oci-rpm-repository.py")
    consumer.checked_file(KEY, pins()["key_sha256"])
    consumer.checked_file(tools / "transport.py", TRANSPORT_SHA256)
    environment = {**os.environ, "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}"}
    evidence.mkdir(parents=True, exist_ok=True)
    (evidence / "digest.txt").write_text(ref + "\n")
    with (evidence / "cosign-verify.txt").open("wb") as log:
        subprocess.run(["cosign", "verify", ref, "--certificate-identity", IDENTITY,
                        "--certificate-oidc-issuer", ISSUER],
                       check=True, stdout=log, stderr=subprocess.STDOUT, env=environment)
    subprocess.run([sys.executable, "-I", str(tools / "transport.py"), "pull", "--format", "rpm",
                    "--target", TARGET, "--architecture", ARCHITECTURE, "--reference", ref,
                    "--identity", IDENTITY, "--destination", str(destination)],
                   check=True, env=environment)
    with tempfile.TemporaryDirectory() as scratch:
        consumer.verify_native(destination, Path(scratch), KEY, ARCHITECTURE)
    print(f"verified {ref}: cosign, repomd.xml.asc and every RPM signature")


def check_isolation(logs: list[Path], built: bool = True) -> None:
    """A failed build may stop before its first request, so only a built one needs a hit."""
    text = "".join(path.read_text(errors="replace") for path in logs)
    if built and not OVERRIDE_HIT.search(text):
        raise ValueError("the shim logs show no file served from the local override")
    if built and not ASC_HIT.search(text):
        raise ValueError("no build read repomd.xml.asc: repo_gpgcheck=1 was not in effect")
    if MIRROR in text:
        raise ValueError(f"the candidate build read {MIRROR}")


def dns_wire(name: str) -> str:
    """NAME as it appears in a DNS question, in iptables --hex-string form."""
    return "".join(f"|{len(label):02x}|{label}" for label in name.split(".")) + "|00|"


def deny_on(image: str) -> None:
    """Drop DNS questions for DENIED from this host and its containers, then prove both."""
    for tool in IPTABLES:
        for name in DENIED:
            for chain in CHAINS:
                for protocol in ("udp", "tcp"):
                    subprocess.run([tool, "-t", "mangle", "-I", chain, "-p", protocol, "--dport", "53",
                                    "-m", "string", "--algo", "bm", "--icase", "--hex-string", dns_wire(name),
                                    "-m", "comment", "--comment", f"r2-deny:{name}", "-j", "DROP"], check=True)
    for name in DENIED:
        control = f"control-{os.getpid()}.{name}"
        try:
            socket.getaddrinfo(control, 443)
        except OSError:
            pass
        else:
            raise ValueError(f"{name} still resolves on the runner: the deny rules are not in the DNS path")
        # The default network and resolver of the image build (build-image-inner.sh).
        lookup = subprocess.run(["podman", "run", "--rm", "--pull=never", "--dns=8.8.8.8", "--entrypoint=",
                                 image, "getent", "hosts", control], check=False, timeout=300)
        if lookup.returncode == 0:
            raise ValueError(f"{name} still resolves in a container: the deny rules are not in its DNS path")
    hits, listing = deny_counts()
    print(listing)
    # A chain with no counted packet may filter nothing: a container that did
    # not start, or a lookup that took another path, must not pass.
    if missed := [f"{chain} {name}" for chain in CHAINS for name in DENIED
                  if not sum(hits.get((tool, chain, name), 0) for tool in IPTABLES)]:
        raise ValueError(f"the control lookup was not counted for {missed}")
    for tool in IPTABLES:
        subprocess.run([tool, "-t", "mangle", "-Z"], check=True)


def deny_counts() -> tuple[dict[tuple[str, str, str], int], str]:
    """Packets dropped per (tool, chain, denied name), and the listing that shows them."""
    hits: dict[tuple[str, str, str], int] = {}
    listings = []
    for tool in IPTABLES:
        listings.append(subprocess.run([tool, "-t", "mangle", "-L", "-v", "-n", "-x"], check=True,
                                       capture_output=True, text=True).stdout)
        chain = ""
        for line in listings[-1].splitlines():
            if header := re.match(r"Chain (\S+)", line):
                chain = header[1]
            elif rule := re.match(r"\s*(\d+)\s.*/\* r2-deny:(\S+) \*/", line):
                key = (tool, chain, rule[2])
                hits[key] = hits.get(key, 0) + int(rule[1])
    return hits, "".join(listings)


def deny_check() -> None:
    hits, listing = deny_counts()
    print(listing)
    if absent := [f"{tool} {chain} {name}" for tool in IPTABLES for chain in CHAINS for name in DENIED
                  if (tool, chain, name) not in hits]:
        raise ValueError(f"the deny rules are absent for {absent}")
    if reached := {" ".join(key): count for key, count in hits.items() if count}:
        raise ValueError(f"the build asked for a denied host: {reached}")


def _arm(directory: Path) -> tuple[str, set[str]]:
    """('built', packages), ('failed', empty) or ('broken', empty)."""
    try:
        status = json.loads((directory / "status.json").read_text())
        if status["prepare"] != "success" or status["isolation"] != "success":
            return "broken", set()
        if status["build"] == "failure":
            return "failed", set()
        packages = set((directory / "rpm-qa.tsv").read_text().splitlines())
    except (OSError, ValueError, KeyError, TypeError):
        return "broken", set()
    return ("built", packages) if status["build"] == "success" and packages else ("broken", set())


def boot_result(flavor: str, outcome: str) -> str:
    """'passed', 'failed' or 'not-run', from a step outcome or a recorded result."""
    if flavor not in BOOTED_FLAVORS:
        return "not-run"
    return {"success": "passed", "passed": "passed",
            "failure": "failed", "failed": "failed"}.get(outcome, "not-run")


def _boot(directory: Path, flavor: str) -> str:
    try:
        return boot_result(flavor, json.loads((directory / "status.json").read_text())["boot"])
    except (OSError, ValueError, KeyError, TypeError):
        return "not-run"


def overall(flavor: str, verdict: str, candidate_boot: str) -> str:
    """'pass', 'fail', or 'boot-not-run' for an equal set on a flavor that is not booted."""
    if verdict != "same-package-set":
        return "fail"
    if flavor not in BOOTED_FLAVORS:
        return "boot-not-run"
    return "pass" if candidate_boot == "passed" else "fail"


def compare(control: Path, candidate: Path, flavor: str) -> dict:
    (control_state, before), (candidate_state, after) = _arm(control), _arm(candidate)
    result = {"control": control_state, "candidate": candidate_state,
              "control_only": [], "candidate_only": []}
    if "broken" in (control_state, candidate_state):
        verdict = "harness-error"
    elif control_state == candidate_state == "failed":
        verdict = "both-arms-failed"
    elif candidate_state == "failed":
        verdict = "candidate-only-failure"
    elif control_state == "failed":
        verdict = "control-only-failure"
    else:
        result["control_only"] = sorted(before - after)
        result["candidate_only"] = sorted(after - before)
        verdict = "package-set-differs" if before != after else "same-package-set"
    boot = {"control": _boot(control, flavor), "candidate": _boot(candidate, flavor)}
    return {"verdict": verdict, "overall": overall(flavor, verdict, boot["candidate"]),
            "boot": boot, **result}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan")
    plan.add_argument("--flavors", required=True)
    plan.add_argument("--digest", default="")
    commands.add_parser("fetch").add_argument("destination", type=Path)
    puller = commands.add_parser("pull")
    puller.add_argument("--digest", required=True)
    for name in ("tools", "destination", "evidence"):
        puller.add_argument(f"--{name}", type=Path, required=True)
    isolation = commands.add_parser("isolation")
    isolation.add_argument("--build", required=True)
    isolation.add_argument("logs", type=Path, nargs="*")
    deny = commands.add_parser("deny")
    deny.add_argument("action", choices=("on", "check"))
    deny.add_argument("--image", default="", help="on: a local image for the container control lookup")
    status = commands.add_parser("status")
    status.add_argument("evidence", type=Path)
    for name in ("prepare", "build", "isolation"):
        status.add_argument(f"--{name}", required=True)
    status.add_argument("--flavor", required=True, choices=FLAVORS)
    status.add_argument("--boot", required=True)
    comparer = commands.add_parser("compare")
    comparer.add_argument("--flavor", required=True, choices=FLAVORS)
    comparer.add_argument("control", type=Path)
    comparer.add_argument("candidate", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "plan":
            if args.digest:
                reference(args.digest)
            print("flavors=" + json.dumps(flavors(args.flavors)))
        elif args.command == "fetch":
            fetch_tools(args.destination)
        elif args.command == "pull":
            pull(args.digest, args.tools, args.destination, args.evidence)
        elif args.command == "isolation":
            check_isolation(args.logs, built=args.build == "success")
        elif args.command == "deny":
            if args.action == "check":
                deny_check()
            elif args.image:
                deny_on(args.image)
            else:
                raise ValueError("deny on needs --image")
        elif args.command == "status":
            args.evidence.mkdir(parents=True, exist_ok=True)
            record = {k: getattr(args, k) for k in ("prepare", "build", "isolation")}
            record["boot"] = boot_result(args.flavor, args.boot)
            (args.evidence / "status.json").write_text(json.dumps(record) + "\n")
        else:
            result = compare(args.control, args.candidate, args.flavor)
            print(json.dumps(result, indent=2))
            return 1 if result["overall"] == "fail" else 0
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        print(f"qualify-hummingbird-oci: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
