#!/usr/bin/env bats
# SBOM generation must describe the final image, and must not be able to take
# the variant down with it.
#
# This file used to assert the opposite -- "SBOM is blocking" -- and that was
# a deliberate contract, not an accident. It changed because the contract was
# wrong in a way only production showed: `Generate SBOM` runs AFTER the image
# is built, pushed and immutable in GHCR, but sits BEFORE `Create Job
# Outputs`, which writes the digest artifact `Manifest` fans in on. So a dead
# scan skipped the digest artifact, `Manifest` failed at `Load Outputs`, and
# Sign, Gate, Promote and every stage-2 flavor were skipped behind it -- a
# 0/N night for an artifact that is not a promotion precondition
# (2026-08-16 nightly, guppy run 31921372675; tunaOS#1567, #1784).
#
# "Fail closed" still holds where it belongs: an image signature gates
# promotion (see "promotion requires the signing gate" below). An SBOM does
# not. Same line drawn for SBOM attestation in #1560/#1766.

REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
WORKFLOW="${REPO_ROOT}/.github/workflows/reusable-build-image.yml"
# The scan itself lives in scripts/generate-sbom.sh (#3061); the step only
# calls it, so the scan's own properties are asserted against the script.
SBOM_SCRIPT="${REPO_ROOT}/scripts/generate-sbom.sh"
# SBOM attestation lives in its own `workflow_run` workflow since #2282, so a
# transparency-log outage gets its own run conclusion and cannot turn a
# nightly that built everything red.
ATTEST_WORKFLOW="${REPO_ROOT}/.github/workflows/attest-sbom.yml"

@test "SBOM scans the squashed image view" {
  run grep -E -- '--scope squashed' "$SBOM_SCRIPT"
  [ "$status" -eq 0 ]
  run grep -E -- '--scope all-layers' "$WORKFLOW" "$SBOM_SCRIPT"
  [ "$status" -ne 0 ]
}

@test "SBOM output is still validated, not merely produced" {
  # Unchanged by the blocking/non-blocking switch: a scan that returns
  # something useless must still fail. An empty package list is the shape a
  # silently-degraded scan takes.
  grep -q 'length > 0' "$SBOM_SCRIPT"
  grep -q 'startswith("SPDX-")' "$SBOM_SCRIPT"
  grep -q 'if-no-files-found: error' "$WORKFLOW"
}

@test "a failed SBOM scan costs the SBOM, not the variant" {
  # The inverse of this file's original assertion -- see the header.
  run bash -c "sed -n '/- name: Generate SBOM/,/- name: Upload SBOM/p' '$WORKFLOW' | grep -c 'continue-on-error: true'"
  [ "$status" -eq 0 ]

  # ...and the soft failure must not be converted straight back into a hard
  # one. `Upload SBOM` carries `if-no-files-found: error`, so with the job
  # left green by continue-on-error it would otherwise run against a file
  # that was never written.
  grep -q "steps.sbom.outcome == 'success'" "$WORKFLOW"
}

@test "the scan is bounded by memory as well as by time" {
  # Two bounds, two different faults. `timeout-minutes` is enforced by the
  # runner agent and so cannot fire when the agent is the casualty (#1567:
  # the step overran its 20-minute limit by 51 minutes and uploaded no logs).
  # The wall clock added by #1572 catches a scan that is slow -- but on the
  # 2026-08-16 nightly the runner died at 7m56s, inside it, because the scan
  # was hungry rather than slow. GOMEMLIMIT is advisory; only a cgroup cap
  # makes the kernel kill syft instead of the agent.
  grep -q '^        timeout-minutes: 20$' "$WORKFLOW"
  grep -q 'timeout --kill-after' "$SBOM_SCRIPT"
  grep -q 'systemd-run' "$SBOM_SCRIPT"
  grep -q 'MemoryMax' "$SBOM_SCRIPT"
  grep -q 'MemorySwapMax=0' "$SBOM_SCRIPT"
}

@test "published images use keyless signing and signed SPDX attestations" {
  grep -q 'id-token: write' "$WORKFLOW"
  grep -q 'cosign sign "$index_ref"' "$WORKFLOW"
  # Attestation is a separate run, but it is still keyless and still verified.
  grep -q 'id-token: write' "$ATTEST_WORKFLOW"
  grep -q 'cosign attest --type spdxjson' "$ATTEST_WORKFLOW"
  grep -q 'cosign verify-attestation' "$ATTEST_WORKFLOW"
  # The project key (tunaOS#4695) signs images for devices; attestations stay
  # keyless only.
  run grep -E 'COSIGN_PRIVATE_KEY|SIGNING_SECRET' "$ATTEST_WORKFLOW"
  [ "$status" -ne 0 ]
}

@test "attestation cannot decide the build run's conclusion" {
  # `continue-on-error: true` was the old answer and it was not enough: it
  # keeps a job from failing the run it is DEFINED in, and the caller's
  # `uses:` job still reports the called workflow's aggregate result. Run
  # 33591594151 concluded failure with 27 of 30 jobs green (#2282).
  # Anchored past any `#`, so the incident write-ups that quote the command
  # in a comment do not read as the command itself.
  run grep -E '^[^#]*cosign attest' "$WORKFLOW"
  [ "$status" -ne 0 ]
  grep -q '^  workflow_run:' "$ATTEST_WORKFLOW"
}

@test "the signing key secret reaches only the key-sign script" {
  # The owner chose a project key for on-device verification (tunaOS#4695,
  # option B): containers/image cannot check the keyless identity. The key is
  # still the exception. Callers only pass it through, and in the build
  # workflow only the steps that run .github/scripts/cosign-key-sign.sh read it.
  run grep -R -n -E 'COSIGN_PRIVATE_KEY|SIGNING_SECRET' \
    "${REPO_ROOT}/.github/workflows" --exclude-dir=archive \
    --exclude=reusable-build-image.yml
  local stray
  stray="$(grep -v -E ':[[:space:]]+COSIGN_PRIVATE_KEY:( \$\{\{ secrets\.COSIGN_PRIVATE_KEY \}\})?$' <<<"$output" || true)"
  [ -z "$stray" ] || { echo "the signing key outside a secrets pass-through: $stray" >&2; return 1; }

  local readers
  readers="$(awk '
    /^      - name:/ { if (block ~ /secrets\.COSIGN_PRIVATE_KEY/) print name "|" (block ~ /cosign-key-sign\.sh/); name = $0; block = "" }
    /^  [a-z_-]+:$/  { if (block ~ /secrets\.COSIGN_PRIVATE_KEY/) print name "|" (block ~ /cosign-key-sign\.sh/); name = ""; block = "" }
    { block = block "\n" $0 }
    END { if (block ~ /secrets\.COSIGN_PRIVATE_KEY/) print name "|" (block ~ /cosign-key-sign\.sh/) }' "$WORKFLOW")"
  [ "$(wc -l <<<"$readers")" -eq 2 ]
  [ "$(grep -c '|1$' <<<"$readers")" -eq 2 ]
}

@test "promotion requires the signing gate" {
  # Asserted as membership, not as a byte-exact `needs:` line. The literal
  # `[manifest, sign, verify_boot, verify_asahi]` broke the moment
  # verify_desktop joined the gate (#2269) -- a test that fails when the gate
  # gets STRICTER is a test that argues against its own contract. What must
  # hold is that Promote waits on the signature and cannot start without it.
  needs=$(awk '/^  tag-image:/ {f=1} f && /^    needs: \[/ {print; exit}' "$WORKFLOW")
  [ -n "$needs" ]
  for job in manifest sign verify_boot verify_asahi; do
    echo "$needs" | grep -q "\b${job}\b" || {
      echo "Promote no longer needs ${job}: ${needs}" >&2
      return 1
    }
  done
  # Scoped to the Promote job's own `if:`. A file-wide grep passed here even
  # with Promote's guard deleted, because another job carries the same
  # expression on line 1171 -- so the old assertion could not have caught the
  # failure it was written to catch.
  guard=$(awk '/^  tag-image:/ {f=1} f && /^    runs-on:/ {exit} f' "$WORKFLOW")
  echo "$guard" | grep -q "needs.sign.result == 'success'" || {
    echo "Promote's own if: no longer requires a successful sign" >&2
    return 1
  }
}
