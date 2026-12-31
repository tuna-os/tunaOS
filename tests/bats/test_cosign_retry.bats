#!/usr/bin/env bats
# shellcheck disable=SC1090  # SCRIPT path is resolved at runtime
# Unit tests for .github/scripts/cosign-retry.sh
#
# cosign-retry.sh is a sourced shell library (not an executable) that gates
# EVERY cosign sign/attest invocation in the release pipeline (see
# reusable-build-image.yml, rerun-infra-failures.yml). Its job is to retry
# only when the failure is a Sigstore availability blip and to fail fast on
# anything real — the 08-14/08-15 albacore incident (run 31858324517) burned
# six attempts on `cosign attest` during a Rekor 502 and skipped every one of
# the variant's twelve Promote jobs.
#
# These tests cover the pure logic: the transient-error classifier
# (_cosign_transient) and the deadline/backoff retry loop (cosign_retry),
# with `sleep` stubbed out so the suite runs in milliseconds.

REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
SCRIPT="${REPO_ROOT}/.github/scripts/cosign-retry.sh"

setup() {
  # Isolate a stub dir and stub `sleep` (records its argument to sleep.log)
  # so retry loops are instant and their backoff sequence is assertable.
  STUB_DIR="$(mktemp -d)"
  export PATH="${STUB_DIR}:${PATH}"
  cat > "${STUB_DIR}/sleep" <<EOF
#!/usr/bin/env bash
printf '%s\n' "\$1" >> "${STUB_DIR}/sleep.log"
exit 0
EOF
  chmod +x "${STUB_DIR}/sleep"
  : > "${STUB_DIR}/sleep.log"
  : > "${STUB_DIR}/count"

  # Load the library under test (defaults apply only when unset).
  source "$SCRIPT"
}

teardown() {
  rm -rf "$STUB_DIR"
}

# make_cmd <failures-before-success> <stderr-text> — a fake command that
# fails (exit 3) the first N invocations with the given stderr, then echoes
# a success line. Every invocation appends to the shared count file.
make_cmd() {
  local failures="$1" text="$2"
  local cmd="${STUB_DIR}/fake_cmd"
  cat > "$cmd" <<EOF
#!/usr/bin/env bash
count="\$(cat "${STUB_DIR}/count" 2>/dev/null || echo 0)"
count=\$((count + 1))
printf '%s\n' "\$count" > "${STUB_DIR}/count"
if [ "\$count" -le $failures ]; then
  echo "$text" >&2
  exit 3
fi
echo "fake success output"
EOF
  chmod +x "$cmd"
  echo "$cmd"
}

# ── sourcing ─────────────────────────────────────────────────────────────────

@test "sources cleanly and defines both functions" {
  [ "$(type -t cosign_retry)" = "function" ]
  [ "$(type -t _cosign_transient)" = "function" ]
}

@test "defaults: 40-minute deadline, 120s backoff cap" {
  unset SIGN_DEADLINE_MINUTES SIGN_BACKOFF_CAP_SECONDS
  source "$SCRIPT"
  [ "$SIGN_DEADLINE_MINUTES" = "40" ]
  [ "$SIGN_BACKOFF_CAP_SECONDS" = "120" ]
}

@test "respects env-provided deadline and cap" {
  unset SIGN_DEADLINE_MINUTES SIGN_BACKOFF_CAP_SECONDS
  export SIGN_DEADLINE_MINUTES=7 SIGN_BACKOFF_CAP_SECONDS=9
  source "$SCRIPT"
  [ "$SIGN_DEADLINE_MINUTES" = "7" ]
  [ "$SIGN_BACKOFF_CAP_SECONDS" = "9" ]
  unset SIGN_DEADLINE_MINUTES SIGN_BACKOFF_CAP_SECONDS
}

# ── _cosign_transient ────────────────────────────────────────────────────────

@test "_cosign_transient: rekor 502 is transient" {
  printf 'Error: GET https://rekor.sigstore.dev: status 502\n' > "${STUB_DIR}/out"
  run _cosign_transient "${STUB_DIR}/out"
  [ "$status" -eq 0 ]
}

@test "_cosign_transient: rekor Bad Gateway is transient" {
  printf 'reading manifest: Bad Gateway from rekor.sigstore.dev\n' > "${STUB_DIR}/out"
  run _cosign_transient "${STUB_DIR}/out"
  [ "$status" -eq 0 ]
}

@test "_cosign_transient: fulcio connection refused is transient" {
  printf 'dial tcp: connection refused fulcio.sigstore.dev\n' > "${STUB_DIR}/out"
  run _cosign_transient "${STUB_DIR}/out"
  [ "$status" -eq 0 ]
}

@test "_cosign_transient: tuf-repo-cdn context deadline exceeded is transient" {
  printf 'context deadline exceeded (tuf-repo-cdn.sigstore.dev)\n' > "${STUB_DIR}/out"
  run _cosign_transient "${STUB_DIR}/out"
  [ "$status" -eq 0 ]
}

@test "_cosign_transient: status matches case-insensitively" {
  printf 'REKOR.SIGSTORE.DEV returned Gateway Timeout\n' > "${STUB_DIR}/out"
  run _cosign_transient "${STUB_DIR}/out"
  [ "$status" -eq 0 ]
}

@test "_cosign_transient: rekor 404 is NOT transient (real error)" {
  printf 'Error: status 404 from rekor.sigstore.dev\n' > "${STUB_DIR}/out"
  run _cosign_transient "${STUB_DIR}/out"
  [ "$status" -ne 0 ]
}

@test "_cosign_transient: non-sigstore endpoint with 500 is NOT transient" {
  printf 'Error: registry.example.com returned status 500\n' > "${STUB_DIR}/out"
  run _cosign_transient "${STUB_DIR}/out"
  [ "$status" -ne 0 ]
}

@test "_cosign_transient: sigstore name without outage status is NOT transient" {
  printf 'Error: signature mismatch verified against rekor.sigstore.dev\n' > "${STUB_DIR}/out"
  run _cosign_transient "${STUB_DIR}/out"
  [ "$status" -ne 0 ]
}

@test "_cosign_transient: empty output is NOT transient" {
  : > "${STUB_DIR}/out"
  run _cosign_transient "${STUB_DIR}/out"
  [ "$status" -ne 0 ]
}

# ── cosign_retry ─────────────────────────────────────────────────────────────

@test "cosign_retry: success on first attempt passes stdout through, no sleep" {
  local ok="${STUB_DIR}/ok_cmd"
  printf '#!/usr/bin/env bash\necho "signed blob ok"\n' > "$ok"
  chmod +x "$ok"
  run cosign_retry "$ok"
  [ "$status" -eq 0 ]
  [[ "$output" == *"signed blob ok"* ]]
  [ ! -s "${STUB_DIR}/sleep.log" ]
}

@test "cosign_retry: transient failure retries (sleep 15s) then succeeds" {
  local cmd
  cmd="$(make_cmd 1 "Error: GET https://rekor.sigstore.dev: status 502")"
  run cosign_retry "$cmd"
  [ "$status" -eq 0 ]
  [[ "$output" == *"fake success output"* ]]
  [[ "$(cat "${STUB_DIR}/sleep.log")" == "15" ]]
}

@test "cosign_retry: backoff doubles and caps at SIGN_BACKOFF_CAP_SECONDS" {
  SIGN_BACKOFF_CAP_SECONDS=120
  local cmd
  cmd="$(make_cmd 4 "rekor.sigstore.dev status 502")"
  run cosign_retry "$cmd"
  [ "$status" -eq 0 ]
  # failures 1-4 sleep 15, 30, 60, 120; attempt 5 succeeds
  diff <(printf '15\n30\n60\n120\n') "${STUB_DIR}/sleep.log"
}

@test "cosign_retry: non-transient error fails immediately with the command's rc" {
  local bad="${STUB_DIR}/bad_cmd"
  printf '#!/usr/bin/env bash\necho "Error: invalid --certificate-identity" >&2\nexit 7\n' > "$bad"
  chmod +x "$bad"
  run cosign_retry "$bad"
  [ "$status" -eq 7 ]
  [ ! -s "${STUB_DIR}/sleep.log" ]
  [[ "$output" == *"non-transient"* ]]
  [[ "$output" != *"SIGSTORE_OUTAGE"* ]]
}

@test "cosign_retry: past the deadline emits SIGSTORE_OUTAGE and returns the command's rc" {
  SIGN_DEADLINE_MINUTES=0
  local cmd
  cmd="$(make_cmd 99 "rekor.sigstore.dev status 502")"
  run cosign_retry "$cmd"
  [ "$status" -eq 3 ]
  [[ "$output" == *"SIGSTORE_OUTAGE"* ]]
  [ ! -s "${STUB_DIR}/sleep.log" ]
}

# #3373: a hung cosign used to hold the job until Actions cancelled it (~55 min)
# because the deadline was only checked between attempts.
@test "cosign_retry: a hung child is killed at the deadline, not retried" {
  SIGN_DEADLINE_MINUTES=0
  local hung="${STUB_DIR}/hung_cmd"
  printf '#!/usr/bin/env bash\nwhile :; do :; done\n' > "$hung"
  chmod +x "$hung"
  local start=$SECONDS
  run cosign_retry "$hung"
  [ "$status" -eq 124 ]
  [ $((SECONDS - start)) -lt 10 ]
  [[ "$output" == *"COSIGN_TIMEOUT"* ]]
  [[ "$output" != *"SIGSTORE_OUTAGE"* ]]
  [ ! -s "${STUB_DIR}/sleep.log" ]
}

@test "cosign_retry: a child that ignores SIGTERM is SIGKILLed after the grace period" {
  SIGN_DEADLINE_MINUTES=0
  SIGN_KILL_AFTER_SECONDS=1
  local stubborn="${STUB_DIR}/stubborn_cmd"
  printf '#!/usr/bin/env bash\ntrap "" TERM\nwhile :; do :; done\n' > "$stubborn"
  chmod +x "$stubborn"
  local start=$SECONDS
  run cosign_retry "$stubborn"
  [ "$status" -eq 137 ]
  [ $((SECONDS - start)) -lt 10 ]
  [[ "$output" == *"COSIGN_TIMEOUT"* ]]
}

@test "cosign_retry: a hang that already printed a Sigstore 502 is reported as SIGSTORE_OUTAGE" {
  SIGN_DEADLINE_MINUTES=0
  local hung="${STUB_DIR}/hung_after_502"
  printf '#!/usr/bin/env bash\necho "rekor.sigstore.dev status 502" >&2\nwhile :; do :; done\n' > "$hung"
  chmod +x "$hung"
  run cosign_retry "$hung"
  [ "$status" -eq 124 ]
  [[ "$output" == *"SIGSTORE_OUTAGE"* ]]
  [[ "$output" != *"COSIGN_TIMEOUT"* ]]
}

@test "cosign_retry: a retry still succeeds under the timeout wrapper" {
  SIGN_DEADLINE_MINUTES=1
  local cmd
  cmd="$(make_cmd 1 "rekor.sigstore.dev status 502")"
  run cosign_retry "$cmd"
  [ "$status" -eq 0 ]
  [[ "$(cat "${STUB_DIR}/sleep.log")" == "15" ]]
}

@test "cosign_retry: a hung shell function is bounded too" {
  SIGN_DEADLINE_MINUTES=0
  hung_fn() { while :; do :; done; }
  local start=$SECONDS
  run cosign_retry hung_fn
  [ "$status" -eq 124 ]
  [ $((SECONDS - start)) -lt 10 ]
  [[ "$output" == *"COSIGN_TIMEOUT"* ]]
}

# ── registry read-after-write lag (#5811) ───────────────────────────────────

# a fake `cosign` that fails `verify` N times with "no signatures found"
make_cosign() {
  cat > "${STUB_DIR}/cosign" <<EOF
#!/usr/bin/env bash
count="\$(cat "${STUB_DIR}/count" 2>/dev/null || echo 0)"
count=\$((count + 1)); echo "\$count" > "${STUB_DIR}/count"
if [ "\$count" -le $1 ]; then echo "Error: no signatures found" >&2; exit 10; fi
echo verified
EOF
  chmod +x "${STUB_DIR}/cosign"
}

@test "cosign_retry: verify that finds no signature is retried until it appears" {
  make_cosign 2
  run cosign_retry cosign verify ghcr.io/x/y@sha256:abc
  [ "$status" -eq 0 ]
  [ "$(cat "${STUB_DIR}/count")" = "3" ]
}

@test "cosign_retry: verify that never finds a signature gives up within the lag budget" {
  make_cosign 999
  SIGN_VERIFY_LAG_SECONDS=60 run cosign_retry cosign verify ghcr.io/x/y@sha256:abc
  [ "$status" -eq 10 ]
  [ "$(cat "${STUB_DIR}/count")" -le 6 ]
}

@test "cosign_retry: 'no signatures found' from a non-verify command is not retried" {
  make_cosign 999
  run cosign_retry cosign sign ghcr.io/x/y@sha256:abc
  [ "$status" -eq 10 ]
  [ "$(cat "${STUB_DIR}/count")" = "1" ]
}

# #6595: run 52957574242 failed flounder kde Sign, and the annotation said only
# "non-transient error (exit 1)", so the cause could not be told from it.
@test "cosign_retry: non-transient annotation carries cosign's last error line" {
  local bad="${STUB_DIR}/bad_cmd"
  cat > "$bad" <<'CMD'
#!/usr/bin/env bash
echo "Generating ephemeral keys..." >&2
printf 'error during command execution: denied 100%% of %%2F\r\n\n' >&2
exit 1
CMD
  chmod +x "$bad"
  run cosign_retry "$bad"
  [ "$status" -eq 1 ]
  local annotation
  annotation="$(grep '^::error::' <<<"$output")"
  # % is escaped so the runner prints the message as cosign wrote it.
  [[ "$annotation" == *"not retrying. Last output: error during command execution: denied 100%25 of %252F" ]]
}
