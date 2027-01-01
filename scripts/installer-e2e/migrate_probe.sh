#!/usr/bin/env bash
# Guest side of `run_e2e.py --btrfs-migrate` (tunaOS#4908).
#
# Usage: migrate_probe.sh LIMIT_SECONDS tpm|no-tpm [fishermand] <PASSPHRASE   (as root, in the live session)
#
# Puts an ESP, a /boot and one LUKS volume on the empty target disk and asks
# the Varlink service io.tunaos.Install.Migrate to move the live root there.
# Then medium-migrate-finish makes the disk bootable. It prints one "@@ NAME"
# line before each fact; run_e2e.py judges them. A "@@ problem" section means
# that it stopped before the migration. A systemd-boot cell has no /boot.
#
# With `fishermand` the installer daemon does all of that itself: this script
# makes the calls of an installer frontend, with the account `tester`, and saves
# a file as the live user. The passphrase is also the password of the account.
#
# It wipes a disk, so the target is only ever the QEMU serial TARGET, and only
# when that disk is empty and is not the medium. The passphrase is the first
# line of stdin, so that the harness can type it after the restart. It is
# never printed and never on a command line. With `tpm` the LUKS volume is also
# enrolled in the TPM, and the passphrase stays as the fallback.
set -uo pipefail

limit="$1"
lane="${2:-}"
installer="${3:-probe}"
finish=/usr/libexec/medium-migrate-finish
esp_type=c12a7328-f81f-11d2-ba4b-00a0c93ec93b
boot_type=bc13c2ff-59e6-4262-a352-b275fd6f7172
root_type=4f68bce3-e8cd-4db1-96e7-fbcaf984b709 # Linux root for x86-64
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
# Not `btrfs filesystem show`: it opens each btrfs mount, and fails when another
# file system covers one of them (run 51502784899).
devices() { btrfs device stats "$mnt" 2>&1; }
# The partitions of DISK that have the GPT TYPE.
parts() { lsblk -nrpo NAME,PARTTYPE "$1" | awk -v t="$2" 'tolower($2) == t { print $1 }'; }
# The size of the one partition of the medium with that TYPE, in MiB, rounded up.
medium_mib() {
	local found bytes
	found="$(parts "$medium_disk" "$1")"
	[ -n "$found" ] && [ "$(wc -l <<<"$found")" = 1 ] || return 1
	bytes="$(lsblk -bdnro SIZE "$found")"
	[[ "$bytes" =~ ^[0-9]+$ ]] || return 1
	echo $(((bytes + 1048575) / 1048576))
}

tools=(btrfs cryptsetup findmnt lsblk sfdisk udevadm wipefs)
case "$lane" in
tpm) tools+=(systemd-cryptenroll) ;;
no-tpm) ;;
*) fail "the second argument is '$lane', not tpm or no-tpm" ;;
esac
for tool in "${tools[@]}"; do
	command -v "$tool" >/dev/null || fail "the live session has no $tool"
done
[ -x "$finish" ] || fail "the live session has no $finish"
IFS= read -r passphrase || true
exec </dev/null
[ -n "$passphrase" ] || fail "no passphrase on stdin"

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
medium_disk="$(tail -n 1 <<<"$medium")"
esp_mib="$(medium_mib "$esp_type")" || fail "$medium_disk has not one ESP"
layout=("size=${esp_mib}MiB, type=$esp_type")
# GRUB keeps its boot files on a /boot of its own, systemd-boot on the ESP.
if [ -n "$(parts "$medium_disk" "$boot_type")" ]; then
	boot_mib="$(medium_mib "$boot_type")" || fail "$medium_disk has more than one /boot"
	layout+=("size=${boot_mib}MiB, type=$boot_type")
fi
layout+=("type=$root_type")
[ "$(findmnt -n -o FSTYPE -T /var/tmp)" = btrfs ] || fail "/var/tmp is not on the btrfs live root"
mnt="$(findmnt -n -o TARGET -T /var/tmp)"
say target
echo "$disk"

# --- what must survive
# The directory behind /var, to compare with the one after the restart.
say live-mounts
for path in /var /var/tmp; do
	timeout 5 findmnt -n -o TARGET,SOURCE,FSTYPE,OPTIONS -T "$path" 2>&1
done
marker="$(mktemp /var/tmp/medium-migrate-marker.XXXXXX)" || fail "no marker file"
head -c 1048576 /dev/urandom >"$marker" || fail "cannot write the marker file"
sync
say marker
echo "$marker"
say sha-before
sha
say boot-id-before
cat /proc/sys/kernel/random/boot_id
say devices-before
devices

by_probe() {
	# --- the unlocked target
	out="$(printf '%s\n' "${layout[@]}" |
		sfdisk --quiet --label gpt "$disk" 2>&1)" || fail "sfdisk failed: $out"
	udevadm settle --timeout=30
	part="$(parts "$disk" "$root_type")"
	[ -n "$part" ] && [ "$(wc -l <<<"$part")" = 1 ] || fail "$disk has not one root partition: $part"
	n=0
	while [ -e "/dev/mapper/medium-migrate$n" ]; do n=$((n + 1)); done
	mapper="/dev/mapper/medium-migrate$n"
	key="$(umask 077 && mktemp /run/medium-migrate-key.XXXXXX)" || fail "no key file"
	trap 'rm -f -- "$key"' EXIT
	# No newline: the key file must equal what is typed at the prompt.
	printf '%s' "$passphrase" >"$key" || fail "cannot write the key file"
	unset passphrase
	out="$(cryptsetup luksFormat --batch-mode --type luks2 --key-file "$key" "$part" 2>&1)" ||
		fail "cryptsetup luksFormat failed: $out"
	if [ "$lane" = tpm ]; then
		out="$(systemd-cryptenroll --unlock-key-file="$key" --tpm2-device=auto --tpm2-pcrs=7 "$part" 2>&1)" ||
			fail "systemd-cryptenroll failed: $out"
		header="$(cryptsetup luksDump "$part" 2>&1)" || fail "cryptsetup luksDump failed"
		# The types of the tokens only: the header also has the sealed blob.
		tokens="$(sed -n '/^Tokens:/,/^Digests:/s/^ *[0-9][0-9]*: *\([a-z0-9-]*\)$/\1/p' <<<"$header")"
		say luks-tokens
		echo "$tokens"
		grep -qx systemd-tpm2 <<<"$tokens" || fail "the LUKS header has no systemd-tpm2 token after the enrolment"
	fi
	out="$(cryptsetup open --type luks2 --key-file "$key" "$part" "${mapper##*/}" 2>&1)" ||
		fail "cryptsetup open failed: $out"
	rm -f -- "$key"
	udevadm settle --timeout=30
	say mapper
	echo "$mapper"
	readlink -f -- "$mapper"
	say luks-uuid
	cryptsetup luksUUID "$part"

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
	run_rc=$?
	say run-exit
	echo "$run_rc"
}

# --- an install as a frontend asks for it
by_fishermand() {
	local client saved=/var/home/liveuser/Documents/letter.txt
	install -d -o liveuser -g liveuser "${saved%/*}"
	{ echo 'saved in the live session' >"$saved" && chown liveuser:liveuser "$saved" && sync "$saved"; } ||
		fail "cannot save a file as the live user"
	client="$(
		cat <<'PY'
import json, socket, sys

disk, lane = sys.argv[1:]
secret = sys.stdin.read()
name = "io.tunaos.Fisherman"
s = socket.socket(socket.AF_UNIX)
s.connect("/run/fisherman/" + name)
buf = b""


def call(method, parameters, more=False):
    global buf
    message = {"method": f"{name}.{method}", "parameters": parameters}
    if more:
        message["more"] = True
    s.sendall(json.dumps(message).encode() + b"\0")
    while True:
        while b"\0" not in buf:
            chunk = s.recv(4096)
            if not chunk:
                sys.exit(f"ERROR: fishermand closed the connection of {method}")
            buf += chunk
        head, _, buf = buf.partition(b"\0")
        reply = json.loads(head)
        if "error" in reply:
            sys.exit(f"ERROR: {reply['error']} {json.dumps(reply.get('parameters'))}")
        yield reply.get("parameters") or {}
        if not reply.get("continues"):
            return


def show(section, value):
    print(f"\n@@ {section}\n{json.dumps(value)}", flush=True)


show("fishermand-probe", {k: v for k, v in next(call("Probe", {})).items() if k in ("handoff", "live", "tpm")})
user = {"username": "tester", "fullName": "Tester", "password": secret, "admin": True}
target = {"user": user, "hostname": "tunae2e", "locale": "en_GB.UTF-8", "keymap": "us", "timeZone": "Europe/Berlin"}
reply = next(call("ConfigureTarget", target))
show("configure-target", reply)
if not reply.get("configured"):
    sys.exit("ERROR: ConfigureTarget refused the choices")
kind = "tpm2_luks_passphrase" if lane == "tpm" else "luks_passphrase"
config = {"disk": disk, "installMode": "erase", "encryption": {"type": kind, "passphrase": secret}}
print("\n@@ install-events", flush=True)
for event in call("Install", {"config": config, "confirmed": True}, more=True):
    print(json.dumps(event), flush=True)
if event.get("event") != "complete":
    sys.exit("ERROR: the install did not complete")
show("handoff", next(call("Handoff", {})))
PY
	)"
	printf '%s' "$passphrase" | timeout --kill-after=10 "$limit" python3 -c "$client" "$disk" "$lane" 2>&1
	run_rc=${PIPESTATUS[1]}
	unset passphrase
	say run-exit
	echo "$run_rc"
	mapper="$(lsblk -nrpo NAME,TYPE "$disk" | awk '$2 == "crypt" { print $1 }' | sort -u)"
	say mapper
	echo "$mapper"
	[ -z "$mapper" ] || readlink -f -- "$mapper"
	part="$(parts "$disk" "$root_type")"
	say luks-uuid
	cryptsetup luksUUID "$part" 2>&1
	say luks-tokens
	cryptsetup luksDump "$part" 2>&1 | sed -n '/^Tokens:/,/^Digests:/s/^ *[0-9][0-9]*: *\([a-z0-9-]*\)$/\1/p'
}

case "$installer" in
probe) by_probe ;;
fishermand) by_fishermand ;;
*) fail "the third argument is '$installer', not fishermand" ;;
esac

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

# --- the boot files, only on a disk that has the root
if [ "$run_rc" = 0 ] && [ "$installer" = probe ]; then
	say finish
	"$finish" "$disk" 2>&1
	rc=$?
	say finish-exit
	echo "$rc"
fi
