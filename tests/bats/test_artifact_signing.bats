#!/usr/bin/env bats
# ISOs must be checksummed and keylessly signed after boot verification. The
# signed checksum is the evidence that the run keeps; no ISO goes to R2.

REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
WORKFLOW="${REPO_ROOT}/.github/workflows/reusable-build-artifacts.yml"

@test "ISO signing uses GitHub OIDC without a private key" {
  grep -q 'cosign sign-blob --bundle' "$WORKFLOW"
  grep -q 'cosign verify-blob' "$WORKFLOW"
  run grep -E 'COSIGN_PRIVATE_KEY|SIGNING_SECRET|COSIGN_PASSWORD' "$WORKFLOW"
  [ "$status" -ne 0 ]
}

@test "ISO boot gate precedes signing and the evidence upload" {
  boot=$(grep -n 'name: "Boot gate: verify ISO readiness"' "$WORKFLOW" | cut -d: -f1)
  sign=$(grep -n 'name: Checksum, sign, and verify ISO' "$WORKFLOW" | cut -d: -f1)
  artifact=$(grep -n 'name: Upload signed ISO artifact' "$WORKFLOW" | cut -d: -f1)
  [ "$boot" -lt "$sign" ]
  [ "$sign" -lt "$artifact" ]
}

@test "the signed ISO artifact carries the checksum and bundle sidecars" {
  grep -qF '*.iso.sha256' "$WORKFLOW"
  grep -qF '*.iso.sigstore.json' "$WORKFLOW"
}

@test "all reusable artifact callers grant OIDC token access" {
  command -v yq >/dev/null 2>&1 || skip "yq unavailable"
  # Per calling job, not a file-wide count: the image-build jobs grant
  # id-token too, so a count would pass with every artifact caller stripped.
  # A job's own permissions block replaces the workflow-level one.
  local wf job grant callers=0 missing=""
  for wf in "${REPO_ROOT}"/.github/workflows/*.yml; do
    while IFS=$'\t' read -r job grant; do
      [ -n "$job" ] || continue
      callers=$((callers + 1))
      [ "$grant" = "write" ] || missing="${missing} $(basename "$wf"):${job}=${grant}"
    done < <(yq -r '.permissions as $top | .jobs // {} | to_entries[]
      | select(.value.uses == "$/.github/workflows/reusable-build-artifacts.yml")
      | [.key, ((.value.permissions // $top // {})["id-token"] // "none")] | @tsv' "$wf")
  done
  echo "callers=${callers} missing:${missing}" >&2
  [ "$callers" -ge 3 ]
  [ -z "$missing" ]
}

@test "grouped ISOs are also signed with sidecars" {
  grouped="${REPO_ROOT}/.github/workflows/publish-iso-groups.yml"
  grep -q 'cosign sign-blob --bundle' "$grouped"
  grep -q 'cosign verify-blob' "$grouped"
  grep -q 'id-token: write' "$grouped"
  grep -q 'iso.sigstore.json' "$grouped"
}
