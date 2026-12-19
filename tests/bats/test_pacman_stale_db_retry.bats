#!/usr/bin/env bats
# install-desktop.sh's pacman stale-sync-db retry (tunaOS#5369).
#
# Arch Linux ARM drops superseded packages from its mirror, so a base image
# whose pacman sync db is older than the mirror 404s on a package the db still
# names: webkitgtk-6.0-2.54.3-1-aarch64. Repeating the identical transaction
# cannot succeed, so the installer refreshes the db and upgrades before one
# retry. This runs the real retry block from install-desktop.sh (extracted,
# not reimplemented) against a stub pacman, asserting:
#   - a first-attempt failure triggers a -Syyu refresh and then retries,
#   - a second-attempt failure propagates (no silent success),
#   - -Syyu is used, not -Sy: a bare -Sy is a partial upgrade on Arch.

REPO_ROOT="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}"
INSTALLER="${REPO_ROOT}/build_scripts/desktop/install-desktop.sh"

setup() {
  BIN="${BATS_TEST_TMPDIR}/bin"
  mkdir -p "$BIN"
  export PACMAN_LOG="${BATS_TEST_TMPDIR}/pacman.log"
  export PACMAN_STATE="${BATS_TEST_TMPDIR}/pacman.state"
  : >"$PACMAN_LOG"
  : >"$PACMAN_STATE"

  RETRY_BLOCK="$(awk '/\t# The sync db baked into the base image/,/^\tfi$/' "$INSTALLER")"
  [[ -n "$RETRY_BLOCK" ]]

  # The first plain install (-S, not -Syyu) exits PACMAN_FAIL_RC; later ones
  # exit 0. That stands in for the mirror catching up after -Syyu.
  cat >"${BIN}/pacman" <<'MOCK'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"$PACMAN_LOG"
case " $* " in
  *" -Syyu "*) exit 0 ;;
  *" -Sy "*) exit 9 ;;
  *)
    count=$(wc -l <"$PACMAN_STATE")
    echo x >>"$PACMAN_STATE"
    if [[ $count -eq 0 ]]; then exit "${PACMAN_FAIL_RC:-1}"; fi
    exit 0
    ;;
esac
MOCK
  chmod +x "${BIN}/pacman"
}

run_retry() {
  # The block is what the installer runs, under the same `set -e` it uses
  # (install-desktop.sh:14).
  PATH="${BIN}:/usr/bin:/bin" PACMAN_FAIL_RC="${1:-1}" \
    run bash -c 'set -xeuo pipefail
      _TD_PKGS=(webkitgtk-6.0)
      '"$RETRY_BLOCK"'
      echo survived'
}

@test "a first-attempt 404 refreshes with -Syyu and retries the install" {
  run_retry 1
  [ "$status" -eq 0 ]
  [[ "$output" == *"refreshing sync db and retrying"* ]]
  [[ "$output" == *"survived"* ]]
  run cat "$PACMAN_LOG"
  [ "${lines[0]}" = "-S --noconfirm --needed webkitgtk-6.0" ]
  [ "${lines[1]}" = "-Syyu --noconfirm" ]
  [ "${lines[2]}" = "-S --noconfirm --needed webkitgtk-6.0" ]
}

@test "a retry that also fails stops the build" {
  # Fail the first attempt AND the retry: no marker, so the second install
  # exits 1 too. That must propagate, not leave a half-installed image.
  cat >"${BIN}/pacman" <<'MOCK'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"$PACMAN_LOG"
case " $* " in
  *" -Syyu "*) exit 0 ;;
  *) exit 1 ;;
esac
MOCK
  chmod +x "${BIN}/pacman"
  PATH="${BIN}:/usr/bin:/bin" run bash -c 'set -xeuo pipefail
    _TD_PKGS=(webkitgtk-6.0)
    '"$RETRY_BLOCK"'
    echo survived'
  [ "$status" -ne 0 ]
  [[ "$output" != *"survived"* ]]
  run cat "$PACMAN_LOG"
  [ "${lines[0]}" = "-S --noconfirm --needed webkitgtk-6.0" ]
  [ "${lines[1]}" = "-Syyu --noconfirm" ]
  [ "${lines[2]}" = "-S --noconfirm --needed webkitgtk-6.0" ]
}

@test "the refresh is -Syyu, never a bare -Sy partial upgrade" {
  run_retry 1
  [ "$status" -eq 0 ]
  ! grep -qE '(^| )-Sy( |$)' "$PACMAN_LOG"
  grep -qx -- '-Syyu --noconfirm' "$PACMAN_LOG"
}
