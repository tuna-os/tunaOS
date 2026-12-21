#!/usr/bin/env bats
# install-desktop.sh's aarch64 package skip list (tunaOS#5425).
#
# Arch Linux ARM does not mirror libratbag and nvtop in its extra repo, so the
# marlin aarch64 desktops drop exactly those two names and nothing else. This
# runs the real filter block from install-desktop.sh (extracted, not
# reimplemented) under a stub uname, asserting:
#   - on aarch64 the two named packages are dropped, every other one is kept,
#   - on x86_64 the package list passes through unchanged.

REPO_ROOT="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}"
INSTALLER="${REPO_ROOT}/build_scripts/desktop/install-desktop.sh"

setup() {
  BIN="${BATS_TEST_TMPDIR}/bin"
  mkdir -p "$BIN"
  FILTER_BLOCK="$(awk '/\t# Arch Linux ARM mirrors extra/{f=1} /\t# The sync db baked/{f=0} f' "$INSTALLER")"
  [[ -n "$FILTER_BLOCK" ]]
}

run_filter() {
  printf '#!/usr/bin/env bash\necho %s\n' "$1" >"${BIN}/uname"
  chmod +x "${BIN}/uname"
  PATH="${BIN}:/usr/bin:/bin" run bash -c 'set -euo pipefail
    _TD_PKGS=(libratbag nvtop gnome-shell webkitgtk-6.0 nvtop-extra)
    '"$FILTER_BLOCK"'
    printf "%s\n" "${_TD_PKGS[@]}"'
}

@test "aarch64 drops libratbag and nvtop and keeps every other package" {
  run_filter aarch64
  [ "$status" -eq 0 ]
  [[ "$output" == *"Skipping libratbag"* ]]
  [[ "$output" == *"Skipping nvtop"* ]]
  [ "$(echo "$output" | grep -v '^Skipping')" = "$(printf 'gnome-shell\nwebkitgtk-6.0\nnvtop-extra')" ]
}

@test "x86_64 keeps the whole package list, including libratbag and nvtop" {
  run_filter x86_64
  [ "$status" -eq 0 ]
  [[ "$output" != *"Skipping"* ]]
  [ "$output" = "$(printf 'libratbag\nnvtop\ngnome-shell\nwebkitgtk-6.0\nnvtop-extra')" ]
}
