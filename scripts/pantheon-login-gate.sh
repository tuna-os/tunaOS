#!/usr/bin/env bash
# Log in at the Pantheon greeter of an already-booted Corral VM, with keys, and
# check that the desktop is up: an active Wayland session of the test user, and
# Gala, Wingpanel and the Dock running in it for PANTHEON_SETTLE seconds.
# scripts/corral-boot-gate.sh runs it with TUNAOS_PANTHEON_LOGIN_CHECK=1.
#
# The VM has one regular account, made by Corral in a throwaway layer. The
# greeter selects it and focuses its password field.
set -euo pipefail

NAME="${1:?usage: $0 <vm-name> <output-dir> <test-user>}"
OUT="${2:?usage: $0 <vm-name> <output-dir> <test-user>}"
TEST_USER="${3:?usage: $0 <vm-name> <output-dir> <test-user>}"
TEST_PASSWORD="${TUNAOS_LOGIN_TEST_PASSWORD:?test password must be set in the environment}"
CORRAL="${CORRAL:-corral}"
RESULT="${OUT}/corral/result.json"
SETTLE="${PANTHEON_SETTLE:-20}"
COMPONENTS="gala io.elementary.wingpanel io.elementary.dock"

SSH_HOST="$(jq -er '.ssh.host | select(length > 0)' "$RESULT")"
SSH_PORT="$(jq -er '.ssh.port | select(. > 0)' "$RESULT")"
SSH_USER="$(jq -er '.ssh.user | select(length > 0)' "$RESULT")"
SSH_IDENTITY="$(jq -er '.ssh.identityFile | select(length > 0)' "$RESULT")"
SSH_OPTS=(-F /dev/null -i "$SSH_IDENTITY" -p "$SSH_PORT" -o BatchMode=yes
	-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=5)
guest() {
	# Only fixed commands and the test user's name reach the guest shell.
	# shellcheck disable=SC2029
	ssh "${SSH_OPTS[@]}" "${SSH_USER}@${SSH_HOST}" "$@"
}

session() {
	guest bash -s -- "$TEST_USER" <<'FIND_SESSION'
for s in $(loginctl list-sessions --no-legend | awk -v u="$1" '$3 == u { print $1 }'); do
	p="$(loginctl show-session "$s" -p Type -p Seat -p Active)"
	if grep -qx Type=wayland <<<"$p" && grep -qx Seat=seat0 <<<"$p" && grep -qx Active=yes <<<"$p"; then
		echo "$s"
		exit 0
	fi
done
exit 1
FIND_SESSION
}

# Prints "<component> <pid>" for each component the test user runs. The pid
# shows a component that crashed and came back.
running() {
	guest bash -s -- "$TEST_USER" "$COMPONENTS" <<'FIND_COMPONENTS'
for c in $2; do
	for pid in $(pgrep -u "$1"); do
		exe="$(readlink "/proc/$pid/exe")" || continue
		if [[ "${exe##*/}" == "$c" ]]; then
			echo "$c $pid"
			break
		fi
	done
done
FIND_COMPONENTS
}

fail() {
	echo "TUNAOS_PANTHEON_LOGIN_FAIL user=${TEST_USER} reason=$1" >&2
	"$CORRAL" screenshot "$NAME" -o "${OUT}/pantheon-login-failed.png" || true
	guest bash -s -- "$TEST_USER" >&2 <<'DIAGNOSTICS' || true
echo "==> sessions"; loginctl list-sessions --no-legend
echo "==> processes of $1"; ps -u "$1" -o pid,etimes,args | cut -c1-160
echo "==> failed user units"
systemctl --machine="$1@.host" --user list-units --state=failed --no-legend 2>&1 | head -n 20
echo "==> LightDM"; tail -n 60 /var/log/lightdm/lightdm.log
echo "==> journal"
journalctl -b --no-pager | grep -Ei 'lightdm|gala|wingpanel|dock|greeter|gnome-session|pam_|coredump' |
	grep -v sshd | tail -n 150
DIAGNOSTICS
	exit 1
}

for _ in $(seq 1 60); do
	guest true >/dev/null 2>&1 && break
	sleep 2
done
guest true || {
	echo "the login gate cannot reach the guest over SSH" >&2
	exit 1
}
if session >/dev/null; then
	echo "the test user has a session before any key was sent" >&2
	exit 1
fi
"$CORRAL" screenshot "$NAME" -o "${OUT}/pantheon-greeter.png" --require-paint

found=""
for attempt in 1 2 3; do
	# Esc and a cleared field, so that a half-typed try does not spoil the next.
	"$CORRAL" key "$NAME" esc
	sleep 2
	# The second try gives the focus back to the field of the card.
	[[ "$attempt" == 1 ]] || "$CORRAL" key "$NAME" tab
	"$CORRAL" type "$NAME" "$TEST_PASSWORD"
	sleep 1
	"$CORRAL" screenshot "$NAME" -o "${OUT}/pantheon-attempt-${attempt}.png" || true
	"$CORRAL" key "$NAME" ret
	for _ in $(seq 1 30); do
		if found="$(session)"; then break 2; fi
		sleep 2
	done
done
[[ -n "$found" ]] || fail no-session

before=""
for _ in $(seq 1 45); do
	before="$(running)"
	[[ "$(wc -l <<<"$before")" -eq "$(wc -w <<<"$COMPONENTS")" ]] && break
	sleep 2
done
for c in $COMPONENTS; do
	grep -q "^${c} " <<<"$before" || fail "missing-${c}"
done
sleep "$SETTLE"
[[ "$(running)" == "$before" ]] || fail restarted
session >/dev/null || fail session-ended

"$CORRAL" screenshot "$NAME" -o "${OUT}/pantheon-logged-in.png" --require-paint
echo "TUNAOS_PANTHEON_LOGIN_OK user=${TEST_USER} session=${found}"
