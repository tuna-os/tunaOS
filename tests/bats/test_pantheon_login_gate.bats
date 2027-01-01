#!/usr/bin/env bats
#
# scripts/pantheon-login-gate.sh drives a VM through corral and ssh. These
# fakes run the guest scripts here, against fake loginctl, pgrep and readlink,
# so the verdict follows the state of the session.

setup() {
  REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
  SCRIPT="${REPO_ROOT}/scripts/pantheon-login-gate.sh"
  ROOT="${BATS_TEST_TMPDIR}/gate"
  FAKEBIN="${ROOT}/bin"
  OUT="${ROOT}/out"
  export STATE="${ROOT}/state"
  mkdir -p "$STATE" "$FAKEBIN" "${OUT}/corral"
  echo '{"ssh": {"host": "h", "port": 22, "user": "root", "identityFile": "/id"}}' >"${OUT}/corral/result.json"
  export CORRAL="${FAKEBIN}/corral" TUNAOS_LOGIN_TEST_PASSWORD="test-password"
  export PASSWORD_WORKS=1 APPS="gala io.elementary.wingpanel io.elementary.dock"
  stub sleep 'exit 0'
  stub corral '
    case "$1" in
    type) [[ "$3" == test-password ]] && touch "$STATE/typed" ;;
    key) [[ "$3" == ret && -f "$STATE/typed" && "$PASSWORD_WORKS" == 1 ]] && touch "$STATE/in" ;;
    esac
    exit 0'
  # Drops the options and the destination; the rest is the guest command.
  stub ssh 'while [[ "$1" != root@h ]]; do shift; done; shift; exec "$@"'
  stub loginctl '
    [[ -f "$STATE/in" ]] || exit 0
    if [[ "$1" == list-sessions ]]; then echo "4 1000 tester seat0"
    else printf "Type=%s\nSeat=seat0\nActive=yes\n" "${SESSION_TYPE:-wayland}"; fi'
  # One pid for each app; RESTARTS=1 gives new pids at every call.
  stub pgrep '
    n=$(cat "$STATE/n" 2>/dev/null || echo 0); echo $((n + 1)) >"$STATE/n"
    [[ "${RESTARTS:-0}" == 1 ]] || n=0
    i=0; for a in $APPS; do i=$((i + 1)); echo "$((n * 10 + i))"; done'
  stub readlink 'p="${1#/proc/}"; set -- $APPS; i=$(( ${p%/exe} % 10 )); echo "/usr/bin/${!i}"'
  stub journalctl 'exit 0'
  stub systemctl 'exit 0'
  export PATH="${FAKEBIN}:${PATH}"
}

stub() {
  printf '#!/usr/bin/env bash\n%s\n' "$2" >"${FAKEBIN}/$1"
  chmod +x "${FAKEBIN}/$1"
}

@test "a login with the whole desktop running passes" {
  run "$SCRIPT" vm "$OUT" tester
  [ "$status" -eq 0 ]
  [[ "$output" == *"TUNAOS_PANTHEON_LOGIN_OK user=tester session=4"* ]]
}

@test "a greeter that takes no password fails" {
  PASSWORD_WORKS=0 run "$SCRIPT" vm "$OUT" tester
  [ "$status" -eq 1 ]
  [[ "$output" == *"reason=no-session"* ]]
}

@test "an X11 session does not count" {
  SESSION_TYPE=x11 run "$SCRIPT" vm "$OUT" tester
  [ "$status" -eq 1 ]
  [[ "$output" == *"reason=no-session"* ]]
}

@test "a session without the panel fails" {
  APPS="gala io.elementary.dock" run "$SCRIPT" vm "$OUT" tester
  [ "$status" -eq 1 ]
  [[ "$output" == *"reason=missing-io.elementary.wingpanel"* ]]
}

@test "a component that restarts fails" {
  RESTARTS=1 run "$SCRIPT" vm "$OUT" tester
  [ "$status" -eq 1 ]
  [[ "$output" == *"reason=restarted"* ]]
}

@test "a session before any key was sent fails" {
  touch "$STATE/in"
  run "$SCRIPT" vm "$OUT" tester
  [ "$status" -eq 1 ]
  [[ "$output" == *"before any key"* ]]
}
