#!/usr/bin/env bats
# tunaOS#5242: verify-branding.sh resolves /usr/share assets through
# XDG_DATA_DIRS and the system profile, so a non-FHS base (NixOS) whose /usr
# holds only bootc's files is not failed on a path assumption.

setup() {
  REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
  # Source only the helper definitions, not the whole check.
  eval "$(sed -n '/^share_resolve() {/,/^share_exists()/p' "${REPO_ROOT}/build_scripts/checks/verify-branding.sh")"
  SW="${BATS_TEST_TMPDIR}/sw"
  mkdir -p "${SW}/share/backgrounds/tunaos"
  : >"${SW}/share/backgrounds/tunaos/a.jpg"
  export TUNAOS_NONFHS_SW="$SW"
}

@test "a /usr/share glob resolves through the system profile" {
  XDG_DATA_DIRS="" run share_resolve "/usr/share/backgrounds/tunaos/*.jpg"
  [ "$status" -eq 0 ]
  [ "$output" = "${SW}/share/backgrounds/tunaos/a.jpg" ]
}

@test "a /usr/share glob resolves through XDG_DATA_DIRS" {
  mkdir -p "${BATS_TEST_TMPDIR}/x/ublue-os"
  : >"${BATS_TEST_TMPDIR}/x/ublue-os/image-info.json"
  XDG_DATA_DIRS="${BATS_TEST_TMPDIR}/x" run share_resolve /usr/share/ublue-os/image-info.json
  [ "$status" -eq 0 ]
}

@test "an absent asset still fails" {
  XDG_DATA_DIRS="" run share_resolve "/usr/share/backgrounds/nothing-*"
  [ "$status" -ne 0 ]
}

@test "verify-branding.sh parses and uses the resolver" {
  bash -n "${REPO_ROOT}/build_scripts/checks/verify-branding.sh"
  grep -q 'share_exists "/usr/share/backgrounds/tunaos\*"' "${REPO_ROOT}/build_scripts/checks/verify-branding.sh"
}

@test "share_exists is defined before its first call" {
  f="${REPO_ROOT}/build_scripts/checks/verify-branding.sh"
  def="$(grep -n '^share_exists()' "$f" | head -1 | cut -d: -f1)"
  call="$(grep -n 'share_exists "' "$f" | head -1 | cut -d: -f1)"
  def2="$(grep -n '^share_resolve()' "$f" | head -1 | cut -d: -f1)"
  first="$(grep -n 'share_resolve ' "$f" | grep -v ':share_resolve()' | head -1 | cut -d: -f1)"
  [ -n "$def" ] && [ -n "$call" ] && [ "$def" -lt "$call" ]
  [ "$def2" -lt "$first" ]
}
