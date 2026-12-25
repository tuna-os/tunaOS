#!/usr/bin/env bash
# niri branding contract.
#
# WHY NIRI IS DIFFERENT
#
# niri has no desktop-environment theming layer — no look-and-feel package, no
# settings daemon, no wallpaper service of its own. Its branded surfaces are
# exactly three: the greeter, the compositor's default config, and whatever
# draws the background. Each is a plain file, and each is silently optional,
# which is why they need asserting rather than eyeballing.
#
# MEASURED on yellowfin:niri (2026-08-01):
#
#   /etc/greetd/config.toml     present, and it launches:
#       dms-greeter --command niri -C /etc/greetd/niri/config.kdl
#   /etc/greetd/niri/config.kdl  DOES NOT EXIST      <- greeter told to load a
#                                                        config file that is
#                                                        absent
#   /etc/niri/  /usr/share/niri/  DO NOT EXIST       <- no default compositor
#                                                        config ships at all
#   config.kdl anywhere on the image                 <- none found
#   swaybg / swww / wpaperd                          <- none installed
#
# So: the greeter is pointed at a missing file, no default niri config is
# shipped, and nothing capable of drawing a wallpaper is installed. A first
# boot gets whatever niri's built-in defaults are, on a blank background.
#
# The greeter itself IS branded — /usr/share/quickshell/dms-greeter/ ships
# DMSGreeter.qml and a CODENAME file — so this is a case of one surface being
# done and the other two missing, the same partial-application pattern as
# os-release.
#
# WHICH greeter that is, though, is per-base and must not be hardcoded:
#
#   fedora / el10            dms-greeter          (avengemedia/danklinux COPR)
#   opensuse / arch / wolfi  gtkgreet under cage  (greetd-gtkgreet.sh)
#
# so the greeter assertion below is on whatever greetd is configured to exec,
# not on one variant's shell. See the comment at that check for why the stock
# `agreety` config is a restart loop rather than a fallback.
#
# USAGE
#   verify-branding-niri.sh <variant> [--runtime]

set -euo pipefail

variant="${1:?usage: verify-branding-niri.sh <variant> [--runtime]}"
mode="${2:-build}"

marker_emitted=0
trap 'rc=$?; if [[ "$mode" == --runtime && $rc -ne 0 && $marker_emitted -eq 0 ]]; then
	echo "TUNAOS_BRANDING_NIRI_FAIL variant=${variant} reason=early_exit rc=${rc}" | tee /dev/ttyS0 2>/dev/null || true
fi' EXIT

fails=0
fail() {
	echo "  FAIL: $*" >&2
	fails=$((fails + 1))
}
pass() { echo "  ok: $*"; }

echo "== greeter =="
# TUNAOS_GREETD_CONFIG overrides for tests, as TUNAOS_OS_RELEASE does in
# verify-branding.sh.
GREETD="${TUNAOS_GREETD_CONFIG:-/etc/greetd/config.toml}"
if [[ ! -f "$GREETD" ]]; then
	fail "missing ${GREETD} — no greeter configured"
else
	pass "greetd config present"
	# Keep the raw value: the binary greetd execs is argv[0] of this string, so
	# stripping spaces (as this did) makes it impossible to recover.
	raw="$(grep -E '^[[:space:]]*command[[:space:]]*=' "$GREETD" 2>/dev/null | head -1 |
		cut -d= -f2- | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' -e 's/^"//' -e 's/"$//' || true)"
	[[ -n "$raw" ]] && pass "default_session command set" || fail "no default_session command"

	# The -C argument names a config the greeter loads at startup. greetd does
	# not fail loudly when it is missing; the greeter just comes up bare.
	refc="$(grep -oE '\-C +[^" ]+' "$GREETD" 2>/dev/null | head -1 | awk '{print $2}' || true)"
	if [[ -n "$refc" ]]; then
		if [[ -f "$refc" ]]; then
			pass "greeter config ${refc} exists"
		else
			fail "greetd references ${refc} with -C, but that file DOES NOT EXIST"
		fi
	fi

	# THE GREETER GREETD ACTUALLY LAUNCHES MUST BE ON THE IMAGE.
	#
	# This used to assert /usr/share/quickshell/dms-greeter/DMSGreeter.qml
	# unconditionally, which only described the Fedora/EL10 variants. There are
	# three greeters in the tree: dms-greeter (COPR), gtkgreet under cage
	# (build_scripts/desktop/greetd-gtkgreet.sh) and cosmic-greeter, so a
	# hardcoded path reddens every variant that correctly uses a different one.
	# marlin:niri died here on a DMS file it was never meant to have.
	#
	# Checking argv[0] instead covers all three, and catches the sharper bug:
	# greetd's stock config names `agreety`, which on Arch ships in a SEPARATE
	# package (greetd-agreety) that no manifest installed. A config naming an
	# absent binary is not a text prompt, it is greetd exiting and being
	# restarted forever by Restart=always: a black screen with nothing on the
	# console, the same failure greetd-gtkgreet.sh documents at length.
	argv0="${raw%% *}"
	if [[ -z "$argv0" ]]; then
		: # already reported as "no default_session command"
	elif [[ "$argv0" == /* ]]; then
		if [[ -x "$argv0" ]]; then
			pass "greeter command ${argv0} present"
		else
			fail "greetd launches ${argv0}, which is not executable on this image"
		fi
	elif command -v "$argv0" >/dev/null 2>&1; then
		pass "greeter command ${argv0} present"
	else
		fail "greetd launches '${argv0}', which is NOT installed; greetd will restart-loop, not fall back"
	fi

	# agreety is greetd's bundled agetty-lookalike: a text prompt into a bare
	# shell, no session picker and nothing branded. Reaching a login that way
	# means the graphical greeter was never wired up.
	if [[ "${argv0##*/}" == agreety ]]; then
		fail "greetd is still on its stock agreety text prompt; no graphical greeter configured"
	fi

	# The DMS shell, asserted only where greetd is configured to launch it.
	if [[ "$raw" == *dms-greeter* ]]; then
		if [[ -f /usr/share/quickshell/dms-greeter/DMSGreeter.qml ]]; then
			pass "dms-greeter shell present"
		else
			fail "greetd launches dms-greeter but /usr/share/quickshell/dms-greeter/DMSGreeter.qml is missing"
		fi
	fi
fi

echo "== compositor defaults =="
# Without a shipped default, a first-boot user gets niri's upstream built-in
# config: no keybind hints, no branded look, nothing we chose. niri reads
# ~/.config/niri/config.kdl, else /etc/niri/config.kdl; /usr/share/niri is no
# config path. Accepting it was a false pass (tunaOS#5053).
_niri_cfg=""
for _c in /etc/niri/config.kdl /etc/skel/.config/niri/config.kdl; do
	[[ -f "$_c" ]] && _niri_cfg="$_c" && break
done
if [[ -z "$_niri_cfg" ]]; then
	fail "no niri config in /etc/niri or /etc/skel/.config/niri — first login gets niri's built-in default"
elif ! grep -qE '^binds[[:space:]]*\{' "$_niri_cfg"; then
	fail "$_niri_cfg has no binds block — a user has no keys at all"
else
	pass "default niri config ships at $_niri_cfg with binds"
fi
# A key or a startup line whose program is not on the image does nothing, and niri
# says nothing: Super+T named alacritty on seven images without it (published
# images, run 51729036262). spawn-sh lines are shell code and are not read here.
if [[ -n "$_niri_cfg" ]]; then
	_absent="$(grep -vE '^[[:space:]]*//' "$_niri_cfg" |
		grep -oE 'spawn(-at-startup)? "[^"]+"' | cut -d'"' -f2 | sort -u |
		while read -r _cmd; do command -v "$_cmd" >/dev/null 2>&1 || printf '%s ' "$_cmd"; done)"
	if [[ -n "$_absent" ]]; then
		fail "$_niri_cfg starts programs that are not on the image: ${_absent% }"
	else
		pass "every program that $_niri_cfg starts is on the image"
	fi
	# With an error in it niri ignores the whole file: no keys, no DMS lines.
	if _out="$(niri validate -c "$_niri_cfg" 2>&1)"; then
		pass "niri accepts $_niri_cfg"
	else
		fail "niri rejects $_niri_cfg: ${_out}"
	fi
fi
# With DMS installed, DMS is the shell and must start with the session.
if [[ -x /usr/bin/dms && -f /usr/lib/systemd/user/dms.service ]]; then
	if [[ -L /etc/systemd/user/graphical-session.target.wants/dms.service ]] ||
		[[ -L /usr/lib/systemd/user/graphical-session.target.wants/dms.service ]]; then
		pass "dms.service starts with the graphical session"
	else
		fail "dms is installed but dms.service is not enabled — the session has no shell"
	fi
fi

echo "== session registration =="
if [[ -f /usr/share/wayland-sessions/niri.desktop ]]; then
	pass "niri.desktop session file present"
	n="$(grep -E '^Name=' /usr/share/wayland-sessions/niri.desktop 2>/dev/null | head -1 | cut -d= -f2- || true)"
	[[ -n "$n" ]] && pass "session Name=${n}" || fail "niri.desktop has no Name="
else
	fail "missing /usr/share/wayland-sessions/niri.desktop"
fi

echo "== background =="
# niri draws no wallpaper itself. If nothing here can, the desktop is a solid
# colour no matter what artwork the image ships.
found_bg=""
for b in swaybg swww wpaperd hyprpaper; do
	command -v "$b" >/dev/null 2>&1 && found_bg="$b"
done
if [[ -n "$found_bg" ]]; then
	pass "wallpaper daemon available: ${found_bg}"
else
	# DMS draws the session background: niri-system-config.sh starts dms.service in
	# place of swaybg. DMS 2.1 has its UI in /usr/share/quickshell/dms or in a
	# directory that DMS_SHELL_DIR names (wolffish); from 2.2 the packages have it
	# inside /usr/bin/dms, which then loads libdux-qt-runtime. dms-greeter draws only
	# the login screen, but its packages come with the shell.
	if [[ -d /usr/share/quickshell/dms-greeter || -f /usr/share/quickshell/dms/shell.qml ]]; then
		pass "no wallpaper daemon, but dms/quickshell can draw the background"
	elif [[ -x /usr/bin/dms ]] && compgen -G "/usr/lib*/libdux-qt-runtime.so.0" >/dev/null; then
		pass "no wallpaper daemon, but dms has its UI built in and can draw the background"
	else
		fail "no wallpaper daemon (swaybg/swww/wpaperd) and no dms — background will be blank"
	fi
fi
# sailfin compiles the runtime (build_scripts/opensuse/build-dms.sh), so no
# package manager resolves what it links. dms loads it with dlopen, and a missing
# library is then a grey session and no build error.
for _lib in /usr/lib*/libdux-qt-runtime.so.0; do
	[[ -e "$_lib" ]] || continue
	_absent="$(ldd "$_lib" 2>&1 | grep 'not found' || true)"
	if [[ -n "$_absent" ]]; then
		fail "${_lib} does not load: ${_absent}"
	else
		pass "every library of ${_lib} is on the image"
	fi
done

if compgen -G "/usr/share/backgrounds/tunaos*" >/dev/null ||
	compgen -G "/usr/share/backgrounds/*/tunaos*" >/dev/null; then
	pass "TunaOS wallpaper asset present"
else
	fail "no TunaOS wallpaper asset under /usr/share/backgrounds"
fi

echo
if [[ "$fails" -gt 0 ]]; then
	echo "TUNAOS_BRANDING_NIRI_FAIL variant=${variant} failures=${fails}" | tee /dev/ttyS0 2>/dev/null || true
	marker_emitted=1
	exit 1
fi
echo "TUNAOS_BRANDING_NIRI_OK variant=${variant}" | tee /dev/ttyS0 2>/dev/null || true
marker_emitted=1
