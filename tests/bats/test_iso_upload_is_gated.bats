#!/usr/bin/env bats
# No live ISO goes to R2. R2 storage and writes cost money, and users get media
# from GHCR instead: the browser builder streams the signed installer image,
# and Escape Hatch writes it.
#
# The ISO jobs still build, boot-gate and sign each ISO. They keep only the
# signed checksum evidence as workflow artifacts.

REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
VARIANT_WF="${REPO_ROOT}/.github/workflows/build-variant.yml"
ARTIFACTS_WF="${REPO_ROOT}/.github/workflows/reusable-build-artifacts.yml"
POLICY="${REPO_ROOT}/scripts/iso-delivery-policy.py"
CONFIG="${REPO_ROOT}/.github/build-config.yml"

setup() {
  TEST_TMPDIR="$(mktemp -d)"
}

teardown() {
  rm -rf "$TEST_TMPDIR"
}

@test "no ISO call site passes upload-r2" {
  run grep -rn 'upload-r2' "${REPO_ROOT}/.github/workflows"
  [ "$status" -ne 0 ]
}

@test "the ISO build has no R2 upload step and takes no R2 secret" {
  run grep -nE 'Cloudflare R2|rclone|secrets\.R2_|R2_BUCKET' "$ARTIFACTS_WF"
  [ "$status" -ne 0 ]
  run grep -nE 'secrets\.R2_|publish-isos' "$VARIANT_WF"
  [ "$status" -ne 0 ]
}

@test "the R2 ISO publisher and uploader are gone" {
  [ ! -e "${REPO_ROOT}/.github/workflows/publish-isos.yml" ]
  [ ! -e "${REPO_ROOT}/scripts/publish-iso-r2.sh" ]
  run grep -rn 'publish-iso-r2.sh' "${REPO_ROOT}/.github/workflows"
  [ "$status" -ne 0 ]
}

@test "the boot gate still runs before the ISO is signed" {
  local gate sign
  gate=$(grep -n 'name: "Boot gate: verify ISO readiness"' "$ARTIFACTS_WF" | head -1 | cut -d: -f1)
  sign=$(grep -n 'name: Checksum, sign, and verify ISO' "$ARTIFACTS_WF" | head -1 | cut -d: -f1)
  [ -n "$gate" ]
  [ -n "$sign" ]
  [ "$gate" -lt "$sign" ]
}

@test "the checked-in policy validates and cuts over exactly its listed targets" {
  yq -o=json '.' "$CONFIG" > "$TEST_TMPDIR/config.json"
  listed="$(yq '.iso_delivery.cutover_targets | length' "$CONFIG")"
  run "$POLICY" --config-json "$TEST_TMPDIR/config.json" validate

  [ "$status" -eq 0 ]
  [[ "$output" == *"${listed} cutover target(s)"* ]]
}

@test "nonempty cutover needs a committed qualification receipt" {
  cat > "$TEST_TMPDIR/config.json" <<'JSON'
{
  "iso_delivery": {
    "cutover_targets": [{
      "variant": "fish",
      "flavor": "gnome",
      "platform": "linux/amd64",
      "qualification": "browser-qualified",
      "qualified_at": "2026-10-18",
      "evidence": "sha256:0000000000000000000000000000000000000000000000000000000000000000"
    }],
    "retained_r2_isos": [
      "fish-gnome-latest.iso",
      "fish-gnome-20261018-x86_64.iso"
    ]
  },
  "iso_groups": [],
  "variants": [{
    "id": "fish",
    "platforms": ["linux/amd64"],
    "flavors": [
      {"id": "gnome", "build_image": true, "build_iso": true},
      {"id": "kde", "build_image": true, "build_iso": true}
    ]
  }]
}
JSON
  cat > "$TEST_TMPDIR/matrix.json" <<'JSON'
{"include":[
  {"variant":"fish","flavor":"gnome","platform":"linux/amd64"},
  {"variant":"fish","flavor":"kde","platform":"linux/amd64"}
]}
JSON

  run bash -c '"$1" --config-json "$2" annotate-target-matrix < "$3"' \
    _ "$POLICY" "$TEST_TMPDIR/config.json" "$TEST_TMPDIR/matrix.json"
  [ "$status" -ne 0 ]
  [[ "$output" != *"r2_cutover"* ]]

  jq '.iso_delivery.cutover_targets = []' "$TEST_TMPDIR/config.json" \
    > "$TEST_TMPDIR/restored.json"
  run bash -c '"$1" --config-json "$2" annotate-target-matrix < "$3"' \
    _ "$POLICY" "$TEST_TMPDIR/restored.json" "$TEST_TMPDIR/matrix.json"
  [ "$status" -eq 0 ]
  [ "$(jq -r '[.include[].r2_cutover] | all(. == false)' <<<"$output")" = "true" ]
}

@test "retention protects each exact ISO and both verification sidecars" {
  cat > "$TEST_TMPDIR/config.json" <<'JSON'
{
  "iso_delivery": {
    "cutover_targets": [],
    "retained_r2_isos": ["fish-gnome-20261018-x86_64.iso"]
  },
  "iso_groups": [],
  "variants": []
}
JSON

  run "$POLICY" --config-json "$TEST_TMPDIR/config.json" retention-filters
  [ "$status" -eq 0 ]
  [[ "$output" == *"- /fish-gnome-20261018-x86_64.iso"* ]]
  [[ "$output" == *"- /fish-gnome-20261018-x86_64.iso.sha256"* ]]
  [[ "$output" == *"- /fish-gnome-20261018-x86_64.iso.sigstore.json"* ]]
}
