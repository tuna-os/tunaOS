#!/usr/bin/env bats
# verify_boot scripts extracted from reusable-build-image.yml — tunaOS#3061
# (plan item 4). The tests run the REAL scripts against stubbed
# sudo/apt-get/podman and assert the workflow steps call them.

REPO_ROOT="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}"
WORKFLOW="${REPO_ROOT}/.github/workflows/reusable-build-image.yml"

setup() {
  BIN="${BATS_TEST_TMPDIR}/bin"
  mkdir -p "$BIN"
  PATH="${BIN}:${PATH}"
  LOG="${BATS_TEST_TMPDIR}/calls"
  : >"$LOG"
  export LOG
  # sudo logs apt-get calls; `sudo sh -c 'command -v podman'` follows PODMAN_PRESENT.
  cat >"${BIN}/sudo" <<'EOF'
#!/usr/bin/env bash
case "$1" in
  apt-get) echo "apt-get $*" >>"$LOG" ;;
  sh) if [[ "${PODMAN_PRESENT:-0}" == 1 ]]; then echo /usr/local/bin/podman; else exit 1; fi ;;
  podman) echo "podman version 5.0" ;;
esac
EOF
  chmod +x "${BIN}/sudo"
  export GITHUB_OUTPUT="${BATS_TEST_TMPDIR}/out"
  export GITHUB_STEP_SUMMARY="${BATS_TEST_TMPDIR}/summary"
  : >"$GITHUB_OUTPUT"
  : >"$GITHUB_STEP_SUMMARY"
  mkdir -p "${BATS_TEST_TMPDIR}/work/verify-out"
  cd "${BATS_TEST_TMPDIR}/work"
}

@test "workflow steps call the extracted scripts" {
  for s in install-boot-gate-deps read-branding-verdict verify-boot-tier1-checks; do
    run grep -c -E "^        run: scripts/${s}\.sh$" "$WORKFLOW"
    [ "$output" -eq 1 ]
  done
}

@test "install-boot-gate-deps installs podman when root cannot find it" {
  run env PODMAN_PRESENT=0 bash "${REPO_ROOT}/scripts/install-boot-gate-deps.sh"
  [ "$status" -eq 0 ]
  grep -q "apt-get install -y .* podman" "$LOG"
}

@test "install-boot-gate-deps skips podman when already present" {
  run env PODMAN_PRESENT=1 bash "${REPO_ROOT}/scripts/install-boot-gate-deps.sh"
  [ "$status" -eq 0 ]
  [[ "$output" == *"podman already present: /usr/local/bin/podman"* ]]
  grep -q "apt-get install -y just jq" "$LOG"
  run grep -qw podman <(grep "apt-get install" "$LOG")
  [ "$status" -ne 0 ]
}

@test "read-branding-verdict passes a valid verdict and embeds the report" {
  echo "status=fail failed=a.b,c" >verify-out/branding-verdict.txt
  echo '{"x":1}' >verify-out/branding-report.json
  run bash "${REPO_ROOT}/scripts/read-branding-verdict.sh"
  [ "$status" -eq 0 ]
  grep -qx "verdict=status=fail failed=a.b,c" "$GITHUB_OUTPUT"
  grep -q '"x":1' "$GITHUB_STEP_SUMMARY"
}

@test "read-branding-verdict maps missing and malformed verdicts to absent" {
  run bash "${REPO_ROOT}/scripts/read-branding-verdict.sh"
  [ "$status" -eq 0 ]
  grep -qx "verdict=status=absent failed=-" "$GITHUB_OUTPUT"
  run grep -q '```json' "$GITHUB_STEP_SUMMARY"
  [ "$status" -ne 0 ]
  : >"$GITHUB_OUTPUT"
  echo "status=bogus failed=x" >verify-out/branding-verdict.txt
  run bash "${REPO_ROOT}/scripts/read-branding-verdict.sh"
  grep -qx "verdict=status=absent failed=-" "$GITHUB_OUTPUT"
}

@test "tier-1 checks report PASS when the serial log has the marker" {
  echo "TUNAOS_DESKTOP_CONTRACT_OK" >verify-out/serial.log
  run env IMAGE_VARIANT=yellowfin FLAVOR=gnome bash "${REPO_ROOT}/scripts/verify-boot-tier1-checks.sh"
  [ "$status" -eq 0 ]
  grep -q "yellowfin:gnome" "$GITHUB_STEP_SUMMARY"
  grep -q "contract: PASS" "$GITHUB_STEP_SUMMARY"
}

@test "tier-1 checks report UNVERIFIED without the marker or log" {
  run env IMAGE_VARIANT=yellowfin FLAVOR=gnome bash "${REPO_ROOT}/scripts/verify-boot-tier1-checks.sh"
  [ "$status" -eq 0 ]
  grep -q "UNVERIFIED / FAIL" "$GITHUB_STEP_SUMMARY"
}

@test "tier-1 checks resolve the desktop through tunaos_desktop_flavor" {
  run env IMAGE_VARIANT=yellowfin FLAVOR=gnome bash -c \
    "source ${REPO_ROOT}/scripts/lib/flavor-desktop.sh; tunaos_desktop_flavor gnome"
  expected="$output"
  run env IMAGE_VARIANT=yellowfin FLAVOR=gnome bash "${REPO_ROOT}/scripts/verify-boot-tier1-checks.sh"
  grep -qF "(${expected})" "$GITHUB_STEP_SUMMARY"
}
