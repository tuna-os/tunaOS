#!/usr/bin/env bash
# Runtime state apt-based (Debian/Ubuntu) images must carry in /etc and /usr
# because bootc does not seed the image's /var. 99-cleanup.sh runs this before
# it wipes /var. ROOT (default: empty, i.e. /) lets tests apply it to a tree.
#
# Measured on grouper:gnome (tunaOS#4448, iso-builder run 42912845462):
#
#   * /etc/default/locale is a symlink to ../locale.conf and nothing writes
#     /etc/locale.conf (the `locales` package that would is not installed;
#     locales-all is). accountsservice's Ubuntu language patch reads the system
#     default from /etc/default/locale, logs `Couldn't get validated language:
#     Child process exited with code 1`, and User.SetLanguage then never
#     returns (gdbus call times out after 20 s; libaccountsservice blocked
#     >60 s). GNOME Initial Setup calls it when it saves the account and shows
#     "Initial Setup is not responding" until the strict harness powers off.
#     With LANG=C.UTF-8 in /etc/locale.conf, SetLanguage returns in 0 s.
#   * pwquality logs `/var/cache/cracklib/cracklib_dict.pwd: No such file or
#     directory` every 6 s while the account page is open: cracklib-runtime
#     (only a Recommends of libcrack2) was not installed, and the dictionary
#     its update-cracklib writes lives under /var/cache, which the wipe removes.
#
# Measured on gurnard:pantheon (Ubuntu 24.04 noble, iso-builder run 43800611170):
#
#   * noble keeps /tmp on the root filesystem, and a bootc root is read-only.
#     `bootc status` died with `Inspecting filesystem /: Read-only file system`,
#     `systemd-analyze verify` with `Failed to setup working directory: Read-only
#     file system`, and X (lightdm) could not create /tmp/.X11-unix, so the
#     installed boot stopped at a tty1 login prompt. Fedora, CentOS and Ubuntu
#     26.04 mount a tmpfs there, which is why only noble failed.
set -euo pipefail

ROOT="${ROOT:-}"

# A system locale. `-e` follows the symlink, so a dangling
# /etc/default/locale -> ../locale.conf counts as missing. C.UTF-8 is built
# into glibc and exists on every flavor; GNOME Initial Setup and localed
# overwrite /etc/locale.conf with the user's choice.
if [[ ! -e "${ROOT}/etc/default/locale" ]]; then
	[[ -e "${ROOT}/etc/locale.conf" ]] || printf 'LANG=C.UTF-8\n' >"${ROOT}/etc/locale.conf"
	mkdir -p "${ROOT}/etc/default"
	ln -sfnT ../locale.conf "${ROOT}/etc/default/locale"
fi

# The cracklib dictionary, moved to /usr (where Fedora ships it) and linked
# back. L+ replaces whatever is at the path, so a /var reset re-establishes the
# link; tmpfiles does not create parents for L+, hence the /var/cache line.
dict="${ROOT}/var/cache/cracklib"
if [[ -f "${dict}/cracklib_dict.pwd" && ! -L "${dict}" ]]; then
	rm -rf "${ROOT}/usr/share/cracklib"
	mkdir -p "${ROOT}/usr/share"
	cp -a "${dict}" "${ROOT}/usr/share/cracklib"
	rm -rf "${dict}"
	ln -sT ../../usr/share/cracklib "${dict}"
	mkdir -p "${ROOT}/usr/lib/tmpfiles.d"
	printf 'd /var/cache 0755 root root -\nL+ /var/cache/cracklib - - - - ../../usr/share/cracklib\n' \
		>"${ROOT}/usr/lib/tmpfiles.d/cracklib-usr.conf"
fi

# /tmp as a tmpfs, the same unit systemd ships as tmp.mount. Written here so a
# base that ships no copy (noble) and one that does (resolute, sid) end up with
# the same enabled unit; a vendor wants/ link is the equivalent of `systemctl
# enable` and needs no running systemd.
unitdir="${ROOT}/usr/lib/systemd/system"
mkdir -p "${unitdir}/local-fs.target.wants"
if [[ ! -e "${unitdir}/tmp.mount" ]]; then
	cat >"${unitdir}/tmp.mount" <<'UNIT'
[Unit]
Description=Temporary Directory /tmp
Documentation=https://systemd.io/TEMPORARY_DIRECTORIES
ConditionPathIsSymbolicLink=!/tmp
DefaultDependencies=no
Conflicts=umount.target
Before=local-fs.target umount.target
After=swap.target

[Mount]
What=tmpfs
Where=/tmp
Type=tmpfs
Options=mode=1777,strictatime,nosuid,nodev,size=50%%,nr_inodes=1m
UNIT
fi
ln -sfnT ../tmp.mount "${unitdir}/local-fs.target.wants/tmp.mount"

# Measured on flounder-sid:gnome and flounder-sid:tuna (image-installer run
# 47052226564, systemd 263~rc1, adduser 3.161, accountsservice 26.27.3):
#
#   * GNOME Initial Setup showed "Failed to run adduser: Child process exited
#     with code 71" and made no account. accounts-daemon.service runs with
#     ProtectSystem=strict and lists no /run path in ReadWritePaths=. Under
#     systemd 263 its /run is read-only, so adduser's lock file /run/adduser
#     cannot open (`fatal: could not open lock file /run/adduser!`, exit 71,
#     RET_LOCKFILE). With systemd 261 (a July flounder-sid image, podman
#     repro) the same unit kept /run writable; flounder (trixie, systemd 257)
#     passed in the same run.
#   * With the lock writable, adduser exited 30: `Cannot open
#     /var/lib/adduser/state.lock: Read-only file system`. adduser keeps a state
#     file there, and the unit does not make it writable either.
#
# The tmpfiles line creates the lock file at boot (the bind mount needs an
# existing path), and StateDirectory= creates /var/lib/adduser and makes it
# writable, also on a bootc /var that the image does not seed.
mkdir -p "${ROOT}/usr/lib/tmpfiles.d" "${unitdir}/accounts-daemon.service.d"
printf 'f /run/adduser 0644 root root -\n' >"${ROOT}/usr/lib/tmpfiles.d/tunaos-adduser.conf"
cat >"${unitdir}/accounts-daemon.service.d/50-tunaos-adduser.conf" <<'UNIT'
[Service]
ReadWritePaths=-/run/adduser
StateDirectory=adduser
UNIT
