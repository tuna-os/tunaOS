#!/usr/bin/env bash
# Guest side of `run_e2e.py --btrfs-migrate` (tunaOS#4908).
#
# Usage: migrate_probe.sh LIMIT_SECONDS   (as root, in the live session)
#
# Puts one LUKS volume on the empty target disk and asks the Varlink service
# io.tunaos.Install.Migrate to move the live root there. It prints one
# "@@ NAME" line before each fact; run_e2e.py judges them. A "@@ problem"
# section means that it stopped before the migration.
#
# It wipes a disk, so the target is only ever the QEMU serial TARGET, and only
# when that disk is empty and is not the medium. The key is never printed.
set -uo pipefail

limit="$1"
link=/dev/disk/by-id/virtio-TARGET
address=/run/tunaos/io.tunaos.Install.Migrate
method=io.tunaos.Install.Migrate.Run

say() { printf '\n@@ %s\n' "$1"; }
fail() {
	say problem
	printf '%s\n' "$1"
	exit 1
}
sha() { sha256sum <"$marker" | cut -d' ' -f1; }
devices() { btrfs filesystem show --raw "$mnt" 2>&1; }

for tool in btrfs cryptsetup findmnt lsblk sfdisk udevadm wipefs; do
	command -v "$tool" >/dev/null || fail "the live session has no $tool"
done

# --- the disk guard: nothing is written before it ends
[ -e "$link" ] || fail "$link is absent"
disk="$(readlink -f -- "$link")"
[ "$(lsblk -dnro TYPE "$disk")" = disk ] || fail "$disk is not a whole disk"
nodes="$(lsblk -nrpo NAME,TYPE "$disk")" || fail "lsblk cannot read $disk"
[ "$(wc -l <<<"$nodes")" = 1 ] || fail "$disk already has partitions or holders: $nodes"
signature="$(wipefs --no-act "$disk" 2>&1)" || fail "wipefs cannot read $disk: $signature"
[ -z "$signature" ] || fail "$disk already has a signature: $signature"
seed="$(cat /run/medium-seed-dev)"
[ -n "$seed" ] || fail "/run/medium-seed-dev names no seed"
medium="$(lsblk -nrspo NAME "$seed")" || fail "lsblk cannot read the seed $seed"
! grep -qxF -- "$disk" <<<"$medium" || fail "$disk is the disk of the medium"
[ "$(findmnt -n -o FSTYPE -T /var/tmp)" = btrfs ] || fail "/var/tmp is not on the btrfs live root"
# `btrfs filesystem show` takes a mount point, not any path.
mnt="$(findmnt -n -o TARGET -T /var/tmp)"
say target
echo "$disk"

# --- what must survive
marker="$(mktemp /var/tmp/medium-migrate-marker.XXXXXX)" || fail "no marker file"
head -c 1048576 /dev/urandom >"$marker" || fail "cannot write the marker file"
sync
say sha-before
sha
say boot-id-before
cat /proc/sys/kernel/random/boot_id
say devices-before
devices

# --- the unlocked target
# The type is the Linux root partition for x86-64.
out="$(sfdisk --quiet --label gpt "$disk" 2>&1 <<<'type=4F68BCE3-E8CD-4DB1-96E7-FBCAF984B709')" ||
	fail "sfdisk failed: $out"
udevadm settle --timeout=30
part="$(lsblk -nrpo NAME,TYPE "$disk" | awk '$2 == "part" { print $1 }')"
[ -n "$part" ] && [ "$(wc -l <<<"$part")" = 1 ] || fail "$disk has not one partition: $part"
n=0
while [ -e "/dev/mapper/medium-migrate$n" ]; do n=$((n + 1)); done
mapper="/dev/mapper/medium-migrate$n"
key="$(umask 077 && mktemp /run/medium-migrate-key.XXXXXX)" || fail "no key file"
trap 'rm -f -- "$key"' EXIT
head -c 64 /dev/urandom >"$key" || fail "cannot write the key file"
out="$(cryptsetup luksFormat --batch-mode --type luks2 --key-file "$key" "$part" 2>&1)" ||
	fail "cryptsetup luksFormat failed: $out"
out="$(cryptsetup open --type luks2 --key-file "$key" "$part" "${mapper##*/}" 2>&1)" ||
	fail "cryptsetup open failed: $out"
rm -f -- "$key"
udevadm settle --timeout=30
say mapper
echo "$mapper"
readlink -f -- "$mapper"

# --- the migration
client="$(
	cat <<'PY'
import json, socket, sys

address, method, target = sys.argv[1:]
with socket.socket(socket.AF_UNIX) as s:
    s.connect(address)
    call = {"method": method, "parameters": {"target": target}, "more": True}
    s.sendall(json.dumps(call).encode() + b"\0")
    buf = b""
    while True:
        head, sep, rest = buf.partition(b"\0")
        if not sep:
            chunk = s.recv(4096)
            if not chunk:
                sys.exit("ERROR: the service closed the connection")
            buf += chunk
            continue
        buf, reply = rest, json.loads(head)
        if "error" in reply:
            sys.exit(f"ERROR: {reply['error']} {json.dumps(reply.get('parameters'))}")
        print(json.dumps(reply.get("parameters")), flush=True)
        if not reply.get("continues"):
            break
PY
)"
say replies
parameters="{\"target\":\"$mapper\"}"
# varlinkctl gives up after 45 s with no reply. A version with no --timeout
# cannot be told to wait, so the socket client takes its place.
case "$(varlinkctl --help 2>/dev/null)" in
*--timeout*)
	timeout --kill-after=10 "$limit" varlinkctl call --more --timeout=infinity --json=short \
		"$address" "$method" "$parameters" 2>&1
	;;
*) timeout --kill-after=10 "$limit" python3 -c "$client" "$address" "$method" "$mapper" 2>&1 ;;
esac
rc=$?
say run-exit
echo "$rc"

# --- what is true now
say devices-after
devices
say boot-id-after
cat /proc/sys/kernel/random/boot_id
# Without this the hash comes from memory, not from the target.
sync
{ echo 1 >/proc/sys/vm/drop_caches; } 2>/dev/null
say sha-after
sha
new="$(mktemp /var/tmp/medium-migrate-new.XXXXXX)" && echo new >"$new" && sync "$new"
rc=$?
say write-exit
echo "$rc"
