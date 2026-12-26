#!/usr/bin/env bats
# scripts/manifest-install-deps.sh, check-platform-completeness.sh and
# populate-manifest.sh — tunaOS#3061 (plan item 3).
#
# The logic used to live inline in the `manifest` job of
# reusable-build-image.yml. These tests run the REAL scripts against mocked
# apk/podman/yq/jq and assert the workflow steps call them.

REPO_ROOT="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}"
WORKFLOW="${REPO_ROOT}/.github/workflows/reusable-build-image.yml"
DIGEST="sha256:$(printf 'b%.0s' $(seq 64))"

setup() {
  BIN="${BATS_TEST_TMPDIR}/bin"
  mkdir -p "$BIN"
  PATH="${BIN}:${PATH}"
  LOG="${BATS_TEST_TMPDIR}/calls"
  : >"$LOG"
  export LOG
  export GITHUB_OUTPUT="${BATS_TEST_TMPDIR}/output"
  : >"$GITHUB_OUTPUT"
  printf '#!/bin/sh\nexit 0\n' >"${BIN}/sleep"
  chmod +x "${BIN}/sleep"
}

stub() { # name body
  printf '#!/usr/bin/env bash\n%s\n' "$2" >"${BIN}/$1"
  chmod +x "${BIN}/$1"
}

@test "workflow steps call the extracted scripts" {
  run grep -c -E '^        run: (sh )?scripts/(manifest-install-deps|check-platform-completeness|populate-manifest)\.sh$' "$WORKFLOW"
  [ "$output" -eq 3 ]
}

@test "install-deps installs the toolchain and points sh at bash" {
  stub apk 'echo "$*" >>"$LOG"'
  export SH_LINK="${BATS_TEST_TMPDIR}/sh" CONTAINERS_DIR="${BATS_TEST_TMPDIR}/containers"
  run sh "${REPO_ROOT}/scripts/manifest-install-deps.sh"
  [ "$status" -eq 0 ]
  grep -q '^add jq git podman uutils bash .* skopeo$' "$LOG"
  [ "$(readlink "$SH_LINK")" = /bin/bash ]
  [ "$(jq -r '.default[0].type' "$CONTAINERS_DIR/policy.json")" = insecureAcceptAnything ]
}

@test "install-deps gives up after four failed attempts" {
  stub apk '[ "$1" = update ] && exit 0; echo add >>"$LOG"; exit 2'
  export SH_LINK="${BATS_TEST_TMPDIR}/sh" CONTAINERS_DIR="${BATS_TEST_TMPDIR}/containers"
  run sh "${REPO_ROOT}/scripts/manifest-install-deps.sh"
  [ "$status" -ne 0 ]
  [ "$(grep -c add "$LOG")" -eq 4 ]
  [ ! -e "$SH_LINK" ]
}

run_completeness() {
  run env DIGESTS_JSON="$1" PLATFORMS="$2" IMAGE_VARIANT=yellowfin \
    bash "${REPO_ROOT}/scripts/check-platform-completeness.sh"
}

@test "completeness is true when every declared platform has a digest" {
  run_completeness "{\"linux-amd64\":\"${DIGEST}\",\"linux-arm64\":\"${DIGEST}\"}" linux/amd64,linux/arm64
  [ "$status" -eq 0 ]
  grep -qx 'all_platforms_built=true' "$GITHUB_OUTPUT"
}

@test "completeness is false when a declared platform has no digest" {
  run_completeness "{\"linux-amd64\":\"${DIGEST}\"}" linux/amd64,linux/arm64
  [ "$status" -eq 0 ]
  grep -qx 'all_platforms_built=false' "$GITHUB_OUTPUT"
}

@test "completeness judges an arm64-only flavor by its own platforms" {
  run_completeness "{\"linux-arm64\":\"${DIGEST}\"}" linux/arm64
  grep -qx 'all_platforms_built=true' "$GITHUB_OUTPUT"
}

@test "completeness falls back to the variant list from build-config when PLATFORMS is empty" {
  stub yq 'echo linux/amd64,linux/arm64'
  run_completeness "{\"linux-amd64\":\"${DIGEST}\"}" ""
  grep -qx 'all_platforms_built=false' "$GITHUB_OUTPUT"
}

@test "completeness defaults to amd64+arm64 for an unknown variant" {
  stub yq 'exit 0'
  run_completeness "{\"linux-amd64\":\"${DIGEST}\",\"linux-arm64\":\"${DIGEST}\"}" ""
  [[ "$output" == *"Unknown variant: yellowfin"* ]]
  grep -qx 'all_platforms_built=true' "$GITHUB_OUTPUT"
}

run_populate() {
  stub podman 'echo "$*" >>"$LOG"'
  run env MANIFEST=m IMAGE_REGISTRY=ghcr.io/tuna-os IMAGE_NAME=yellowfin \
    DIGESTS_JSON="$1" PLATFORMS="$2" LABELS="$3" \
    bash "${REPO_ROOT}/scripts/populate-manifest.sh"
}

@test "populate adds each platform with its variant and annotates labels" {
  run_populate "{\"linux-amd64-v2\":\"${DIGEST}\",\"linux-arm64\":\"${DIGEST}\"}" linux/amd64/v2,linux/arm64 $'a=1\nb=2'
  [ "$status" -eq 0 ]
  grep -q -- "manifest add m docker://ghcr.io/tuna-os/yellowfin@${DIGEST} --os linux --arch amd64 --variant v2" "$LOG"
  grep -q -- "manifest add m .* --os linux --arch arm64$" "$LOG"
  grep -q -- 'manifest annotate --index --annotation a=1 m' "$LOG"
  grep -q -- 'manifest annotate --index --annotation b=2 m' "$LOG"
}

@test "populate skips a platform with no digest and still succeeds" {
  run_populate "{\"linux-arm64\":\"${DIGEST}\"}" linux/amd64,linux/arm64 ""
  [ "$status" -eq 0 ]
  [[ "$output" == *"No digest for platform linux/amd64"* ]]
  [ "$(grep -c 'manifest add' "$LOG")" -eq 1 ]
}
