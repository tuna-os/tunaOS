#!/usr/bin/env bats
# scripts/check-platform-completeness.sh and scripts/populate-manifest.sh —
# the platform handling of the manifest job in reusable-build-image.yml (#3061).
#
# A flavor whose declared platform did not publish must still get a manifest
# from the platforms that did, and must never reach the bare tag
# (tuna-os/tunaOS#1729). These tests run the REAL scripts against fixture
# digest maps and a stub podman, and pin that the workflow steps call them,
# so they cover the code CI runs.

REPO_ROOT="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}"
COMPLETENESS="${REPO_ROOT}/scripts/check-platform-completeness.sh"
POPULATE="${REPO_ROOT}/scripts/populate-manifest.sh"
WORKFLOW="${REPO_ROOT}/.github/workflows/reusable-build-image.yml"

AMD64="sha256:$(printf '1%.0s' {1..64})"
ARM64="sha256:$(printf '3%.0s' {1..64})"

setup() {
  BIN="${BATS_TEST_TMPDIR}/bin"
  mkdir -p "$BIN"
  PATH="${BIN}:${PATH}"
  cd "$BATS_TEST_TMPDIR"

  export GITHUB_OUTPUT="${BATS_TEST_TMPDIR}/github_output"
  : >"$GITHUB_OUTPUT"
  export PODMAN_LOG="${BATS_TEST_TMPDIR}/podman.log"
  : >"$PODMAN_LOG"
  cat >"${BIN}/podman" <<'EOF'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"$PODMAN_LOG"
EOF
  chmod +x "${BIN}/podman"

  export IMAGE_REGISTRY="ghcr.io/tuna-os"
  export IMAGE_NAME="yellowfin"
  export MANIFEST="ghcr.io/tuna-os/yellowfin:gnome"
  export IMAGE_VARIANT="yellowfin"
}

step_run() {
  yq -r ".jobs.manifest.steps[] | select(.name == \"$1\") | .run" "$WORKFLOW"
}

@test "every declared platform published: all_platforms_built=true" {
  export PLATFORMS="linux/amd64,linux/arm64"
  export DIGESTS_JSON="{\"linux-amd64\":\"${AMD64}\",\"linux-arm64\":\"${ARM64}\"}"

  run "$COMPLETENESS"
  [ "$status" -eq 0 ]
  [ "$(cat "$GITHUB_OUTPUT")" = "all_platforms_built=true" ]
}

@test "a declared platform without a digest: all_platforms_built=false, named in the log" {
  export PLATFORMS="linux/amd64,linux/arm64"
  export DIGESTS_JSON="{\"linux-amd64\":\"${AMD64}\"}"

  run "$COMPLETENESS"
  [ "$status" -eq 0 ]
  [[ "$output" == *"Missing platform: linux/arm64 (key: linux-arm64)"* ]]
  [ "$(cat "$GITHUB_OUTPUT")" = "all_platforms_built=false" ]
}

@test "an empty PLATFORMS falls back to the variant's platforms in the build config" {
  export PLATFORMS=""
  export BUILD_CONFIG="${BATS_TEST_TMPDIR}/build-config.yml"
  cat >"$BUILD_CONFIG" <<'EOF'
variants:
  - id: yellowfin
    platforms: [linux/amd64, linux/arm64]
EOF
  export DIGESTS_JSON="{\"linux-amd64\":\"${AMD64}\"}"

  run "$COMPLETENESS"
  [ "$status" -eq 0 ]
  [[ "$output" == *"Default platforms for this variant: linux/amd64,linux/arm64"* ]]
  [ "$(cat "$GITHUB_OUTPUT")" = "all_platforms_built=false" ]
}

@test "populate adds only the platforms that published and annotates the index" {
  export PLATFORMS="linux/amd64,linux/arm64"
  export DIGESTS_JSON="{\"linux-amd64\":\"${AMD64}\"}"
  export LABELS=$'containers.bootc=1\norg.opencontainers.image.title=yellowfin'

  run "$POPULATE"
  [ "$status" -eq 0 ]
  [[ "$output" == *"::warning::No digest for platform linux/arm64"* ]]
  [ "$(cat "$PODMAN_LOG")" = "manifest add ${MANIFEST} docker://${IMAGE_REGISTRY}/${IMAGE_NAME}@${AMD64} --os linux --arch amd64
manifest annotate --index --annotation containers.bootc=1 ${MANIFEST}
manifest annotate --index --annotation org.opencontainers.image.title=yellowfin ${MANIFEST}" ]
}

@test "a failing podman manifest add fails populate" {
  printf '#!/usr/bin/env bash\nexit 1\n' >"${BIN}/podman"
  export PLATFORMS="linux/amd64"
  export DIGESTS_JSON="{\"linux-amd64\":\"${AMD64}\"}"
  export LABELS="containers.bootc=1"

  run "$POPULATE"
  [ "$status" -ne 0 ]
}

@test "the manifest job's steps call the scripts and inline nothing" {
  [ "$(step_run "Check Platform Completeness")" = "scripts/check-platform-completeness.sh" ]
  [ "$(step_run "Populate Manifest")" = "scripts/populate-manifest.sh" ]
}
