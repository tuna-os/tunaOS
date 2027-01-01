#!/usr/bin/env bats
# build_scripts/bootc/sigpolicy.sh: the on-device release-key policy (#4695),
# off unless TUNAOS_ENFORCE_SIGPOLICY=1.

REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
SCRIPT="${REPO_ROOT}/build_scripts/bootc/sigpolicy.sh"
REAL_POLICY="${REPO_ROOT}/tests/fixtures/ublue-common-policy.json"
CONTAINERFILES=(el10 overlay ubuntu debian arch opensuse gentoo wolfi final)

setup() {
  ROOT_DIR="${BATS_TEST_TMPDIR}/root"
  POLICY="${ROOT_DIR}/etc/containers/policy.json"
  REGD="${ROOT_DIR}/etc/containers/registries.d/tunaos-sigstore.yaml"
  KEY="${ROOT_DIR}/etc/pki/containers/tuna-os.pub"
  mkdir -p "${ROOT_DIR}/etc/containers"
  cp "$REAL_POLICY" "$POLICY"
  printf '#!/bin/sh\nexit 1\n' >"${BATS_TEST_TMPDIR}/skopeo"
  chmod +x "${BATS_TEST_TMPDIR}/skopeo"
}

run_sigpolicy() {
  TUNAOS_SYSROOT="$ROOT_DIR" TUNAOS_SKOPEO="${BATS_TEST_TMPDIR}/skopeo" \
    TUNAOS_ENFORCE_SIGPOLICY="$1" run bash "$SCRIPT"
}

# Every repository a variant publishes to, read from tunaos.toml itself.
expected_scopes() {
  python3 -c '
import sys, tomllib
with open(sys.argv[1], "rb") as f:
    variants = tomllib.load(f)["variants"]
names = set()
for name, v in variants.items():
    names.add(v.get("publish_name", name))
    names.update(v.get("aliases", []))
print("\n".join(sorted("ghcr.io/tuna-os/" + n for n in names)))
' "${REPO_ROOT}/tunaos.toml"
}

@test "sigpolicy: flag off changes nothing" {
  cp -a "$ROOT_DIR" "${BATS_TEST_TMPDIR}/before"
  run_sigpolicy 0
  [ "$status" -eq 0 ]
  diff -r "${BATS_TEST_TMPDIR}/before" "$ROOT_DIR"
}

@test "sigpolicy: a value other than 0 or 1 fails the build" {
  run_sigpolicy true
  [ "$status" -eq 2 ]
}

@test "sigpolicy: flag on adds one scope per published variant repository" {
  run_sigpolicy 1
  [ "$status" -eq 0 ]
  diff <(expected_scopes) <(jq -r '.transports.docker | keys[] | select(startswith("ghcr.io/tuna-os"))' "$POLICY" | sort)
  jq -e '[.transports.docker | to_entries[] | select(.key | startswith("ghcr.io/tuna-os/")) | .value
          == [{type: "sigstoreSigned", keyPath: "/etc/pki/containers/tuna-os.pub",
               signedIdentity: {type: "matchRepository"}}]] | all' "$POLICY"
  cmp "${REPO_ROOT}/icefish/keys/tuna-os.pub" "$KEY"
}

@test "sigpolicy: flag on keeps default and every existing scope" {
  run_sigpolicy 1
  [ "$status" -eq 0 ]
  diff <(jq -S . "$REAL_POLICY") \
    <(jq -S '.transports.docker |= with_entries(select(.key | startswith("ghcr.io/tuna-os/") | not))' "$POLICY")
}

@test "sigpolicy: flag on writes a registries.d entry for the same scopes" {
  run_sigpolicy 1
  [ "$status" -eq 0 ]
  diff <(expected_scopes) <(sed -n 's/^  \(ghcr\.io[^:]*\):$/\1/p' "$REGD" | sort)
  [ "$(grep -c '^    use-sigstore-attachments: true$' "$REGD")" -eq "$(expected_scopes | wc -l)" ]
}

@test "sigpolicy: running twice gives the same files" {
  run_sigpolicy 1
  cp -a "$ROOT_DIR" "${BATS_TEST_TMPDIR}/once"
  run_sigpolicy 1
  [ "$status" -eq 0 ]
  diff -r "${BATS_TEST_TMPDIR}/once" "$ROOT_DIR"
}

@test "sigpolicy: flag on fails without a policy to merge into" {
  rm "$POLICY"
  run_sigpolicy 1
  [ "$status" -eq 1 ]
}

@test "sigpolicy: flag on fails when skopeo cannot load the result" {
  printf '#!/bin/sh\necho "Error loading trust policy: nope" >&2\nexit 1\n' >"${BATS_TEST_TMPDIR}/skopeo"
  run_sigpolicy 1
  [ "$status" -eq 1 ]
}

@test "sigpolicy: every variant Containerfile runs it after the common copy and the repair" {
  local f file call other
  for f in "${CONTAINERFILES[@]}"; do
    file="${REPO_ROOT}/Containerfile.$f"
    grep -q '^ARG TUNAOS_ENFORCE_SIGPOLICY=0$' "$file"
    call="$(grep -nE '^ +(/run/context/build_scripts/bootc/|/run/tunaos-)sigpolicy\.sh$' "$file" | tail -1 | cut -d: -f1)"
    [ -n "$call" ]
    other="$(grep -nE '^COPY --from=common /system_files/shared /$|^[^#]*bootc/containers-policy\.sh' "$file" | tail -1 | cut -d: -f1)"
    [ -z "$other" ] || [ "$call" -gt "$other" ]
  done
  # Gentoo has two branches that each become a published image.
  [ "$(grep -c 'bootc/sigpolicy\.sh' "${REPO_ROOT}/Containerfile.gentoo")" -eq 2 ]
}

@test "sigpolicy: the local build passes the flag and no workflow turns it on" {
  grep -q 'TUNAOS_ENFORCE_SIGPOLICY' "${REPO_ROOT}/Justfile"
  grep -q -- '"TUNAOS_ENFORCE_SIGPOLICY=' "${REPO_ROOT}/scripts/build-image-inner.sh"
  run grep -r TUNAOS_ENFORCE_SIGPOLICY "${REPO_ROOT}/.github"
  [ "$status" -eq 1 ]
}
