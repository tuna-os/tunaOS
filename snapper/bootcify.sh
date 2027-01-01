#!/bin/sh
# Runs inside the core26-desktop base (POSIX sh: the base may not have bash).
# Turns the Core base into the Snapper bootc composefs root (#5317).
# DESKTOP=gnome|kde, VARIANT=gate|release (see snapper/ci.sh).
set -eux
OS_ID=ubuntu
case "${VARIANT:-}" in gate | release) ;; *)
	echo "VARIANT must be gate or release" >&2
	exit 1
	;;
esac

# ── os-release ───────────────────────────────────────────────────────────────
# A modified image does not carry the Ubuntu name. ID stays a distro snapd
# knows. ID=ubuntu-core makes snapd wait for a Core boot (run 46890788969:
# "Failed to find executable /run/mnt/snapd/usr/lib/snapd/snapd"), so the
# ID is ubuntu and snapd runs classic.
osr=/usr/lib/os-release
[ -L /etc/os-release ] || osr=/etc/os-release
sed -i \
	-e "s/^NAME=.*/NAME=\"Snapper\"/" \
	-e "s/^PRETTY_NAME=.*/PRETTY_NAME=\"Snapper 26 (${DESKTOP})\"/" \
	-e "s/^ID=.*/ID=${OS_ID}/" \
	-e "s/^VARIANT_ID=.*/VARIANT_ID=${DESKTOP}/" \
	"$osr"
grep -q '^ID_LIKE=' "$osr" || echo 'ID_LIKE=debian' >>"$osr"
# VENDOR_NAME, the URLs and the accent colour: generated from the config by
# snapper/branding.py (seed context, /usr/share/snapper/os-release.env).
if [ -f /usr/share/snapper/os-release.env ]; then
	while IFS='=' read -r key value; do
		[ -n "$key" ] || continue
		sed -i "/^${key}=/d" "$osr"
		echo "${key}=${value}" >>"$osr"
	done </usr/share/snapper/os-release.env
fi
grep -q '^VARIANT_ID=' "$osr" || echo "VARIANT_ID=${DESKTOP}" >>"$osr"
cat "$osr"

# ── Core writable paths ──────────────────────────────────────────────────────
# The base's fstab bind-mounts its writable paths from /writable/system-data
# (and the kernel snap's modules/firmware) with x-initrd.mount. On a bootc root
# /etc and /var are writable already and /writable is empty, so every one of
# them failed in the initramfs and the boot stopped in emergency mode
# (run 46889440657: "Failed to mount sysroot-etc-gdm3.mount" and 25 more).
# The content Core seeds into each path on first boot lives in the factory
# tree; copy it into the real path now, so /etc and /var start with it.
factory=/usr/share/factory/writable/system-data
echo "--- base /etc/fstab (replaced)"
cat /etc/fstab
grep -E '^/writable/system-data/' /etc/fstab | while read -r src dst _rest; do
	rel="${src#/writable/system-data}"
	# podman bind-mounts these into the build container; the base's own
	# copies stay (run 46901095126: "rm: cannot remove '/etc/hosts': Device
	# or resource busy").
	case "$dst" in /etc/hosts | /etc/hostname | /etc/resolv.conf) continue ;; esac
	if [ -e "${factory}${rel}" ]; then
		if [ -d "${factory}${rel}" ]; then
			[ -L "$dst" ] && rm -f "$dst"
			mkdir -p "$dst"
			cp -a "${factory}${rel}/." "$dst/"
		else
			rm -f "$dst"
			mkdir -p "$(dirname "$dst")"
			cp -a "${factory}${rel}" "$dst"
		fi
		echo "factory -> $dst"
	fi
done
printf '# bootc: / is composefs, /etc and /var are writable. No Core writable-paths.\n' >/etc/fstab
# /writable is Core's data partition mount point. snap-confine treats a
# /writable it finds as that mount and fails on a plain directory (run
# 46933323559: "cannot perform operation: mount --make-rprivate
# /var/lib/snapd/hostfs/writable: Invalid argument").
rm -rf /writable
# snap-confine also calls any root with /meta/snap.yaml a Core system
# (sc_classify_distro), and then detaches /writable anyway (run 46936233034:
# "mount --make-rprivate /var/lib/snapd/hostfs/writable: No such file or
# directory"). The base's snap.yaml is kept for the record only.
if [ -f /meta/snap.yaml ]; then
	mkdir -p /usr/share/snapper
	cp /meta/snap.yaml /usr/share/snapper/base-snap.yaml
fi
rm -rf /meta
# The base's tmpfiles copy the factory tree to /writable at boot (read-only
# here: run 46890788969 "Failed to copy files to /writable/system-data/etc/ssh:
# Read-only file system"). Done above at build time instead.
for f in /usr/lib/tmpfiles.d/*.conf; do
	if grep -q '/writable/system-data' "$f"; then
		echo "--- disable /writable lines in $f"
		sed -i 's|^\([^#].*/writable/system-data.*\)$|# snapper: \1|' "$f"
	fi
done

# ── Keyboard page of the first-boot wizard ───────────────────────────────────
# This D-Bus policy, from Debian's systemd package, denies SetX11Keyboard to
# every user, and the wizard's keyboard page then never finishes. The base
# removes it (core-base-desktop hooks/027-remove-locale1-readonly.chroot), but
# payload.sh and medium-payload.sh copy each file of their packages that the
# base lacks, so it came back with systemd (#6008).
rm -f /usr/share/dbus-1/system.d/org.freedesktop.locale1.read-only.conf

# ── Network renderer ─────────────────────────────────────────────────────────
# Since 2026-12-11 the base makes NetworkManager the netplan renderer
# (canonical/core-base-desktop 1d64f75, 00-default-nm-renderer.yaml), because
# its images carry the network-manager snap. Without that snap nothing takes
# the interfaces: netplan writes no networkd configuration, and the VM had no
# address (run 50970512346: "lookup api.snapcraft.io on 127.0.0.53:53:
# server misbehaving" from the first boot, and no SSH). With the file gone,
# networkd runs DHCP from the base's 00-snapd-config.yaml, as before.
if ! ls /var/lib/snapd/seed/snaps/network-manager_*.snap >/dev/null 2>&1; then
	rm -f /etc/netplan/00-default-nm-renderer.yaml
fi
grep -H '' /etc/netplan/*.yaml

# ── /var-backed directories ──────────────────────────────────────────────────
mkdir -p /etc/systemd/system/local-fs.target.wants
# /home, /root, /srv, /opt and /mnt stay real directories with their /var
# copies bound over them: snap-confine bind-mounts them into every snap's
# mount namespace and refuses a symlink (run 46921277769, /home:
# apparmor="DENIED" operation="mount" name=".../snap.rootfs_70dWa2/home/";
# run 46928918989, /root: "cannot perform operation: mount --rbind /root
# /tmp/snap-private-tmp/snap.rootfs_HVvZhe//root: Permission denied").
for pair in home:var/home root:var/roothome srv:var/srv opt:var/opt mnt:var/mnt; do
	d="/${pair%%:*}"
	t="/${pair#*:}"
	mkdir -p "$t"
	if [ -L "$d" ]; then rm -f "$d"; fi
	mkdir -p "$d"
	cp -a "$d/." "$t/" 2>/dev/null || true
	unit="${d#/}.mount"
	cat >"/usr/lib/systemd/system/$unit" <<EOF
[Unit]
Description=Bind $t to $d (snap-confine needs a real directory)
DefaultDependencies=no
After=local-fs-pre.target
RequiresMountsFor=/var
Before=local-fs.target

[Mount]
What=$t
Where=$d
Type=none
Options=bind

[Install]
WantedBy=local-fs.target
EOF
	ln -sf "/usr/lib/systemd/system/$unit" "/etc/systemd/system/local-fs.target.wants/$unit"
done
chmod 0700 /var/roothome
# snapd writes polkit actions for snaps with the polkit interface into
# /usr/share/polkit-1/actions, read-only here (run 46921277769: 'cannot use
# "action-prefix" attribute: "/usr/share/polkit-1/actions" is not writable').
# A writable copy in /var is bound over it (usr-share-polkit\x2d1-actions.mount).
if [ -d /usr/share/polkit-1/actions ] && [ ! -L /usr/share/polkit-1/actions ]; then
	mkdir -p /var/lib/snapper/polkit-actions
	cp -a /usr/share/polkit-1/actions/. /var/lib/snapper/polkit-actions/
fi
mkdir -p /snap /var/lib/snapd/snap /sysroot /boot /var/tmp
[ -e /ostree ] || ln -s sysroot/ostree /ostree

# ── snapd ────────────────────────────────────────────────────────────────────
mkdir -p /etc/systemd/system
# snapd runs from the classic layout the seed context added (/usr/lib/snapd,
# /usr/bin/snap, snapd.* units). Core's launcher waits for /run/mnt/snapd,
# which only snap-bootstrap mounts.
if [ -e /usr/lib/systemd/system/core.start-snapd.service ]; then
	ln -sf /dev/null /etc/systemd/system/core.start-snapd.service
fi
ls -la /usr/lib/snapd 2>&1 | head -8 || true
ls -la /usr/bin/snap || true
for b in /usr/bin/snap /usr/lib/snapd/snapd /usr/lib/snapd/snap-confine; do
	[ -x "$b" ] && {
		echo "--- ldd $b"
		ldd "$b" 2>&1 | grep -E 'not found|ld-linux' || true
	}
done
/usr/bin/snap version 2>&1 | head -3 || true
find /usr/lib/systemd/system -maxdepth 1 -name 'snapd*' | sort

# ── Gadget connections ───────────────────────────────────────────────────────
# Core makes the gadget's connections while it seeds. A classic seed has no
# gadget, so snapper-connect.service makes them after seeding, before the
# display manager.
mkdir -p /etc/systemd/system/multi-user.target.wants
ln -sf /usr/lib/systemd/system/snapper-connect.service /etc/systemd/system/multi-user.target.wants/snapper-connect.service
ln -sf /usr/lib/systemd/system/snapper-defaults.service /etc/systemd/system/multi-user.target.wants/snapper-defaults.service
ln -sf /usr/lib/systemd/system/snapper-first-start.service /etc/systemd/system/multi-user.target.wants/snapper-first-start.service
mkdir -p /etc/systemd/system/sysinit.target.wants
ln -sf /usr/lib/systemd/system/snapper-network-renderer.service /etc/systemd/system/sysinit.target.wants/snapper-network-renderer.service
for dm in gdm sddm display-manager; do
	mkdir -p "/etc/systemd/system/${dm}.service.d"
	printf '[Unit]\nWants=snapper-connect.service\nAfter=snapper-connect.service\n' \
		>"/etc/systemd/system/${dm}.service.d/50-snapper-connect.conf"
done
[ -f /usr/share/snapper/connections.txt ] && wc -l /usr/share/snapper/connections.txt

# ── GDM greeter ──────────────────────────────────────────────────────────────
# The greeter session is the runtime snap's: gnome-content-launch execs
# /snap/bin/gnome-desktop-runtime.ubuntu-desktop-session, a link to
# /usr/bin/snap, and the base's `gdm` AppArmor profile denied that exec (run
# 51692097563: 'operation="exec" profile="gdm" name="/usr/bin/snap"', then
# "Session never registered" until GDM gave up). `Ux`: snap leaves the gdm
# profile with a scrubbed environment, and snapd confines the snap itself.
for profile in /etc/apparmor.d/gdm /usr/share/factory/writable/system-data/etc/apparmor.d/gdm; do
	[ -f "$profile" ] || continue
	[ "$(tail -n1 "$profile")" = "}" ]
	sed -i '$d' "$profile"
	printf '  # snapper: greeter session (snapper/bootcify.sh)\n  /usr/bin/snap Ux,\n}\n' >>"$profile"
	tail -4 "$profile"
done

# ── In-house session ─────────────────────────────────────────────────────────
# A desktop with an in-house session snap (snapper/snaps/) names it in
# /usr/share/snapper/session: "<snap command> <session type>" for the base's
# core-desktop-session-wrapper.sh. The base's /usr/bin/gnome-session shim
# sends every non-GDM login to that wrapper with the GNOME session's
# arguments; it gets this desktop's instead. One desktop per image, as
# upstream build.sh does for KDE.
#
# The session file keeps the name ubuntu.desktop. Ubuntu's GDM falls back to
# the `ubuntu` session for an account without a session of its own (the
# gate account, every account the first-boot wizard makes). With the file
# renamed, GDM fell back to the first greeter session instead, whose
# `gnome-session` the content launcher resolves to the runtime's GNOME login
# session (run 48222990351: "gnome-content-launch: 58: exec:
# /snap/bin/gnome-desktop-runtime.ubuntu-desktop-session: Permission
# denied" for the gate account). Exec is the shim by its absolute path, as
# in the GNOME file. No X-GDM-SessionRegisters: these sessions do not
# register with GDM, so gdm-wayland-session registers them.
if [ -f /usr/share/snapper/session ]; then
	read -r session_cmd session_type </usr/share/snapper/session
	grep -q 'exec /usr/bin/core-desktop-session-wrapper.sh ubuntu-desktop-session ubuntu:GNOME' /usr/bin/gnome-session
	# The shim also marks the document portal unavailable for the session
	# (snapd's `snap run` skips GetMountPoint when
	# $XDG_RUNTIME_DIR/.portals-unavailable exists). The only portal is the
	# GNOME session snap's, which waits for data that only a GNOME session
	# sets up, and `snap run` of the session snap waited on it for good
	# (run 48313815914: /snap/bin/tuna-desktop-session still running after
	# 20 minutes, xdg-document-portal "Timed out waiting for content-snap
	# image data setup" and restarting). The write is in a subshell: in sh a
	# failed redirection of `:` ends the shell, and that ended the session
	# (run 48337715471: "cannot create /run/user/1000/.portals-unavailable:
	# Permission denied" under the gdm profile, which now allows it below).
	sed -i "s|exec /usr/bin/core-desktop-session-wrapper.sh ubuntu-desktop-session ubuntu:GNOME|(: >\"/run/user/\$(id -u)/.portals-unavailable\") 2>/dev/null \|\| :; exec /usr/bin/core-desktop-session-wrapper.sh ${session_cmd} ${session_type}|" /usr/bin/gnome-session
	grep -q '.portals-unavailable' /usr/bin/gnome-session
	cat /usr/bin/gnome-session
	rm -f /usr/share/wayland-sessions/ubuntu.desktop /usr/share/wayland-sessions/ubuntu-desktop-session.desktop \
		/usr/share/wayland-sessions/plasma-desktop-session.desktop
	cat >/usr/share/wayland-sessions/ubuntu.desktop <<EOF
[Desktop Entry]
Name=${session_type} (confined)
Comment=This session logs you into ${session_type}
Exec=/usr/bin/gnome-session --session=ubuntu
TryExec=/snap/bin/${session_cmd}
Type=Application
DesktopNames=${session_type}
EOF
	ls -la /usr/share/wayland-sessions
	# gdm-wayland-session registers a session that does not register itself,
	# and both it and gdm3 run under the base's `gdm` AppArmor profile,
	# which takes RegisterSession only from unconfined callers and GNOME
	# Shell (run 48302589823: "Could not register session: ... An AppArmor
	# policy prevents this sender from sending this message"; the session
	# then ended). These rules let gdm register with itself, and let gdm
	# stop the session snap as it stops the GNOME one.
	for profile in /etc/apparmor.d/gdm /usr/share/factory/writable/system-data/etc/apparmor.d/gdm; do
		[ -f "$profile" ] || continue
		[ "$(tail -n1 "$profile")" = "}" ]
		sed -i '$d' "$profile"
		cat >>"$profile" <<EOF
  # snapper: in-house session ${session_cmd} (snapper/bootcify.sh)
  dbus (send) bus=system path=/org/gnome/DisplayManager/Manager interface=org.gnome.DisplayManager.Manager member={RegisterSession,RegisterDisplay} peer=(label=gdm),
  dbus (receive) bus=system path=/org/gnome/DisplayManager/Manager interface=org.gnome.DisplayManager.Manager member={RegisterSession,RegisterDisplay} peer=(label=gdm),
  signal (send) set=(term) peer=snap.${session_cmd}.*,
  owner /run/user/[0-9]*/.portals-unavailable w,
}
EOF
		tail -6 "$profile"
	done
fi

# ── Display of the store apps ────────────────────────────────────────────────
# The base's session wrapper links /run/user/<uid>/wayland-0 to a socket of the
# same name in the session snap's directory. Not every compositor uses that
# name; snapper-link-wayland links the socket that the session makes (#6005).
# The wrapper execs the session, so $$ is the session's process.
wrapper=/usr/bin/core-desktop-session-wrapper.sh
grep -qxF 'ln -sf "snap.$snap_name/wayland-0" $XDG_RUNTIME_DIR/wayland-0' "$wrapper"
sed -i '/^ln -sf "snap\.$snap_name\/wayland-0" /a\
wayland_marker="$(mktemp "$XDG_RUNTIME_DIR/.snapper-wayland.XXXXXX")"\
/usr/libexec/snapper-link-wayland "$XDG_RUNTIME_DIR" "$snap_name" "$$" "$wayland_marker" \&' "$wrapper"
grep -q '^/usr/libexec/snapper-link-wayland .* &$' "$wrapper"
tail -8 "$wrapper"

# ── KDE accent ───────────────────────────────────────────────────────────────
# Plasma reads /etc/xdg/kdeglobals through XDG_CONFIG_DIRS; the accent comes
# from the config (snapper/branding.py).
if [ "$DESKTOP" = kde ] && [ -f /usr/share/snapper/kdeglobals ]; then
	mkdir -p /etc/xdg
	if [ -f /etc/xdg/kdeglobals ] && grep -q '^\[General\]' /etc/xdg/kdeglobals; then
		sed -i '/^AccentColor=/d' /etc/xdg/kdeglobals
		sed -i "/^\[General\]/a $(sed -n 's/^AccentColor=/AccentColor=/p' /usr/share/snapper/kdeglobals)" /etc/xdg/kdeglobals
	else
		cat /usr/share/snapper/kdeglobals >>/etc/xdg/kdeglobals
	fi
	cat /etc/xdg/kdeglobals
fi

# ── Gate account and serial report ───────────────────────────────────────────
# Upstream build.sh --user gate --autologin put `gate` in extrausers for the
# gate image. The release image has no account and no serial report.
grep -h '^gate:' /etc/passwd /var/lib/extrausers/passwd 2>/dev/null || true
grep -i -E 'autologin|initialsetup' /etc/gdm3/custom.conf 2>/dev/null || true
if [ "$VARIANT" = gate ]; then
	# SDDM reads /etc/sddm.conf after /etc/sddm.conf.d, so the gate account's
	# autologin there beat the medium's live account (run 47183195107: the
	# live boot logged in `gate`). It moves to the first drop-in, which the
	# medium's drop-in overrides, as on an image without a gate account.
	sddm_conf="$(readlink -f /etc/sddm.conf 2>/dev/null || true)"
	if [ -n "$sddm_conf" ] && [ -f "$sddm_conf" ] && grep -q '^\[Autologin\]' "$sddm_conf"; then
		mkdir -p /etc/sddm.conf.d
		awk '/^\[/{in_al=($0=="[Autologin]")} in_al' "$sddm_conf" >/etc/sddm.conf.d/00-snapper-gate.conf
		awk '/^\[/{in_al=($0=="[Autologin]")} !in_al' "$sddm_conf" >"$sddm_conf.new"
		mv "$sddm_conf.new" "$sddm_conf"
		cat /etc/sddm.conf.d/00-snapper-gate.conf
	fi
	mkdir -p /etc/systemd/system/timers.target.wants
	ln -sf /usr/lib/systemd/system/snapper-report.timer /etc/systemd/system/timers.target.wants/snapper-report.timer
	# The lifecycle test (snapper/ci.sh lifecycle) drives the VM over SSH
	# as `gate` and pulls the next image from a plain-HTTP registry on the
	# runner (10.0.2.2 from inside QEMU user networking).
	mkdir -p /etc/sudoers.d /etc/containers/registries.conf.d
	echo 'gate ALL=(ALL) NOPASSWD: ALL' >/etc/sudoers.d/90-snapper-gate
	chmod 0440 /etc/sudoers.d/90-snapper-gate
	printf '[[registry]]\nlocation = "10.0.2.2:5000"\ninsecure = true\n' \
		>/etc/containers/registries.conf.d/90-snapper-lifecycle.conf
else
	rm -f /usr/libexec/snapper-report /usr/libexec/snapper-session-denials \
		/usr/lib/systemd/system/snapper-report.service \
		/usr/lib/systemd/system/snapper-report.timer
	if grep -q '^gate:' /etc/passwd /var/lib/extrausers/passwd 2>/dev/null; then
		echo "release image must not carry the gate account" >&2
		exit 1
	fi
fi

# ── Installer medium (dormant) ───────────────────────────────────────────────
# The live units of installer-medium/live (Containerfile COPY), enabled as
# Containerfile.live enables them. Each one has
# ConditionKernelCommandLine=tunaos.live, so an installed system runs none.
chmod 0755 /usr/libexec/medium-live-setup /usr/libexec/medium-install-post /usr/libexec/medium-install-post.d/* \
	/usr/libexec/medium-fishermand /usr/libexec/medium-live-gdm-session /usr/libexec/medium-live-session-focus
# The four installer-daemon sockets too: without them fishermand never ran and
# gnome-setup found no disks ("Failed to fetch candidate devices ... No such
# file or directory", run 47550213906).
for pair in medium-live-setup.service:graphical.target medium-live-session-focus.service:graphical.target \
	medium-e2e-ssh.service:multi-user.target fishermand-sysinstall.socket:sockets.target \
	fishermand-cryptenroll.socket:sockets.target fishermand-shutdown.socket:sockets.target \
	fishermand-fisherman.socket:sockets.target; do
	test -f "/usr/lib/systemd/system/${pair%%:*}"
	mkdir -p "/usr/lib/systemd/system/${pair##*:}.wants"
	ln -sf "../${pair%%:*}" "/usr/lib/systemd/system/${pair##*:}.wants/${pair%%:*}"
done
test -x /usr/libexec/fishermand
# medium-live-setup gives the live account /var/home/liveuser, the path of
# an ostree root. snapd runs snaps only for homes under /home (or its
# `homedirs`), so the live session never started (run 47182837474: "GdmDisplay:
# Session never registered"). On Snapper /home is /var/home bound over a real
# directory, so the same home is /home/liveuser; a live-setup hook says so.
# (homedirs=/var/home does not work: snap-confine cannot create /var/home in
# the base snap, run 47193325313.)
mkdir -p /usr/lib/medium-live/live-setup.d
printf '#!/bin/sh\n# Snapper: the live account home under /home (see snapper/bootcify.sh).\nusermod -d "/home/$1" "$1"\n' \
	>/usr/lib/medium-live/live-setup.d/05-snapper-home
chmod 0755 /usr/lib/medium-live/live-setup.d/05-snapper-home
# The desktop of this image, which medium-live-gdm-session reads (a medium's
# install-frontend.sh writes it on the other variants; run 47166043957:
# "No such file or directory: '/usr/lib/medium-live/desktop'").
mkdir -p /usr/lib/medium-live
printf '%s\n' "$DESKTOP" >/usr/lib/medium-live/desktop
grep -q 'ConditionKernelCommandLine=tunaos.live' /usr/lib/systemd/system/medium-live-setup.service
command -v python3
command -v bootctl
# The frontend's GTK data (medium payload): compiled schemas and loader caches.
if command -v glib-compile-schemas >/dev/null; then
	LD_LIBRARY_PATH=/usr/lib/snapper-medium/lib glib-compile-schemas /usr/share/glib-2.0/schemas
fi
case "$(uname -m)" in
x86_64) TRIPLET=x86_64-linux-gnu ;;
aarch64) TRIPLET=aarch64-linux-gnu ;;
*)
	echo "bootcify: unsupported architecture $(uname -m)" >&2
	exit 1
	;;
esac
q="/usr/lib/${TRIPLET}/gdk-pixbuf-2.0/gdk-pixbuf-query-loaders"
if [ -x "$q" ]; then
	mkdir -p "/usr/lib/${TRIPLET}/gdk-pixbuf-2.0/2.10.0"
	LD_LIBRARY_PATH=/usr/lib/snapper-medium/lib "$q" --update-cache || echo "pixbuf loader cache not updated" >&2
fi
# The GNOME frontend's live-settings hook compiles a dconf database with the
# host dconf. On Snapper /usr/bin/dconf runs from a content snap and is not
# available to a system unit (run 47207388589: "content executable is
# unavailable: /snap/gnome-desktop-runtime/current/usr/bin/dconf"), and the
# confined session reads its own dconf database anyway. The hook keeps its
# first effect, the gnome-initial-setup stamp, and no longer fails the setup.
if [ -f /usr/lib/medium-live/live-setup.d/40-gnome-live-settings ]; then
	cat >/usr/lib/medium-live/live-setup.d/40-gnome-live-settings <<'HOOK'
#!/bin/sh
# Snapper version (see snapper/bootcify.sh): no host dconf in a snap session.
user="$1"
home="$(getent passwd "$user" | cut -d: -f6)"
group="$(id -gn "$user")"
install -d -m 0700 -o "$user" -g "$group" "$home/.config"
printf 'yes\n' >"$home/.config/gnome-initial-setup-done"
chown "$user:$group" "$home/.config/gnome-initial-setup-done"
echo "40-gnome-live-settings (snapper): gnome-initial-setup-done written; GNOME session defaults kept"
HOOK
	chmod 0755 /usr/lib/medium-live/live-setup.d/40-gnome-live-settings
fi
if [ -f /usr/lib/systemd/user/snapper-live-installer.service ]; then
	grep -q 'ConditionKernelCommandLine=tunaos.live' /usr/lib/systemd/user/snapper-live-installer.service
	LD_LIBRARY_PATH=/usr/lib/snapper-medium/lib ldd /usr/bin/gnome-setup >/tmp/gnome-setup.ldd 2>&1 || true
	if grep -q 'not found' /tmp/gnome-setup.ldd; then
		cat /tmp/gnome-setup.ldd
		echo "gnome-setup: libraries missing from the image" >&2
		exit 1
	fi
	ls -la /usr/libexec/fishermand
	# The e2e's guest AT-SPI script imports Atspi with this environment.
	(
		set -a
		# shellcheck disable=SC1091 # generated during medium-payload build
		. /usr/share/medium-live/guest-python.env
		set +a
		python3 -c 'import gi; gi.require_version("Atspi", "2.0"); from gi.repository import Atspi; print("guest python: Atspi typelib loads")'
	)
fi

# ── Units ────────────────────────────────────────────────────────────────────
mkdir -p /etc/systemd/system/local-fs.target.wants /etc/systemd/system/timers.target.wants
ln -sf /usr/lib/systemd/system/snap.mount /etc/systemd/system/local-fs.target.wants/snap.mount
ln -sf '/usr/lib/systemd/system/usr-share-polkit\x2d1-actions.mount' '/etc/systemd/system/local-fs.target.wants/usr-share-polkit\x2d1-actions.mount'
ls -la /etc/systemd/system/display-manager.service /usr/lib/systemd/system/display-manager.service 2>&1 || true
find /usr/lib/systemd/system -maxdepth 1 \( -name '*core*' -o -name '*writable*' -o -name '*seed*' -o -name 'gdm*' -o -name 'sddm*' \) | sort

# bootc reads the container signature policy before it pulls an update.
# The base has none; this is the default policy of containers-common.
if [ ! -e /etc/containers/policy.json ]; then
	mkdir -p /etc/containers
	printf '{\n  "default": [{"type": "insecureAcceptAnything"}],\n  "transports": {"docker-daemon": {"": [{"type": "insecureAcceptAnything"}]}}\n}\n' \
		>/etc/containers/policy.json
fi
# The generation the lifecycle test reads: "base" here; the next image of
# the test writes "next".
mkdir -p /usr/share/snapper
echo base >/usr/share/snapper/generation
ls -la /usr/lib/systemd/system/ssh* /etc/systemd/system/*/ssh* 2>&1 | head -10 || true

rm -f /etc/machine-id
: >/etc/machine-id
