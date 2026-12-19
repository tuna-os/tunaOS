#!/usr/bin/env bats
# installer-medium/live-identity.sh: the live layer names the cell's project.
setup() {
  REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
  SCRIPT="${REPO_ROOT}/installer-medium/live-identity.sh"
  ROOT="${BATS_TEST_TMPDIR}/root"
  mkdir -p "${ROOT}/etc/xdg/autostart" "${ROOT}/usr/share/polkit-1/actions" "${ROOT}/usr/share/tunaos"
  printf '[Desktop Entry]\nName=Install @TUNAOS_PROJECT_NAME@\n' >"${ROOT}/etc/xdg/autostart/org.tunaos.installer-live.desktop"
  cp "${REPO_ROOT}/installer-medium/live/usr/share/polkit-1/actions/org.tunaos.medium-installer.policy" \
    "${ROOT}/usr/share/polkit-1/actions/"
}

@test "the name comes from the identity of the cell image" {
  printf "TUNAOS_PROJECT_NAME='Acme & OS'\n" >"${ROOT}/usr/share/tunaos/identity-config.env"
  run env LIVE_IDENTITY_ROOT="$ROOT" bash "$SCRIPT"
  [ "$status" -eq 0 ]
  grep -qx 'Name=Install Acme & OS' "${ROOT}/etc/xdg/autostart/org.tunaos.installer-live.desktop"
  grep -qF '<vendor>Acme & OS</vendor>' "${ROOT}/usr/share/polkit-1/actions/org.tunaos.medium-installer.policy"
  ! grep -rqF '@TUNAOS_PROJECT_NAME@' "$ROOT"
}

@test "an image without the identity file uses its os-release NAME" {
  mkdir -p "${ROOT}/usr/lib"
  printf 'NAME="Tromso"\nID=tromso\n' >"${ROOT}/usr/lib/os-release"
  run env LIVE_IDENTITY_ROOT="$ROOT" bash "$SCRIPT"
  [ "$status" -eq 0 ]
  grep -qx 'Name=Install Tromso' "${ROOT}/etc/xdg/autostart/org.tunaos.installer-live.desktop"
}

@test "an image with no name stops the build" {
  run env LIVE_IDENTITY_ROOT="$ROOT" bash "$SCRIPT"
  [ "$status" -ne 0 ]
  [[ "$output" == *"no project name"* ]]
}

@test "the payload writes the token, not a fixed project name" {
  run grep -rn 'TUNAOS_PROJECT_NAME:-\|"TunaOS live installer"\|<vendor>TunaOS<' "${REPO_ROOT}/installer-medium/frontends" "${REPO_ROOT}/installer-medium/live"
  [ "$status" -eq 1 ]
  grep -q 'live-identity.sh' "${REPO_ROOT}/installer-medium/Containerfile.live"
}
