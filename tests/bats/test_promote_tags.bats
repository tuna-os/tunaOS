#!/usr/bin/env bats
# scripts/promote-tags.sh — tunaOS#3061 (plan item 2).
#
# The logic used to live inline in the `Pull Image and Apply Tags` step of the
# Promote job (`tag-image`) in reusable-build-image.yml, where only
# pytest files that sliced the step out of the YAML could reach it. These
# tests run the REAL script against mocked sudo/skopeo/date and record every
# destination it writes.

REPO_ROOT="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}"
SCRIPT="${REPO_ROOT}/scripts/promote-tags.sh"
REG="ghcr.io/tuna-os"
INDEX="sha256:$(printf 'a%.0s' $(seq 64))"

setup() {
  BIN="${BATS_TEST_TMPDIR}/bin"
  mkdir -p "$BIN"
  PATH="${BIN}:${PATH}"
  COPY_LOG="${BATS_TEST_TMPDIR}/copies"
  : >"$COPY_LOG"
  export COPY_LOG INDEX
  export GITHUB_OUTPUT="${BATS_TEST_TMPDIR}/output"
  : >"$GITHUB_OUTPUT"

  printf '#!/usr/bin/env bash\nexec "$@"\n' >"${BIN}/sudo"
  printf '#!/usr/bin/env bash\necho 20261030\n' >"${BIN}/date"
  printf '#!/usr/bin/env bash\nexit 0\n' >"${BIN}/sleep"

  # skopeo stand-in. `copy` records its destination and writes INDEX to
  # --digestfile; `inspect` answers per BARE_TAG: exists, missing or broken.
  cat >"${BIN}/skopeo" <<'EOF'
#!/usr/bin/env bash
case "$1" in
  copy)
    digestfile=""
    for ((i = 1; i <= $#; i++)); do
      if [[ "${!i}" == --digestfile ]]; then
        j=$((i + 1))
        digestfile="${!j}"
      fi
    done
    if [[ -n "${COPY_FAIL_FOR:-}" && "${@: -1}" == *"${COPY_FAIL_FOR}" ]]; then
      echo "blob upload unknown" >&2
      exit 1
    fi
    [[ -n "$digestfile" ]] && printf '%s' "$INDEX" >"$digestfile"
    echo "${@: -1}" >>"$COPY_LOG"
    ;;
  inspect)
    case "${BARE_TAG:-exists}" in
      exists) echo '{}' ;;
      missing) echo 'manifest unknown: manifest unknown' >&2; exit 1 ;;
      *) echo 'connection reset by peer' >&2; exit 1 ;;
    esac
    ;;
esac
EOF
  chmod +x "${BIN}/sudo" "${BIN}/date" "${BIN}/sleep" "${BIN}/skopeo"

  export IMAGE_REGISTRY="$REG" IMAGE_NAME="albacore" IMAGE_ALIASES="almalinux"
  export DEFAULT_TAG="gnome" ALL_PLATFORMS_BUILT="true"
  export INPUT_PLATFORMS="linux/amd64,linux/arm64" MAX_RETRIES="1"
  export CANDIDATE_DIGEST="$INDEX"
}

copied() { sed 's#^docker://##' "$COPY_LOG" | sort; }

expected() { printf '%s\n' "$@" | sort; }

TESTING=(
  "${REG}/albacore:gnome-testing"
  "${REG}/albacore:gnome-20261030"
  "${REG}/albacore:gnome-amd64-20261030"
  "${REG}/albacore:gnome-arm64-20261030"
  "${REG}/almalinux:gnome-20261030"
)
STABLE=(
  "${REG}/albacore:gnome"
  "${REG}/albacore:gnome-amd64"
  "${REG}/albacore:gnome-arm64"
  "${REG}/almalinux:gnome"
)

@test "an existing cell gets the testing and dated tags only" {
  BARE_TAG=exists run bash "$SCRIPT"
  [ "$status" -eq 0 ]
  [ "$(copied)" = "$(expected "${TESTING[@]}")" ]
  grep -qx 'testing_promoted=true' "$GITHUB_OUTPUT"
  grep -qx "testing_index_digest=${INDEX}" "$GITHUB_OUTPUT"
  run grep -q '^promoted=' "$GITHUB_OUTPUT"
  [ "$status" -ne 0 ]
}

@test "a new cell also bootstraps every bare tag and reports the index" {
  BARE_TAG=missing run bash "$SCRIPT"
  [ "$status" -eq 0 ]
  [[ "$output" == *"bootstrapping the stable tags"* ]]
  [ "$(copied)" = "$(expected "${TESTING[@]}" "${STABLE[@]}")" ]
  grep -qx 'promoted=true' "$GITHUB_OUTPUT"
  grep -qx "index_digest=${INDEX}" "$GITHUB_OUTPUT"
}

@test "an unreadable bare tag is never overwritten" {
  BARE_TAG=broken run bash "$SCRIPT"
  [ "$status" -eq 0 ]
  [[ "$output" == *"the stable tags are not bootstrapped"* ]]
  [ "$(copied)" = "$(expected "${TESTING[@]}")" ]
}

@test "an incomplete build writes nothing" {
  ALL_PLATFORMS_BUILT=false BARE_TAG=missing run bash "$SCRIPT"
  [ "$status" -eq 0 ]
  [ ! -s "$COPY_LOG" ]
  run grep -q 'testing_promoted' "$GITHUB_OUTPUT"
  [ "$status" -ne 0 ]
  grep -qx "tag=${REG}/albacore:gnome" "$GITHUB_OUTPUT"
}

@test "every written index is recorded for signing" {
  BARE_TAG=missing run bash "$SCRIPT"
  [ "$status" -eq 0 ]
  run awk '/^published_refs<</{on=1;next} /^PUBLISHED_REFS_EOF$/{on=0} on' "$GITHUB_OUTPUT"
  [ "$(printf '%s\n' "$output" | sort)" = "$(expected "${REG}/albacore@${INDEX}" "${REG}/almalinux@${INDEX}")" ]
}

@test "a candidate digest that is not a sha256 index is refused" {
  CANDIDATE_DIGEST="latest" run bash "$SCRIPT"
  [ "$status" -ne 0 ]
  [[ "$output" == *"gave no index digest"* ]]
  [ ! -s "$COPY_LOG" ]
}

@test "a copy that keeps failing fails the job instead of being skipped" {
  COPY_FAIL_FOR="almalinux:gnome-20261030" BARE_TAG=exists run bash "$SCRIPT"
  [ "$status" -ne 0 ]
  [[ "$output" == *"promotion copy to ${REG}/almalinux:gnome-20261030 failed after 1 attempts"* ]]
}

@test "a dropped upload session is retried with a backoff" {
  # Fail the first attempt of the first copy only, then succeed.
  cat >"${BIN}/skopeo" <<'EOF'
#!/usr/bin/env bash
if [[ "$1" == inspect ]]; then echo '{}'; exit 0; fi
n=0
[[ -f "$COPY_LOG.attempt" ]] && n=$(cat "$COPY_LOG.attempt")
n=$((n + 1))
echo "$n" >"$COPY_LOG.attempt"
if [[ "$n" -eq 1 ]]; then echo "blob upload unknown" >&2; exit 1; fi
for ((i = 1; i <= $#; i++)); do
  if [[ "${!i}" == --digestfile ]]; then
    j=$((i + 1))
    printf '%s' "$INDEX" >"${!j}"
  fi
done
echo "${@: -1}" >>"$COPY_LOG"
EOF
  MAX_RETRIES=2 run bash "$SCRIPT"
  [ "$status" -eq 0 ]
  [[ "$output" == *"attempt 1/2"* ]]
  [ "$(copied)" = "$(expected "${TESTING[@]}")" ]
}

@test "the workflow's Pull Image and Apply Tags step calls the script and inlines nothing" {
  wf="${REPO_ROOT}/.github/workflows/reusable-build-image.yml"
  [ -f "$wf" ]
  [ -x "$SCRIPT" ]

  # The step whose id is `tag`: its `run:` must be exactly the script path, so
  # these tests cover the code CI runs and no inline copy can drift from it.
  run awk '
    /^        id: tag$/              { in_step = 1; next }
    in_step && /^        run: /       { sub(/^        run: /, ""); print; exit }
  ' "$wf"
  [ "$status" -eq 0 ]
  [ "$output" = "scripts/promote-tags.sh" ]
}
