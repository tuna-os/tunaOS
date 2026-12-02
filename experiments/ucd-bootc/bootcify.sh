#!/bin/sh
# Runs inside the core26-desktop base (POSIX sh: the base may not have bash).
# Turns the Core base into a bootc composefs root. Spike only (tunaOS#5315).
set -eux

# os-release. ID=ubuntu-core makes snapd assume Core boot (modeenv, seed
# partition); ID=ubuntu makes it a classic system.
osr=/usr/lib/os-release
[ -L /etc/os-release ] || osr=/etc/os-release
if [ "${OS_ID}" != "ubuntu-core" ]; then
	sed -i "s/^ID=.*/ID=${OS_ID}/" "$osr"
	grep -q '^ID_LIKE=' "$osr" || echo 'ID_LIKE=debian' >>"$osr"
fi
cat "$osr"

# The base's fstab bind-mounts its writable paths from /writable/system-data
# (and the kernel snap's modules/firmware) with x-initrd.mount. On a bootc root
# /etc and /var are writable already and /writable is empty, so every one of
# them failed in the initramfs and the boot stopped in emergency mode
# (run 46889440657: "Failed to mount sysroot-etc-gdm3.mount" and 25 more).
echo "--- base /etc/fstab (replaced)"
cat /etc/fstab
printf '# bootc: / is composefs, /etc and /var are writable. No Core writable-paths.\n' >/etc/fstab

# Core puts these on the writable partition. Here they live in /var.
for pair in home:var/home root:var/roothome srv:var/srv opt:var/opt mnt:var/mnt; do
	d="/${pair%%:*}"
	t="${pair#*:}"
	rm -rf "$d"
	ln -s "$t" "$d"
	mkdir -p "/$t"
done
mkdir -p /snap /var/lib/snapd/snap /sysroot /boot /var/tmp
[ -e /ostree ] || ln -s sysroot/ostree /ostree
chmod 0700 /var/roothome

# snapd from the snapd snap, installed the way the classic deb lays it out,
# so a classic (ID=ubuntu) system has a snapd to start. On ID=ubuntu-core it
# is the same binaries the Core boot would mount from the snapd snap.
if [ -f /var/lib/snapd/seed/snaps/snapd_x1.snap ] || ls /var/lib/snapd/seed/snaps/snapd_*.snap >/dev/null 2>&1; then
	echo "snapd seeded"
fi
ls -la /usr/lib/snapd 2>&1 | head -5 || true
ls -la /usr/lib/systemd/system/snapd* /lib/systemd/system/snapd* 2>&1 | head -20 || true

# Test account: spike only, never published. Autologin into it.
if command -v useradd >/dev/null 2>&1; then
	useradd -m -d /var/home/gate -s /bin/bash -G sudo gate || useradd -m -d /var/home/gate -s /bin/bash gate
else
	echo 'gate:x:1000:1000:gate:/home/gate:/bin/bash' >>/etc/passwd
	echo 'gate:x:1000:' >>/etc/group
	echo 'gate:!:20000:0:99999:7:::' >>/etc/shadow
	mkdir -p /var/home/gate && chown 1000:1000 /var/home/gate
fi
if [ -n "${GATE_PASSWORD_HASH:-}" ]; then
	sed -i "s|^gate:[^:]*:|gate:${GATE_PASSWORD_HASH}:|" /etc/shadow
fi
grep '^gate:' /etc/passwd
ls -la /etc/gdm3 2>&1 || true
if [ -d /etc/gdm3 ]; then
	cfg=/etc/gdm3/custom.conf
	[ -f "$cfg" ] || printf '[daemon]\n' >"$cfg"
	if [ -L "$cfg" ]; then cp --remove-destination "$(readlink -f "$cfg")" "$cfg"; fi
	sed -i 's/^\[daemon\]$/[daemon]\nAutomaticLoginEnable=true\nAutomaticLogin=gate/' "$cfg"
	cat "$cfg"
fi

mkdir -p /etc/systemd/system/local-fs.target.wants /etc/systemd/system/timers.target.wants
ln -sf /usr/lib/systemd/system/snap.mount /etc/systemd/system/local-fs.target.wants/snap.mount
ln -sf /usr/lib/systemd/system/ucd-spike-report.timer /etc/systemd/system/timers.target.wants/ucd-spike-report.timer

# Units that only make sense on a Core boot, recorded for the spike.
ls /usr/lib/systemd/system | grep -i -E 'core|writable|snap|seed|console-conf' || true

rm -f /etc/machine-id
: >/etc/machine-id 2>/dev/null || true
