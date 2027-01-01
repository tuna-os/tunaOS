#!/usr/bin/env bats
# Unit tests for installer-medium/frontends/{kde,cosmic,niri,xfce,pantheon}/
# and rune/ (tunaOS#4905, ADR 0018): our installers on Rune. No root, no
# network, no build: a fake payload stands in for what rune/build.sh makes.

REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
FE="${REPO_ROOT}/installer-medium/frontends"
RUNE="${FE}/rune"
DESKTOPS="kde cosmic niri xfce pantheon"

setup() {
	WORK="${BATS_TEST_TMPDIR}"
	LOG="${WORK}/calls.log"
	: >"${LOG}"
	# Recording shims for the boot hooks.
	SHIMS="${WORK}/shims"
	mkdir -p "${SHIMS}"
	# What build-frontend.sh leaves for each desktop.
	MEDIUM_PAYLOAD="${WORK}/payload"
	export MEDIUM_PAYLOAD
	for d in ${DESKTOPS}; do
		mkdir -p "${MEDIUM_PAYLOAD}/${d}-rune/usr/bin"
		printf '#!/bin/sh\necho "%s LANG=$LANG"\n' "${d}" >"${MEDIUM_PAYLOAD}/${d}-rune/usr/bin/bootc-installer-${d}"
		chmod +x "${MEDIUM_PAYLOAD}/${d}-rune/usr/bin/bootc-installer-${d}"
	done
}

tree_hash() { tar -C "$1" -cf - . | sha256sum; }

@test "the pin is one full commit of tuna-os/installer" {
	grep -qx 'INSTALLER_REPO=https://github.com/tuna-os/installer.git' "${RUNE}/PIN"
	grep -qE '^INSTALLER_PIN=[0-9a-f]{40}$' "${RUNE}/PIN"
	[ "$(grep -c '^INSTALLER_PIN=' "${RUNE}/PIN")" -eq 1 ]
}

@test "each desktop builds its own installer through the shared recipe" {
	mkdir -p "${WORK}/fe/rune"
	printf '#!/bin/sh\necho "$@"\n' >"${WORK}/fe/rune/build.sh"
	chmod +x "${WORK}/fe/rune/build.sh"
	for d in gnome ${DESKTOPS}; do
		install -D "${FE}/${d}/build.sh" "${WORK}/fe/${d}/build.sh"
		run env -u MEDIUM_GNOME_FRONTEND "${WORK}/fe/${d}/build.sh" /out
		[ "$status" -eq 0 ]
		[ "$output" = "${d} /out" ]
	done
	run "${RUNE}/build.sh" tuna "${WORK}/out"
	[ "$status" -ne 0 ]
	[[ $output == *"no installer on Rune for 'tuna'"* ]]
}

@test "a program that needs a newer glibc than the oldest cell is refused" {
	mkdir -p "${WORK}/bin"
	symbols() {
		printf '#!/bin/sh\ncat <<EOF\n0 DF *UND* 0 (GLIBC_2.9) a\n0 DF *UND* 0 (GLIBC_%s) b\nEOF\n' "$1" >"${WORK}/bin/objdump"
		chmod +x "${WORK}/bin/objdump"
	}
	symbols 2.39
	PATH="${WORK}/bin:${PATH}" run "${RUNE}/check-glibc" /program
	[ "$status" -eq 0 ]
	symbols 2.42
	PATH="${WORK}/bin:${PATH}" run "${RUNE}/check-glibc" /program
	[ "$status" -ne 0 ]
	[[ $output == *"needs glibc 2.42"* ]]
	# A payload of one image only, such as Snapper's, has that image's limit.
	PATH="${WORK}/bin:${PATH}" MEDIUM_OLDEST_GLIBC=2.43 run "${RUNE}/check-glibc" /program
	[ "$status" -eq 0 ]
	printf '#!/bin/sh\n' >"${WORK}/bin/objdump"
	PATH="${WORK}/bin:${PATH}" run "${RUNE}/check-glibc" /program
	[ "$status" -ne 0 ]
}

@test "a desktop with no built installer is refused" {
	mkdir -p "${WORK}/root"
	rm "${MEDIUM_PAYLOAD}/kde-rune/usr/bin/bootc-installer-kde"
	run "${FE}/install-frontend.sh" kde "${WORK}/root"
	[ "$status" -ne 0 ]
	[[ $output == *"no built kde-rune"* ]]
}

@test "the launcher starts the installer of the desktop with the live language" {
	for d in ${DESKTOPS}; do
		stage "$d"
		mkdir -p "${WORK}/etc"
		printf 'LANG=de_DE.UTF-8\n' >"${WORK}/etc/locale.conf"
		sed "s|/usr/|${STAGE}/usr/|g" "${STAGE}/usr/libexec/medium-live-rune" >"${WORK}/launch"
		LANG="" MEDIUM_LIVE_ROOT="${WORK}" run bash "${WORK}/launch"
		[ "$status" -eq 0 ]
		[ "$output" = "${d} LANG=de_DE.UTF-8" ]
	done
}

@test "the desktop entry names the window of the installer" {
	for pair in kde:InstallerKde cosmic:InstallerCosmic niri:InstallerNiri xfce:InstallerXfce pantheon:InstallerPantheon; do
		stage "${pair%%:*}"
		app="org.tunaos.${pair##*:}"
		grep -qx "StartupWMClass=${app}" "${STAGE}/usr/share/applications/${app}.desktop"
		[ -f "${STAGE}/usr/share/icons/hicolor/scalable/apps/${app}.svg" ]
	done
}

@test "xdg autostart runs the launcher and carries no OnlyShowIn" {
	for d in ${DESKTOPS}; do
		stage "$d"
		f="${STAGE}/etc/xdg/autostart/org.tunaos.installer-live.desktop"
		if [ "$d" = pantheon ]; then
			grep -qE '^Exec=/usr/libexec/medium-live-installer +-- /usr/libexec/medium-live-installer-pantheon$' "$f"
			grep -q '^exec /usr/libexec/medium-live-rune ' "${STAGE}/usr/libexec/medium-live-installer-pantheon"
		else
			grep -qE '^Exec=/usr/libexec/medium-live-installer +(--once )?-- /usr/libexec/medium-live-rune$' "$f"
		fi
		run grep -q OnlyShowIn "$f"
		[ "$status" -ne 0 ]
		[ "$d" != kde ] || grep -qx 'X-KDE-autostart-phase=2' "$f"
	done
}

# --- the account step of the image recipe -----------------------------------

# account DESKTOP: run live-account-step.sh against the root A.
account() {
	A="${WORK}/account"
	mkdir -p "${A}/usr/lib/medium-live" "${A}/etc/bootc-installer"
	echo "$1" >"${A}/usr/lib/medium-live/desktop"
	ACCOUNT_ROOT="${A}" run sh "${REPO_ROOT}/installer-medium/live-account-step.sh"
}

has_user() {
	python3 -c 'import json, sys; sys.exit("user" not in json.load(open(sys.argv[1]))["steps"])' "${A}/etc/bootc-installer/recipe.json"
}

@test "the installer asks for an account where no first boot makes one" {
	for d in kde cosmic niri xfce; do
		install -D -m 0644 "${REPO_ROOT}/system_files/etc/bootc-installer/recipe.json" "${WORK}/account/etc/bootc-installer/recipe.json"
		account "$d"
		[ "$status" -eq 0 ]
		has_user
		before="$(sha256sum <"${A}/etc/bootc-installer/recipe.json")"
		account "$d"
		[ "$status" -eq 0 ]
		[ "$(sha256sum <"${A}/etc/bootc-installer/recipe.json")" = "${before}" ]
	done
	for d in gnome tuna pantheon; do
		install -D -m 0644 "${REPO_ROOT}/system_files/etc/bootc-installer/recipe.json" "${WORK}/account/etc/bootc-installer/recipe.json"
		account "$d"
		[ "$status" -eq 0 ]
		run has_user
		[ "$status" -ne 0 ]
	done
}

@test "an image with no recipe passes, an unknown desktop does not" {
	account kde
	[ "$status" -eq 0 ]
	[ ! -e "${A}/etc/bootc-installer/recipe.json" ]
	account plasma
	[ "$status" -ne 0 ]
}

# --- live session: dispatcher contract and the boot hooks --------------------
#
# stage DESKTOP: run the dispatcher into a plain scratch root, as the payload
# stage of Containerfile.live does. Sets STAGE.
stage() {
	STAGE="${WORK}/stage-$1"
	mkdir -p "${STAGE}"
	run "${FE}/install-frontend.sh" "$1" "${STAGE}"
	[ "$status" -eq 0 ] || {
		echo "$output" >&2
		false
	}
}

# image DM_UNIT EXECSTART: a root that starts DM_UNIT through the alias, laid
# out as the published images are. Sets R.
image() {
	R="${WORK}/image"
	rm -rf "${R}"
	mkdir -p "${R}/etc/systemd/system/graphical.target.wants" "${R}/usr/lib/systemd/system" \
		"${R}/usr/bin" "${R}/etc/greetd" "${R}/etc/pam.d" "${R}/var/home/liveuser"
	printf '[Service]\nExecStart=%s\n' "$2" >"${R}/usr/lib/systemd/system/$1"
	ln -s "/usr/lib/systemd/system/$1" "${R}/etc/systemd/system/display-manager.service"
	: >"${R}/etc/pam.d/greetd"
	: >"${R}/etc/pam.d/greetd-greeter"
}

have() {
	local b
	for b in "$@"; do
		printf '#!/bin/sh\n' >"${R}/usr/bin/${b}"
		chmod +x "${R}/usr/bin/${b}"
	done
}

# hook DESKTOP: run the staged boot hook against R for liveuser.
hook() {
	MEDIUM_LIVE_ROOT="${R}" MEDIUM_LIVE_HOME=/var/home/liveuser \
		MEDIUM_LIVE_LIB="${STAGE}/usr/lib/medium-live/greeter.sh" \
		PATH="${SHIMS}:${PATH}" run "${STAGE}/usr/lib/medium-live/live-setup.d/50-$1-session" liveuser
}

toml_ok() {
	python3 -c 'import sys, tomllib; c = tomllib.load(open(sys.argv[1], "rb")); assert c["initial_session"]["user"] == "liveuser" and c["general"]["source_profile"] is False' "$1"
}

@test "the dispatcher accepts every native desktop in a plain staging root" {
	for d in ${DESKTOPS}; do
		stage "$d"
		[[ $output == *"install-frontend: ${d} ready"* ]]
		[ "$(cat "${STAGE}/usr/share/medium-live/stamp.d/${d}")" = native ]
		list="${STAGE}/usr/share/medium-live/payload.d/${d}.list"
		grep -qx /etc/xdg/autostart/org.tunaos.installer-live.desktop "${list}"
		grep -qx /usr/libexec/medium-live-installer "${list}"
		grep -qx "/usr/bin/bootc-installer-${d}" "${list}"
		grep -qx /usr/libexec/medium-live-rune "${list}"
		[ "$(sort -u "${list}" | wc -l)" -eq "$(wc -l <"${list}")" ]
	done
}

@test "cosmic, niri and xfce stage a boot hook; the build writes no greeter or niri config" {
	for d in cosmic niri xfce; do
		stage "$d"
		[ -x "${STAGE}/usr/lib/medium-live/live-setup.d/50-${d}-session" ]
		cmp "${FE}/live-greeter.sh" "${STAGE}/usr/lib/medium-live/greeter.sh"
		grep -qx "/usr/lib/medium-live/live-setup.d/50-${d}-session" "${STAGE}/usr/share/medium-live/payload.d/${d}.list"
		grep -qx /usr/lib/medium-live/greeter.sh "${STAGE}/usr/share/medium-live/payload.d/${d}.list"
		run find "${STAGE}" \( -path '*/greetd/*' -o -path '*/lightdm/*' -o -name config.kdl -o -path '*/pam.d/*' \)
		[ -z "$output" ]
	done
	# KDE: medium-live-setup owns the SDDM autologin, so there is no hook.
	stage kde
	[ ! -e "${STAGE}/usr/lib/medium-live/live-setup.d" ]
}

@test "cosmic: autologin goes to the file cosmic-greeter.service gives greetd" {
	# bonito:cosmic 6793503c795a: the alias names cosmic-greeter.service and
	# greetd.service is disabled.
	stage cosmic
	image cosmic-greeter.service 'greetd --config /etc/greetd/cosmic-greeter.toml'
	have cosmic-session start-cosmic
	printf '[terminal]\nvt = "1"\n\n[general]\nservice = "cosmic-greeter"\n\n[default_session]\ncommand = "cosmic-greeter-start"\nuser = "cosmic-greeter"\n' >"${R}/etc/greetd/cosmic-greeter.toml"
	printf '[default_session]\ncommand = "agreety --cmd /bin/sh"\nuser = "greetd"\n' >"${R}/etc/greetd/config.toml"
	before="$(sha256sum <"${R}/etc/greetd/config.toml")"
	hook cosmic
	[ "$status" -eq 0 ]
	toml_ok "${R}/etc/greetd/cosmic-greeter.toml"
	[ "$(grep -c 'command = "systemd-cat -t medium-live-session env PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin cosmic-session"' "${R}/etc/greetd/cosmic-greeter.toml")" -eq 2 ]
	run grep -c start-cosmic "${R}/etc/greetd/cosmic-greeter.toml"
	[ "$output" = 0 ]
	[ "$(sha256sum <"${R}/etc/greetd/config.toml")" = "${before}" ]
}

@test "niri: greetd autologin, and the start line once in the config niri loads" {
	# bonito:niri a2dcc3b1d7e3: greetd.service, /usr/share/niri/config.kdl only.
	stage niri
	image greetd.service greetd
	have niri-session
	mkdir -p "${R}/usr/share/niri"
	printf 'spawn-at-startup "waybar"\n' >"${R}/usr/share/niri/config.kdl"
	printf '[general]\nservice = "greetd-spawn"\n\n[default_session]\ncommand = "dms-greeter --command niri"\nuser = "greeter"\n' >"${R}/etc/greetd/config.toml"
	hook niri
	[ "$status" -eq 0 ]
	hook niri
	[ "$status" -eq 0 ]
	toml_ok "${R}/etc/greetd/config.toml"
	grep -q 'usr/bin niri-session"$' "${R}/etc/greetd/config.toml"
	c="${R}/var/home/liveuser/.config/niri/config.kdl"
	grep -qx 'spawn-at-startup "waybar"' "$c"
	[ "$(grep -c 'medium-live-installer' "$c")" -eq 1 ]
	grep -qx 'spawn-at-startup "/usr/libexec/medium-live-installer" "--once" "--" "/usr/libexec/medium-live-rune"' "$c"
	# /usr is read-only on a booted medium: the image default stays as it is.
	[ "$(cat "${R}/usr/share/niri/config.kdl")" = 'spawn-at-startup "waybar"' ]
	grep -q -- ' --once -- /usr/libexec/medium-live-rune$' "${STAGE}/etc/xdg/autostart/org.tunaos.installer-live.desktop"
}

@test "niri: a user config from /etc/skel is kept and gets the line" {
	stage niri
	image greetd.service greetd
	have niri-session
	mkdir -p "${R}/var/home/liveuser/.config/niri" "${R}/usr/share/niri"
	printf '// from skel\n' >"${R}/var/home/liveuser/.config/niri/config.kdl"
	printf '// image default\n' >"${R}/usr/share/niri/config.kdl"
	hook niri
	[ "$status" -eq 0 ]
	grep -qx '// from skel' "${R}/var/home/liveuser/.config/niri/config.kdl"
	grep -q medium-live-installer "${R}/var/home/liveuser/.config/niri/config.kdl"
	[ "$(cat "${R}/usr/share/niri/config.kdl")" = '// image default' ]
}

@test "niri: the live config gets a screen reader key, once" {
	# The image default has no binds block (system_files/usr/share/niri/config.kdl).
	stage niri
	image greetd.service greetd
	have niri-session
	mkdir -p "${R}/usr/share/niri"
	printf 'spawn-at-startup "waybar"\n' >"${R}/usr/share/niri/config.kdl"
	hook niri
	[ "$status" -eq 0 ]
	hook niri
	[ "$status" -eq 0 ]
	c="${R}/var/home/liveuser/.config/niri/config.kdl"
	[ "$(grep -c '^binds {' "$c")" -eq 1 ]
	[ "$(grep -c 'Super+Alt+S' "$c")" -eq 1 ]
	grep -q '"pkill -x orca || exec orca"; }$' "$c"
}

@test "niri: the live config skips the startup hotkey overlay, once" {
	stage niri
	image greetd.service greetd
	have niri-session
	mkdir -p "${R}/usr/share/niri"
	printf 'spawn-at-startup "waybar"\n' >"${R}/usr/share/niri/config.kdl"
	hook niri
	[ "$status" -eq 0 ]
	hook niri
	[ "$status" -eq 0 ]
	c="${R}/var/home/liveuser/.config/niri/config.kdl"
	[ "$(grep -c '^hotkey-overlay {' "$c")" -eq 1 ]
	[ "$(grep -A1 '^hotkey-overlay {' "$c" | grep -c 'skip-at-startup')" -eq 1 ]
}

@test "niri: the live user gets no DMS welcome window" {
	# DMS opened "Welcome to Dux Modular Shell" over the installer (medium 45941517103).
	stage niri
	image greetd.service greetd
	have niri-session
	mkdir -p "${R}/usr/share/niri"
	printf 'spawn-at-startup "waybar"\n' >"${R}/usr/share/niri/config.kdl"
	hook niri
	[ "$status" -eq 0 ]
	[ -f "${R}/var/home/liveuser/.config/DankMaterialShell/.firstlaunch" ]
	[ -f "${R}/var/home/liveuser/.config/dms/.firstlaunch" ]
}

@test "niri: the live user gets the image's DMS changelog marker" {
	# DMS 2.1 opened "What's New" over the installer (run 50838111534, #5975).
	stage niri
	image greetd.service greetd
	have niri-session
	mkdir -p "${R}/usr/share/niri" "${R}/etc/skel/.config/dms"
	printf 'spawn-at-startup "waybar"\n' >"${R}/usr/share/niri/config.kdl"
	touch "${R}/etc/skel/.config/dms/.changelog-2.1"
	hook niri
	[ "$status" -eq 0 ]
	[ -f "${R}/var/home/liveuser/.config/dms/.changelog-2.1" ]
}

@test "niri: the installer window opens full screen, no ring or border, one rule" {
	stage niri
	image greetd.service greetd
	have niri-session
	mkdir -p "${R}/usr/share/niri"
	printf 'spawn-at-startup "waybar"\n' >"${R}/usr/share/niri/config.kdl"
	hook niri
	[ "$status" -eq 0 ]
	hook niri
	[ "$status" -eq 0 ]
	c="${R}/var/home/liveuser/.config/niri/config.kdl"
	[ "$(grep -c '^window-rule {' "$c")" -eq 1 ]
	rule="$(sed -n '/^window-rule {/,/^}/p' "$c")"
	grep -qF 'match app-id=r#"^org\.tunaos\.InstallerNiri$"#' <<<"${rule}"
	grep -qx '    open-fullscreen true' <<<"${rule}"
	grep -qx '    focus-ring { off; }' <<<"${rule}"
	grep -qx '    border { off; }' <<<"${rule}"
	[[ ${rule} != *open-maximized* ]]
}

@test "niri: a config with a hotkey-overlay node keeps it" {
	stage niri
	image greetd.service greetd
	have niri-session
	mkdir -p "${R}/var/home/liveuser/.config/niri" "${R}/usr/share/niri"
	printf 'hotkey-overlay {\n    hide-not-bound\n}\n' >"${R}/var/home/liveuser/.config/niri/config.kdl"
	printf '// image default\n' >"${R}/usr/share/niri/config.kdl"
	hook niri
	[ "$status" -eq 0 ]
	c="${R}/var/home/liveuser/.config/niri/config.kdl"
	[ "$(grep -c '^hotkey-overlay' "$c")" -eq 1 ]
	run grep -q 'skip-at-startup' "$c"
	[ "$status" -ne 0 ]
}

@test "niri: a config with a binds block gets the key inside it" {
	stage niri
	image greetd.service greetd
	have niri-session
	mkdir -p "${R}/var/home/liveuser/.config/niri" "${R}/usr/share/niri"
	printf 'binds {\n    Mod+T { spawn "foot"; }\n}\n' >"${R}/var/home/liveuser/.config/niri/config.kdl"
	printf '// image default\n' >"${R}/usr/share/niri/config.kdl"
	hook niri
	[ "$status" -eq 0 ]
	c="${R}/var/home/liveuser/.config/niri/config.kdl"
	[ "$(grep -c '^binds' "$c")" -eq 1 ]
	[ "$(sed -n 2,3p "$c" | grep -c 'screen reader\|Super+Alt+S')" -eq 2 ]
	grep -q 'Mod+T' "$c"
	[ "$(stat -c %a "$c")" = 644 ]
}

@test "niri: a config that binds Super+Alt+S keeps its own key" {
	# /etc/niri/config.kdl after tunaOS#5053 carries niri's default binds, and
	# they bind Super+Alt+S to orca. niri refuses a key bound twice in a block.
	stage niri
	image greetd.service greetd
	have niri-session
	mkdir -p "${R}/etc/niri"
	printf 'binds {\n    Super+Alt+S { spawn-sh "pkill orca || exec orca"; }\n}\n' >"${R}/etc/niri/config.kdl"
	hook niri
	[ "$status" -eq 0 ]
	c="${R}/var/home/liveuser/.config/niri/config.kdl"
	[ "$(grep -c 'Super+Alt+S' "$c")" -eq 1 ]
	run grep -q 'live medium only: screen reader' "$c"
	[ "$status" -ne 0 ]
}

@test "niri: no config anywhere stops the boot setup" {
	stage niri
	image greetd.service greetd
	have niri-session
	before="$(tree_hash "${R}")"
	hook niri
	[ "$status" -ne 0 ]
	[[ $output == *"no niri config.kdl"* ]]
	[ "$(tree_hash "${R}")" = "${before}" ]
}

@test "xfce: LightDM autologin into the X11 session the image ships" {
	# bonito:xfce c94c945d8b4c: the alias names lightdm.service, gdm.service
	# is in graphical.target.wants, the session is xsessions/xfce.desktop.
	stage xfce
	image lightdm.service /usr/sbin/lightdm
	ln -s /usr/lib/systemd/system/gdm.service "${R}/etc/systemd/system/graphical.target.wants/gdm.service"
	mkdir -p "${R}/usr/share/xsessions"
	: >"${R}/usr/share/xsessions/xfce.desktop"
	printf '#!/bin/sh\necho "$0 $*" >>"%s"\n' "${LOG}" >"${SHIMS}/groupadd"
	cp "${SHIMS}/groupadd" "${SHIMS}/usermod"
	chmod +x "${SHIMS}/groupadd" "${SHIMS}/usermod"
	hook xfce
	[ "$status" -eq 0 ]
	[[ $output == *"WARNING: graphical.target also wants gdm.service"* ]]
	f="${R}/etc/lightdm/lightdm.conf.d/90-medium-live-autologin.conf"
	grep -qx 'autologin-user=liveuser' "$f"
	grep -qx 'autologin-session=xfce' "$f"
	grep -q 'usermod -aG autologin liveuser' "${LOG}"
	# greetd is installed but is not the display manager: leave it alone.
	[ ! -e "${R}/etc/greetd/config.toml" ]
}

@test "xfce: the display of the live session stays on" {
	# Run 45681331980 (usb-stuck.png): off after 15 minutes, the default of
	# xfce4-power-manager. Falsification: each check fails without the block.
	stage xfce
	image lightdm.service /usr/sbin/lightdm
	mkdir -p "${R}/usr/share/xsessions"
	: >"${R}/usr/share/xsessions/xfce.desktop"
	printf '#!/bin/sh\n' >"${SHIMS}/groupadd"
	cp "${SHIMS}/groupadd" "${SHIMS}/usermod"
	chmod +x "${SHIMS}/groupadd" "${SHIMS}/usermod"
	hook xfce
	[ "$status" -eq 0 ]
	d="${R}/var/home/liveuser/.config/xfce4/xfconf/xfce-perchannel-xml"
	python3 - "$d" <<'PY'
import sys
import xml.etree.ElementTree as ET

def value(channel, *path):
    node = ET.parse(f"{sys.argv[1]}/{channel}.xml").getroot()
    assert node.get("name") == channel
    for name in path:
        node = next(p for p in node.findall("property") if p.get("name") == name)
    return node.get("value")

pm = "xfce4-power-manager"
assert value(pm, pm, "dpms-enabled") == "false"
assert value(pm, pm, "presentation-mode") == "true"
assert value("xfce4-screensaver", "saver", "enabled") == "false"
assert value("xfce4-screensaver", "lock", "enabled") == "false"
PY
	for t in BlankTime StandbyTime SuspendTime OffTime; do
		grep -q "Option \"${t}\" \"0\"" "${R}/etc/X11/xorg.conf.d/90-medium-live-no-blank.conf"
	done
}

@test "xfce: the live desktop shows no volume icons" {
	# Run 45826184478: "root", "3.2 MB Volume", "26 GB Volume" (the medium) and
	# "luks-root" (the target) on the live desktop, both lanes.
	stage xfce
	image lightdm.service /usr/sbin/lightdm
	mkdir -p "${R}/usr/share/xsessions"
	: >"${R}/usr/share/xsessions/xfce.desktop"
	printf '#!/bin/sh\n' >"${SHIMS}/groupadd"
	cp "${SHIMS}/groupadd" "${SHIMS}/usermod"
	chmod +x "${SHIMS}/groupadd" "${SHIMS}/usermod"
	hook xfce
	[ "$status" -eq 0 ]
	f="${R}/var/home/liveuser/.config/xfce4/xfconf/xfce-perchannel-xml/xfce4-desktop.xml"
	python3 - "$f" <<'PY'
import sys
import xml.etree.ElementTree as ET

node = ET.parse(sys.argv[1]).getroot()
assert node.get("name") == "xfce4-desktop"
for name in ("desktop-icons", "file-icons", "show-removable"):
    node = next(p for p in node.findall("property") if p.get("name") == name)
assert node.get("type") == "bool" and node.get("value") == "false"
PY
}

@test "cosmic: the display of the live session stays on" {
	# cosmic-idle has 15 minutes as its default, and an install can be longer.
	stage cosmic
	image greetd.service greetd
	have cosmic-session
	hook cosmic
	[ "$status" -eq 0 ]
	for key in screen_off_time suspend_on_ac_time suspend_on_battery_time; do
		[ "$(cat "${R}/var/home/liveuser/.config/cosmic/com.system76.CosmicIdle/v1/${key}")" = None ]
	done
}

@test "xfce: LightDM with no xfce session file stops the boot setup" {
	stage xfce
	image lightdm.service /usr/sbin/lightdm
	hook xfce
	[ "$status" -ne 0 ]
	[[ $output == *"no xfce session"* ]]
	[ ! -e "${R}/etc/lightdm" ]
}

# xinit: the image has the XFCE xinitrc.
xinit() {
	mkdir -p "${R}/etc/xdg/xfce4"
	printf '#!/bin/sh\n' >"${R}/etc/xdg/xfce4/xinitrc"
}

# launcher: the medium has the session launcher that install.sh staged.
launcher() {
	install -D -m 0755 "${STAGE}/usr/lib/medium-live/xfce-wayland-session" \
		"${R}/usr/lib/medium-live/xfce-wayland-session"
}

@test "xfce: greetd starts the Wayland session through the compositor it finds" {
	stage xfce
	image greetd.service greetd
	have xfwl4 startxfce4
	xinit
	launcher
	hook xfce
	[ "$status" -eq 0 ]
	toml_ok "${R}/etc/greetd/config.toml"
	grep -q 'usr/bin SMITHAY_USE_LEGACY=1 /usr/lib/medium-live/xfce-wayland-session xfwl4"$' "${R}/etc/greetd/config.toml"
	image greetd.service greetd
	have labwc startxfce4
	xinit
	launcher
	hook xfce
	[ "$status" -eq 0 ]
	grep -q 'usr/bin /usr/lib/medium-live/xfce-wayland-session labwc"$' "${R}/etc/greetd/config.toml"
}

@test "xfce: the greetd session has no private session bus (tunaOS#5269)" {
	# A private dbus-daemon runs as unconfined_dbusd_t on EL10, and SELinux
	# stops its exec of at-spi-bus-launcher: no AT-SPI tree (run 46740181395).
	stage xfce
	grep -qx /usr/lib/medium-live/xfce-wayland-session "${STAGE}/usr/share/medium-live/payload.d/xfce.list"
	[ -x "${STAGE}/usr/lib/medium-live/xfce-wayland-session" ]
	image greetd.service greetd
	have xfwl4 startxfce4 dbus-run-session
	xinit
	launcher
	hook xfce
	[ "$status" -eq 0 ]
	run grep -E 'dbus-run-session|dbus-launch|startxfce4' "${R}/etc/greetd/config.toml"
	[ "$status" -ne 0 ]
}

@test "xfce: greetd with no session launcher or no xinitrc stops the boot setup" {
	stage xfce
	image greetd.service greetd
	have xfwl4 startxfce4
	xinit
	hook xfce
	[ "$status" -ne 0 ]
	[[ $output == *"xfce-wayland-session"* ]]
	image greetd.service greetd
	have xfwl4 startxfce4
	launcher
	hook xfce
	[ "$status" -ne 0 ]
	[[ $output == *"xinitrc"* ]]
}

@test "xfce: greetd with no Wayland compositor stops the boot setup" {
	stage xfce
	image greetd.service greetd
	have startxfce4
	xinit
	launcher
	hook xfce
	[ "$status" -ne 0 ]
	[[ $output == *"no Wayland compositor"* ]]
}

@test "an unknown, masked or missing display manager fails; nothing is written" {
	for d in cosmic niri xfce; do
		stage "$d"
		# A display manager with no rule for this desktop (GDM is the trap:
		# AGENTS.md, "A detection default is a silent fallback"). XFCE has a
		# GDM rule since Brussels (a GNOME OS base), so SDDM is its unknown one.
		unknown=gdm.service
		[[ $d != xfce ]] || unknown=sddm.service
		image "${unknown}" "/usr/bin/${unknown%.service}"
		have cosmic-session niri-session startxfce4
		mkdir -p "${R}/usr/share/niri"
		: >"${R}/usr/share/niri/config.kdl"
		before="$(tree_hash "${R}")"
		hook "$d"
		[ "$status" -ne 0 ]
		[[ $output == *"${unknown}"* ]]
		[ "$(tree_hash "${R}")" = "${before}" ]
		# Masked.
		ln -sf /dev/null "${R}/etc/systemd/system/display-manager.service"
		hook "$d"
		[ "$status" -ne 0 ]
		[[ $output == *"masked"* ]]
		# No alias and nothing in graphical.target.wants.
		rm "${R}/etc/systemd/system/display-manager.service"
		hook "$d"
		[ "$status" -ne 0 ]
		[[ $output == *"cannot tell which display manager"* ]]
		# No alias and two candidates.
		: >"${R}/etc/systemd/system/graphical.target.wants/greetd.service"
		: >"${R}/etc/systemd/system/graphical.target.wants/lightdm.service"
		hook "$d"
		[ "$status" -ne 0 ]
		[[ $output == *"cannot tell which display manager"* ]]
	done
}

@test "a display manager with no alias is found in graphical.target.wants" {
	stage cosmic
	image greetd.service greetd
	have cosmic-session
	rm "${R}/etc/systemd/system/display-manager.service"
	: >"${R}/etc/systemd/system/graphical.target.wants/greetd.service"
	hook cosmic
	[ "$status" -eq 0 ]
	toml_ok "${R}/etc/greetd/config.toml"
}

@test "a greetd unit that does not start greetd is refused" {
	stage cosmic
	image cosmic-greeter.service /usr/bin/something-else
	have cosmic-session
	hook cosmic
	[ "$status" -ne 0 ]
	[[ $output == *"does not start greetd"* ]]
}

@test "greetd gets a PAM service only where the image has none" {
	stage cosmic
	image greetd.service greetd
	have cosmic-session
	hook cosmic
	[ ! -s "${R}/etc/pam.d/greetd" ]
	rm "${R}/etc/pam.d/greetd" "${R}/etc/pam.d/greetd-greeter"
	hook cosmic
	[ "$status" -eq 0 ]
	grep -q pam_permit.so "${R}/etc/pam.d/greetd"
	grep -q pam_permit.so "${R}/etc/pam.d/greetd-greeter"
}

@test "launcher --once starts one installer for two start paths" {
	printf 'root=x tunaos.live\n' >"${WORK}/cmdline"
	mkdir -p "${WORK}/run"
	L="${FE}/medium-live-installer"
	MEDIUM_CMDLINE="${WORK}/cmdline" XDG_RUNTIME_DIR="${WORK}/run" "$L" --once -- sh -c "touch '${WORK}/first'; sleep 5" 9>&- 3>&- &
	for _ in $(seq 1 50); do [ -e "${WORK}/first" ] && break || sleep 0.1; done
	[ -e "${WORK}/first" ]
	MEDIUM_CMDLINE="${WORK}/cmdline" XDG_RUNTIME_DIR="${WORK}/run" run "$L" --once -- touch "${WORK}/second"
	[ "$status" -eq 0 ]
	[[ $output == *"already runs"* ]]
	[ ! -e "${WORK}/second" ]
	# Without --once the launcher takes no lock.
	MEDIUM_CMDLINE="${WORK}/cmdline" XDG_RUNTIME_DIR="${WORK}/run" run "$L" -- touch "${WORK}/third"
	[ -e "${WORK}/third" ]
	kill %1 2>/dev/null || true
}

@test "medium-live-setup runs before each display manager it can configure" {
	unit="${REPO_ROOT}/installer-medium/live/usr/lib/systemd/system/medium-live-setup.service"
	grep -qx 'ConditionKernelCommandLine=tunaos.live' "${unit}"
	for u in display-manager gdm sddm lightdm greetd cosmic-greeter; do
		grep -E '^Before=' "${unit}" | grep -qw "${u}.service"
	done
}

@test "nothing bakes the readiness stamp or the EULA" {
	for d in ${DESKTOPS}; do
		stage "$d"
		run find "${STAGE}" \( -name 'tuna-installer-ready' -o -name 'eula.xml' \)
		[ -z "$output" ]
	done
}

@test "xfce: GDM (Brussels) needs an xfwl4 or xfce session; medium-live-setup does the autologin" {
	# brussels:xfce run 45905755933: GDM, no LightDM or greetd; the hook
	# stopped the live setup and GDM started GNOME.
	stage xfce
	image gdm.service /usr/sbin/gdm
	hook xfce
	[ "$status" -ne 0 ]
	[[ $output == *"no xfwl4 or xfce session"* ]]
	mkdir -p "${R}/usr/share/wayland-sessions"
	: >"${R}/usr/share/wayland-sessions/xfwl4.desktop"
	hook xfce
	[ "$status" -eq 0 ]
	[[ $output == *"GDM autologin into /usr/share/wayland-sessions/xfwl4.desktop"* ]]
	[ ! -e "${R}/etc/lightdm" ] && [ ! -e "${R}/etc/greetd/config.toml" ]
}
