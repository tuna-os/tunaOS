#!/usr/bin/env bats
# scripts/verify-desktop-contract.sh — tunaOS#3061 (plan item 4).
#
# The body used to live inline in reusable-build-image.yml: the `verify_desktop`
# job and the `build_push` PR gate. These tests run the REAL script against
# stubbed sudo/podman and assert both workflow steps call it.

REPO_ROOT="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}"
WORKFLOW="${REPO_ROOT}/.github/workflows/reusable-build-image.yml"

setup() {
  BIN="${BATS_TEST_TMPDIR}/bin"
  mkdir -p "$BIN"
  PATH="${BIN}:${PATH}"
  LOG="${BATS_TEST_TMPDIR}/calls"
  : >"$LOG"
  export LOG
  printf '#!/usr/bin/env bash\nexec "$@"\n' >"${BIN}/sudo"
  printf '#!/usr/bin/env bash\necho "$*" >>"$LOG"\n' >"${BIN}/podman"
  chmod +x "${BIN}/sudo" "${BIN}/podman"
}

run_contract() { # variant
  run env TEST_IMAGE=example/img:candidate FLAVOR=gnome IMAGE_VARIANT="$1" \
    bash "${REPO_ROOT}/scripts/verify-desktop-contract.sh"
}

@test "both workflow steps call the extracted script" {
  run grep -c -E '^        run: scripts/verify-desktop-contract\.sh$' "$WORKFLOW"
  [ "$output" -eq 2 ]
}

@test "PR gate step calls the script with the local image, flavor and variant" {
  step="$(awk '/^      - name: /{on = /Desktop contract \(PR gate\)$/} on' "$WORKFLOW")"
  grep -qx '        run: scripts/verify-desktop-contract.sh' <<<"$step"
  grep -qxF '          TEST_IMAGE: localhost/${{ inputs.image-variant }}:${{ inputs.default-tag }}' <<<"$step"
  grep -qxF '          FLAVOR: ${{ inputs.flavor }}' <<<"$step"
  grep -qxF '          IMAGE_VARIANT: ${{ inputs.image-variant }}' <<<"$step"
}

@test "wahoo passes IS_ELN=true only" {
  run_contract wahoo
  [ "$status" -eq 0 ]
  grep -q -- '-e IS_ELN=true' "$LOG"
  grep -q -- '-e IS_HUMMINGBIRD=false' "$LOG"
  grep -q -- '-e IS_UBUNTU=false' "$LOG"
}

@test "hummingbird passes IS_HUMMINGBIRD=true only" {
  run_contract hummingbird
  [ "$status" -eq 0 ]
  grep -q -- '-e IS_HUMMINGBIRD=true' "$LOG"
  grep -q -- '-e IS_ELN=false' "$LOG"
  grep -q -- '-e IS_UBUNTU=false' "$LOG"
}

@test "grouper passes IS_UBUNTU=true only" {
  run_contract grouper
  [ "$status" -eq 0 ]
  grep -q -- '-e IS_UBUNTU=true' "$LOG"
  grep -q -- '-e IS_ELN=false' "$LOG"
  grep -q -- '-e IS_HUMMINGBIRD=false' "$LOG"
}

@test "an unrecognised variant sets no flag" {
  run_contract yellowfin
  [ "$status" -eq 0 ]
  ! grep -q -- '=true' "$LOG"
}

@test "the candidate image and desktop reach podman" {
  run_contract yellowfin
  grep -q -- 'example/img:candidate /vde.sh gnome' "$LOG"
}
