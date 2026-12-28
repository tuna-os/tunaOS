#!/usr/bin/env bats
# Package manifest and SBOM fallback scripts extracted from
# reusable-build-image.yml — tunaOS#3061. The tests run the REAL scripts
# against stubbed sudo/podman/oras (and python3 for the invalid-SPDX check)
# and assert the workflow steps call them.

bats_require_minimum_version 1.5.0

REPO_ROOT="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}"
WORKFLOW="${REPO_ROOT}/.github/workflows/reusable-build-image.yml"
PUBLISH_SCRIPT="${REPO_ROOT}/scripts/publish-package-manifest.sh"
SYNTH_SCRIPT="${REPO_ROOT}/scripts/synthesize-sbom-from-manifest.sh"

setup() {
  BIN="${BATS_TEST_TMPDIR}/bin"
  mkdir -p "$BIN"
  PATH="${BIN}:${PATH}"

  export IMAGE_REGISTRY="ghcr.io/tuna-os"
  export IMAGE_NAME="yellowfin"
  export DEFAULT_TAG="latest"
  export SAFE_PLATFORM="linux-amd64"
  export IMAGE_DIGEST="sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"

  export PODMAN_ARGV_LOG="${BATS_TEST_TMPDIR}/podman-argv.log"
  export ORAS_ARGV_LOG="${BATS_TEST_TMPDIR}/oras-argv.log"
  : >"$PODMAN_ARGV_LOG"
  : >"$ORAS_ARGV_LOG"

  cat >"${BIN}/sudo" <<'EOF'
#!/usr/bin/env bash
exec "$@"
EOF

  cat >"${BIN}/podman" <<'EOF'
#!/usr/bin/env bash
printf '%s\n' "$@" >>"${PODMAN_ARGV_LOG}"
count="${PODMAN_PACKAGE_LINES:-25}"
for i in $(seq 1 "$count"); do
  printf 'pkg-%02d\t1.0-%d\n' "$i" "$i"
done
EOF

  cat >"${BIN}/oras" <<'EOF'
#!/usr/bin/env bash
printf '%s\n' "$@" >"${ORAS_ARGV_LOG}"
EOF

  chmod +x "${BIN}/sudo" "${BIN}/podman" "${BIN}/oras"

  WORK="${BATS_TEST_TMPDIR}/work"
  mkdir -p "$WORK"
  cd "$WORK"
}

@test "workflow steps call the extracted scripts and inline nothing" {
  run awk '
    /^      - name: Publish package manifest$/ { in_step = 1; next }
    in_step && /^      - name: /             { in_step = 0 }
    in_step && /^        run: /              { sub(/^        run: /, ""); print; exit }
  ' "$WORKFLOW"
  [ "$status" -eq 0 ]
  [ "$output" = "scripts/publish-package-manifest.sh" ]

  run awk '
    /^        id: sbom_fallback$/            { in_step = 1; next }
    in_step && /^      - name: /             { in_step = 0 }
    in_step && /^        run: /              { sub(/^        run: /, ""); print; exit }
  ' "$WORKFLOW"
  [ "$status" -eq 0 ]
  [ "$output" = "scripts/synthesize-sbom-from-manifest.sh" ]
}

@test "publish-package-manifest records >=20 packages and attaches image digest annotation" {
  run "$PUBLISH_SCRIPT"
  [ "$status" -eq 0 ]

  out="packages-${IMAGE_NAME}-${DEFAULT_TAG}-${SAFE_PLATFORM}.txt"
  [ -s "$out" ]
  [ "$(wc -l <"$out")" -eq 25 ]
  run ! grep -q '^# NO PACKAGE DATABASE IN IMAGE$' "$out"

  grep -qx "ghcr.io/tuna-os/yellowfin:latest-linux-amd64.packages" "$ORAS_ARGV_LOG"
  grep -qx -- "--artifact-type" "$ORAS_ARGV_LOG"
  grep -qx "application/vnd.tunaos.packages.v1" "$ORAS_ARGV_LOG"
  grep -qx -- "--annotation" "$ORAS_ARGV_LOG"
  grep -qx "io.tunaos.image.digest=${IMAGE_DIGEST}" "$ORAS_ARGV_LOG"
  grep -qx "${out}:text/plain" "$ORAS_ARGV_LOG"
}

@test "publish-package-manifest omits digest annotation when IMAGE_DIGEST is empty or invalid" {
  export IMAGE_DIGEST=""
  run "$PUBLISH_SCRIPT"
  [ "$status" -eq 0 ]
  run ! grep -q -- "--annotation" "$ORAS_ARGV_LOG"
  run ! grep -q -- "io.tunaos.image.digest" "$ORAS_ARGV_LOG"

  export IMAGE_DIGEST="sha256:not-a-valid-digest"
  run "$PUBLISH_SCRIPT"
  [ "$status" -eq 0 ]
  run ! grep -q -- "--annotation" "$ORAS_ARGV_LOG"
  run ! grep -q -- "io.tunaos.image.digest" "$ORAS_ARGV_LOG"
}

@test "publish-package-manifest writes marker when fewer than 20 packages are reported" {
  export PODMAN_PACKAGE_LINES=3
  run "$PUBLISH_SCRIPT"
  [ "$status" -eq 0 ]

  [[ "$output" == *"::warning::"* ]]
  [[ "$output" == *"tunaos-packages#135"* ]]
  out="packages-${IMAGE_NAME}-${DEFAULT_TAG}-${SAFE_PLATFORM}.txt"
  grep -qx "# NO PACKAGE DATABASE IN IMAGE" "$out"
  grep -q "tuna-os/tunaos-packages/issues/135" "$out"
  grep -qx "${out}:text/plain" "$ORAS_ARGV_LOG"
}

@test "synthesize-sbom-from-manifest fails when manifest is missing or empty" {
  run "$SYNTH_SCRIPT"
  [ "$status" -ne 0 ]
  [[ "$output" == *"::warning::no package manifest"* ]]

  : >"packages-${IMAGE_NAME}-${DEFAULT_TAG}-${SAFE_PLATFORM}.txt"
  run "$SYNTH_SCRIPT"
  [ "$status" -ne 0 ]
  [[ "$output" == *"::warning::no package manifest"* ]]
}

@test "synthesize-sbom-from-manifest produces valid SPDX JSON from manifest" {
  manifest="packages-${IMAGE_NAME}-${DEFAULT_TAG}-${SAFE_PLATFORM}.txt"
  sbom="sbom-${IMAGE_NAME}-${DEFAULT_TAG}-${SAFE_PLATFORM}.spdx.json"
  printf 'bash\t5.2.37-2\ncoreutils\t9.5-1\n' >"$manifest"

  run "$SYNTH_SCRIPT"
  [ "$status" -eq 0 ]
  [ -s "$sbom" ]
  jq -e '.spdxVersion | startswith("SPDX-")' "$sbom" >/dev/null
  jq -e '(.packages // []) | length == 2' "$sbom" >/dev/null
  [[ "$output" == *"::notice::SBOM for "* ]]
}

@test "synthesize-sbom-from-manifest fails when generated SBOM fails validation" {
  manifest="packages-${IMAGE_NAME}-${DEFAULT_TAG}-${SAFE_PLATFORM}.txt"
  sbom="sbom-${IMAGE_NAME}-${DEFAULT_TAG}-${SAFE_PLATFORM}.spdx.json"
  printf 'bash\t5.2.37-2\n' >"$manifest"

  cat >"${BIN}/python3" <<'EOF'
#!/usr/bin/env bash
out=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --output) out="$2"; shift 2 ;;
    *) shift ;;
  esac
done
printf '{"spdxVersion":"NOPE","packages":[]}\n' >"$out"
EOF
  chmod +x "${BIN}/python3"

  run "$SYNTH_SCRIPT"
  [ "$status" -ne 0 ]
  [ -s "$sbom" ]
}
