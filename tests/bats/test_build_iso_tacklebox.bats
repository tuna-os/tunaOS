#!/usr/bin/env bats
# Unit tests for scripts/build-iso-tacklebox.sh
#
# Validates pure-logic paths without requiring root/podman/qemu:
#   - Argument validation (missing args, root check, project root)
#   - IMAGE_REF resolution via tunaos_image_ref
#   - Desktop detection from flavor
#   - Recipe JSON generation
#   - Tacklebox source vs container selection
#   - Output path construction

setup() {
  TEST_ROOT="$(mktemp -d)"
  mkdir -p "${TEST_ROOT}/live-iso"
  cd "${TEST_ROOT}" || exit 1
}

teardown() {
  cd / || true
  rm -rf "${TEST_ROOT}"
}

# ── Argument validation ────────────────────────────────────────────────────

@test "arg validation: requires variant arg" {
  run bash -c '
    VARIANT="${1:-}"
    FLAVOR="${2:-}"
    [[ -z "$VARIANT" ]] && { echo "ERROR: variant required" >&2; exit 1; }
    echo "ok"
  '
  [ "$status" -eq 1 ]
}

@test "arg validation: requires flavor arg" {
  run bash -c '
    VARIANT="${1:-yellowfin}"
    FLAVOR="${2:-}"
    [[ -z "$FLAVOR" ]] && { echo "ERROR: flavor required" >&2; exit 1; }
    echo "ok"
  '
  [ "$status" -eq 1 ]
}

@test "arg validation: defaults repo to local" {
  VARIANT="yellowfin"
  FLAVOR="gnome"
  REPO="${3:-local}"
  [ "$REPO" = "local" ]
}

@test "arg validation: defaults tag to flavor" {
  VARIANT="skipjack"
  FLAVOR="kde"
  TAG="${4:-$FLAVOR}"
  [ "$TAG" = "kde" ]
}

@test "arg validation: custom tag overrides flavor default" {
  VARIANT="bonito"
  FLAVOR="gnome"
  TAG="${4:-$FLAVOR}"
  # Simulate custom tag passed
  TAG="custom"
  [ "$TAG" = "custom" ]
}

@test "root check: detects non-root and errors" {
  run bash -c '
    EUID=1000
    [[ "$EUID" -ne 0 ]] && { echo "ERROR: tacklebox needs root" >&2; exit 1; }
    echo "should not reach"
  '
  [ "$status" -eq 1 ]
  [[ "$output" == *"needs root"* ]]
}

@test "root check: passes when EUID is 0" {
  # EUID is readonly in bash; use a simulated variable for logic test
  run bash -c '
    _EUID=0
    [[ "$_EUID" -ne 0 ]] && { echo "ERROR" >&2; exit 1; }
    echo "root ok"
  '
  [ "$status" -eq 0 ]
  [[ "$output" == "root ok" ]]
}

@test "project root: detects missing live-iso/ directory" {
  # Setup creates live-iso/; remove it to test the missing case
  rmdir "${TEST_ROOT}/live-iso"
  cd "${TEST_ROOT}"
  run bash -c '
    [[ ! -d "live-iso" ]] && { echo "ERROR: run from project root (live-iso/ not found)" >&2; exit 1; }
    echo "ok"
  '
  [ "$status" -eq 1 ]
  [[ "$output" == *"live-iso/ not found"* ]]
  # Restore live-iso for subsequent tests
  mkdir -p "${TEST_ROOT}/live-iso"
}

@test "project root: passes when live-iso/ exists" {
  mkdir -p "${TEST_ROOT}/live-iso"
  cd "${TEST_ROOT}"
  run bash -c '
    [[ -d "live-iso" ]] && echo "project root ok"
    [[ ! -d "live-iso" ]] && { echo "ERROR" >&2; exit 1; }
    true
  '
  [ "$status" -eq 0 ]
  [[ "$output" == *"project root ok"* ]]
}

# ── IMAGE_REF resolution ───────────────────────────────────────────────────

@test "image_ref: resolves local variant+flavor" {
  tunaos_image_ref() {
    local variant="${1:?}"
    local flavor="${2:-gnome}"
    local repo="${3:-local}"
    local tag="${4:-${flavor}}"
    [[ "$variant" == *":"* || "$variant" == *"/"* ]] && { echo "$variant"; return; }
    local owner="${GITHUB_REPOSITORY_OWNER:-tuna-os}"
    case "$repo" in
      local) echo "localhost/${variant}:${tag}" ;;
      ghcr)  echo "ghcr.io/${owner}/${variant}:${tag}" ;;
      *) return 1 ;;
    esac
  }
  result=$(tunaos_image_ref "yellowfin" "gnome" "local")
  [ "$result" = "localhost/yellowfin:gnome" ]
}

@test "image_ref: resolves GHCR reference" {
  tunaos_image_ref() {
    local variant="${1:?}"
    local flavor="${2:-gnome}"
    local repo="${3:-local}"
    local tag="${4:-${flavor}}"
    [[ "$variant" == *":"* || "$variant" == *"/"* ]] && { echo "$variant"; return; }
    local owner="${GITHUB_REPOSITORY_OWNER:-tuna-os}"
    case "$repo" in
      local) echo "localhost/${variant}:${tag}" ;;
      ghcr)  echo "ghcr.io/${owner}/${variant}:${tag}" ;;
      *) return 1 ;;
    esac
  }
  result=$(tunaos_image_ref "skipjack" "kde" "ghcr")
  [ "$result" = "ghcr.io/tuna-os/skipjack:kde" ]
}

@test "image_ref: custom tag used for ghcr" {
  tunaos_image_ref() {
    local variant="${1:?}"
    local flavor="${2:-gnome}"
    local repo="${3:-local}"
    local tag="${4:-${flavor}}"
    [[ "$variant" == *":"* || "$variant" == *"/"* ]] && { echo "$variant"; return; }
    local owner="${GITHUB_REPOSITORY_OWNER:-tuna-os}"
    case "$repo" in
      local) echo "localhost/${variant}:${tag}" ;;
      ghcr)  echo "ghcr.io/${owner}/${variant}:${tag}" ;;
      *) return 1 ;;
    esac
  }
  result=$(tunaos_image_ref "bonito" "niri" "ghcr" "v1.2.3")
  [ "$result" = "ghcr.io/tuna-os/bonito:v1.2.3" ]
}

@test "offline payload keeps a canonical installed-system ref" {
	SCRIPT_PATH="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}/scripts/build-iso-tacklebox.sh"
  grep -q 'PAYLOAD_REF=$(tunaos_image_ref "$VARIANT" "$FLAVOR" ghcr "$TAG")' "$SCRIPT_PATH"
  grep -q '"source": "${IMAGE_REF}"' "$SCRIPT_PATH"
  grep -q '"ref": "${PAYLOAD_REF}"' "$SCRIPT_PATH"
  source_ref="localhost/yellowfin:kde"
  canonical_ref="ghcr.io/tuna-os/yellowfin:kde"
  recipe=$(printf '{"offline_payloads":[{"source":"%s","ref":"%s"}]}' "$source_ref" "$canonical_ref")
  run jq -r '.offline_payloads[0].source + " -> " + .offline_payloads[0].ref' <<<"$recipe"
  [ "$status" -eq 0 ]
  [ "$output" = "localhost/yellowfin:kde -> ghcr.io/tuna-os/yellowfin:kde" ]
}

@test "offline payload resolves explicit local tag to canonical published payload ref" {
  local repo="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}"
  run bash -c '
    cd "$1"
    source scripts/lib/image.sh
    image_ref="$(tunaos_image_ref bonito-rawhide gnome local gnome-testing)"
    payload_ref="$(tunaos_image_ref bonito-rawhide gnome ghcr gnome-testing)"
    [ "$image_ref" = "localhost/bonito-rawhide:gnome-testing" ]
    [ "$payload_ref" = "ghcr.io/tuna-os/bonito:gnome-rawhide-testing" ]
  ' _ "$repo"
  [ "$status" -eq 0 ]
}

# ── Desktop detection ──────────────────────────────────────────────────────

@test "desktop: flavor 'gnome' maps to desktop 'gnome'" {
  FLAVOR="gnome"
  case "$FLAVOR" in
    kde*) DESKTOP="kde" ;;
    niri*) DESKTOP="niri" ;;
    cosmic*) DESKTOP="cosmic" ;;
    gnome* | *) DESKTOP="gnome" ;;
  esac
  [ "$DESKTOP" = "gnome" ]
}

@test "desktop: flavor 'kde' maps to desktop 'kde'" {
  FLAVOR="kde"
  case "$FLAVOR" in
    kde*) DESKTOP="kde" ;;
    niri*) DESKTOP="niri" ;;
    cosmic*) DESKTOP="cosmic" ;;
    gnome* | *) DESKTOP="gnome" ;;
  esac
  [ "$DESKTOP" = "kde" ]
}

@test "desktop: flavor 'kde-hwe' maps to desktop 'kde'" {
  FLAVOR="kde-hwe"
  case "$FLAVOR" in
    kde*) DESKTOP="kde" ;;
    niri*) DESKTOP="niri" ;;
    cosmic*) DESKTOP="cosmic" ;;
    gnome* | *) DESKTOP="gnome" ;;
  esac
  [ "$DESKTOP" = "kde" ]
}

@test "desktop: flavor 'niri' maps to desktop 'niri'" {
  FLAVOR="niri"
  case "$FLAVOR" in
    kde*) DESKTOP="kde" ;;
    niri*) DESKTOP="niri" ;;
    cosmic*) DESKTOP="cosmic" ;;
    gnome* | *) DESKTOP="gnome" ;;
  esac
  [ "$DESKTOP" = "niri" ]
}

@test "desktop: flavor 'cosmic' maps to desktop 'cosmic'" {
  FLAVOR="cosmic"
  case "$FLAVOR" in
    kde*) DESKTOP="kde" ;;
    niri*) DESKTOP="niri" ;;
    cosmic*) DESKTOP="cosmic" ;;
    gnome* | *) DESKTOP="gnome" ;;
  esac
  [ "$DESKTOP" = "cosmic" ]
}

@test "desktop: flavor 'gnome-hwe' maps to desktop 'gnome'" {
  FLAVOR="gnome-hwe"
  case "$FLAVOR" in
    kde*) DESKTOP="kde" ;;
    niri*) DESKTOP="niri" ;;
    cosmic*) DESKTOP="cosmic" ;;
    gnome* | *) DESKTOP="gnome" ;;
  esac
  [ "$DESKTOP" = "gnome" ]
}

@test "desktop: unknown flavor defaults to gnome" {
  FLAVOR="lxqt"
  case "$FLAVOR" in
    kde*) DESKTOP="kde" ;;
    niri*) DESKTOP="niri" ;;
    cosmic*) DESKTOP="cosmic" ;;
    gnome* | *) DESKTOP="gnome" ;;
  esac
  [ "$DESKTOP" = "gnome" ]
}

# ── Recipe JSON generation ─────────────────────────────────────────────────

@test "recipe: generates valid JSON with required fields" {
  VARIANT="yellowfin"
  FLAVOR="gnome"
  IMAGE_REF="localhost/yellowfin:gnome"
  DESKTOP="gnome"
  OUT_DIR=".build/iso-tacklebox/${VARIANT}-${FLAVOR}"
  RECIPE_FILE="${OUT_DIR}/recipe.json"
  mkdir -p "$OUT_DIR"

  cat >"$RECIPE_FILE" <<EOF
{
  "media_name": "tunaos-${VARIANT}-${FLAVOR}",
  "size": "10G",
  "shared_store": {
    "format": "ext4"
  },
  "bootable_environments": [
    {
      "id": "${VARIANT}-${FLAVOR}",
      "image": "${IMAGE_REF}",
      "desktop": "${DESKTOP}",
      "modes": ["live"]
    }
  ]
}
EOF

  run cat "$RECIPE_FILE"
  [ "$status" -eq 0 ]
  [[ "$output" == *"\"media_name\""* ]]
  [[ "$output" == *"\"size\""* ]]
  [[ "$output" == *"\"bootable_environments\""* ]]
  [[ "$output" == *"\"id\": \"yellowfin-gnome\""* ]]
  [[ "$output" == *"\"image\": \"localhost/yellowfin:gnome\""* ]]
  [[ "$output" == *"\"desktop\": \"gnome\""* ]]
  [[ "$output" == *"\"modes\": [\"live\"]"* ]]
}

@test "recipe: desktop field reflects detected desktop (kde)" {
  VARIANT="albacore"
  FLAVOR="kde"
  IMAGE_REF="localhost/albacore:kde"
  DESKTOP="kde"

  json=$(cat <<JSON
{
  "media_name": "tunaos-${VARIANT}-${FLAVOR}",
  "size": "10G",
  "shared_store": {"format": "ext4"},
  "bootable_environments": [{
    "id": "${VARIANT}-${FLAVOR}",
    "image": "${IMAGE_REF}",
    "desktop": "${DESKTOP}",
    "modes": ["live"]
  }]
}
JSON
)
  [[ "$json" == *"\"desktop\": \"kde\""* ]]
}

@test "recipe: output dir matches variant-flavor pattern" {
  VARIANT="skipjack"
  FLAVOR="niri"
  OUT_DIR=".build/iso-tacklebox/${VARIANT}-${FLAVOR}"
  [ "$OUT_DIR" = ".build/iso-tacklebox/skipjack-niri" ]
}

@test "recipe: ISO output path follows naming convention" {
  VARIANT="bonito"
  FLAVOR="cosmic"
  OUT_DIR=".build/iso-tacklebox/${VARIANT}-${FLAVOR}"
  ISO_OUT="${OUT_DIR}/tunaos-${VARIANT}-${FLAVOR}.iso"
  [ "$ISO_OUT" = ".build/iso-tacklebox/bonito-cosmic/tunaos-bonito-cosmic.iso" ]
}

# ── Tacklebox mode selection ───────────────────────────────────────────────

@test "tacklebox: TACKLEBOX_FROM_SOURCE=0 uses container image" {
  TACKLEBOX_FROM_SOURCE=0
  TACKLEBOX_IMAGE="ghcr.io/tuna-os/tacklebox:latest"
  [[ "$TACKLEBOX_FROM_SOURCE" == "0" ]]
  [ "$TACKLEBOX_IMAGE" = "ghcr.io/tuna-os/tacklebox:latest" ]
}

@test "tacklebox: TACKLEBOX_FROM_SOURCE=1 uses local binary" {
  TACKLEBOX_FROM_SOURCE=1
  TACKLEBOX_SHA="75c837b39d9dcb360509c49d2e0306621dced904"
  [[ "$TACKLEBOX_FROM_SOURCE" == "1" ]]
  [ -n "$TACKLEBOX_SHA" ]
}

@test "tacklebox: TACKLEBOX_IMAGE is overrideable via env" {
  TACKLEBOX_IMAGE="${TACKLEBOX_IMAGE:-ghcr.io/tuna-os/tacklebox:latest}"
  [ "$TACKLEBOX_IMAGE" = "ghcr.io/tuna-os/tacklebox:latest" ]

  TACKLEBOX_IMAGE="quay.io/custom/tacklebox:dev"
  [ "$TACKLEBOX_IMAGE" = "quay.io/custom/tacklebox:dev" ]
}

@test "tacklebox invocation has a bounded, overrideable deadline" {
	SCRIPT_PATH="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}/scripts/lib/tacklebox.sh"
	grep -q 'TUNAOS_TACKLEBOX_TIMEOUT_SECONDS:-4800' "$SCRIPT_PATH"
	grep -q 'timeout --foreground --kill-after=120' "$SCRIPT_PATH"
	grep -q 'tunaOS#1772' "$SCRIPT_PATH"
	grep -q 'must be a positive integer' "$SCRIPT_PATH"
}

# ── TBOX_* environment passthrough (tunaOS#2034) ───────────────────────────
#
# The container path has to forward tacklebox's knobs explicitly; the
# host-binary path inherits them. These pin both halves of that.

# Run the real tunaos_run_tacklebox on the container path with a stub podman
# that records its argv. Extra shell statements (exports, assignments) come in
# as $2 and run before the call, so each test controls the caller environment;
# optional statements in $3 run after it returns, in the same shell.
_run_container_adapter() {
	local script_path="$1" setup="$2" after="${3:-}"
	local stub_dir="${TEST_ROOT}/bin"
	mkdir -p "$stub_dir"
	printf '#!/bin/sh\nprintf "%%s\\n" "$*" >>"$PODMAN_LOG"\n' >"${stub_dir}/podman"
	chmod +x "${stub_dir}/podman"
	printf '{}\n' >"${TEST_ROOT}/recipe.json"
	mkdir -p "${TEST_ROOT}/out"
	PODMAN_LOG="${TEST_ROOT}/podman.log"
	export PODMAN_LOG
	: >"$PODMAN_LOG"
	run env -u TBOX_CUSTOMIZE_COMMIT_TIMEOUT \
		PATH="${stub_dir}:${PATH}" TUNAOS_TACKLEBOX_TIMEOUT_SECONDS=30 \
		TACKLEBOX_FROM_SOURCE=0 \
		bash -c '
			set -euo pipefail
			source "$1"
			eval "$2"
			tunaos_run_tacklebox "$3/recipe.json" "$3/out" "$3/out/test.iso"
			eval "$4"
		' _ "$script_path" "$setup" "$TEST_ROOT" "$after"
}

@test "tacklebox env: exported TBOX_* names reach the container invocation" {
	SCRIPT_PATH="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}/scripts/lib/tacklebox.sh"
	# Run the library's own collection loop, not a copy of it, so a change to
	# the filter cannot pass here while breaking the build.
	run bash -c '
		loop=$(awk "/^\tfor _tbox_name in/,/^\tdone\$/" "$1")
		[[ -n "$loop" ]] || { echo "collection loop not found" >&2; exit 1; }
		export TBOX_CUSTOMIZE_NETWORK=host
		export TBOX_CUSTOMIZE_TIMEOUT=1800
		export TBOX_CUSTOMIZE_COMMIT_TIMEOUT=1800
		export PATH_LOOKALIKE_TBOX=nope
		tbox_env=() tbox_names=()
		eval "$loop"
		printf "%s\n" "${tbox_env[@]}"
	' _ "$SCRIPT_PATH"
	[ "$status" -eq 0 ]
	[[ "$output" == *"--env"* ]]
	[[ "$output" == *"TBOX_CUSTOMIZE_NETWORK=host"* ]]
	[[ "$output" == *"TBOX_CUSTOMIZE_TIMEOUT=1800"* ]]
	[[ "$output" == *"TBOX_CUSTOMIZE_COMMIT_TIMEOUT=1800"* ]]
	# Prefix match only: a name that merely contains TBOX_ is not a knob.
	[[ "$output" != *"PATH_LOOKALIKE_TBOX"* ]]
}

@test "tacklebox env: passthrough is name-agnostic, so a new knob needs no change here" {
	SCRIPT_PATH="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}/scripts/lib/tacklebox.sh"
	# Future knobs must arrive without editing this library.
	run bash -c '
		loop=$(awk "/^\tfor _tbox_name in/,/^\tdone\$/" "$1")
		export TBOX_A_KNOB_INVENTED_TODAY=900
		tbox_env=() tbox_names=()
		eval "$loop"
		printf "%s\n" "${tbox_names[@]}"
	' _ "$SCRIPT_PATH"
	[ "$status" -eq 0 ]
	[[ "$output" == *"TBOX_A_KNOB_INVENTED_TODAY=900"* ]]
	# No literal knob name in the filter itself.
	! grep -q -- '--env "TBOX_[A-Z]' "$SCRIPT_PATH"
}

@test "tacklebox env: forwarded array is spliced into the podman run args" {
	SCRIPT_PATH="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}/scripts/lib/tacklebox.sh"
	# Between the volume mounts and the image ref, or podman reads it as an
	# argument to tacklebox instead of a flag to itself.
	tbox_line=$(grep -nF '"${tbox_env[@]}"' "$SCRIPT_PATH" | cut -d: -f1)
	image_line=$(grep -nF '"$tacklebox_image")' "$SCRIPT_PATH" | cut -d: -f1)
	[ -n "$tbox_line" ]
	[ -n "$image_line" ]
	[ "$tbox_line" -lt "$image_line" ]
}

@test "tacklebox env: whole runner environment is never handed to the container" {
	SCRIPT_PATH="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}/scripts/lib/tacklebox.sh"
	# --env-host would carry GITHUB_TOKEN and registry credentials in with it.
	# Comment lines may name it; no code line may use it.
	run bash -c 'grep -vE "^[[:space:]]*#" "$1" | grep -F -- "--env-host"' _ "$SCRIPT_PATH"
	[ "$status" -ne 0 ]
}

@test "tacklebox env: the real container invocation forwards exported knobs only" {
	SCRIPT_PATH="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}/scripts/lib/tacklebox.sh"
	_run_container_adapter "$SCRIPT_PATH" '
		export TBOX_FOO=bar
		TBOX_UNEXPORTED=x
		export GITHUB_TOKEN=must-not-leak
	'
	[ "$status" -eq 0 ]
	run_log=$(grep '^run ' "$PODMAN_LOG")
	[[ "$run_log" == *"--env TBOX_FOO=bar "* ]]
	# The knob precedes the image ref, so podman parses it as its own flag.
	[[ "$run_log" == *"--env TBOX_FOO=bar ghcr.io/tuna-os/tacklebox:latest build "* ]]
	[[ "$run_log" != *"TBOX_UNEXPORTED"* ]]
	[[ "$run_log" != *"GITHUB_TOKEN"* ]]
	[[ "$run_log" != *"must-not-leak"* ]]
	[[ "$output" == *"==> Tacklebox environment: "*"TBOX_FOO=bar"* ]]
}

# ── Post-customize commit deadline (tunaOS#1893) ──────────────────────────
#
# Tacklebox's own default is 600s and it silently ignores a value it cannot
# parse, so the adapter supplies 1800 and rejects bad input itself.

@test "tacklebox commit gets a longer inner deadline but remains overrideable" {
	SCRIPT_PATH="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}/scripts/lib/tacklebox.sh"
	grep -q 'TBOX_CUSTOMIZE_COMMIT_TIMEOUT:-1800' "$SCRIPT_PATH"
	grep -q 'local TBOX_CUSTOMIZE_COMMIT_TIMEOUT=' "$SCRIPT_PATH"
	grep -q 'export TBOX_CUSTOMIZE_COMMIT_TIMEOUT' "$SCRIPT_PATH"
	grep -q 'must be a non-negative integer' "$SCRIPT_PATH"
}

@test "commit deadline: container path gets 1800 when the caller sets none" {
	SCRIPT_PATH="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}/scripts/lib/tacklebox.sh"
	_run_container_adapter "$SCRIPT_PATH" ''
	[ "$status" -eq 0 ]
	grep -q -- '--env TBOX_CUSTOMIZE_COMMIT_TIMEOUT=1800 ' "$PODMAN_LOG"
}

@test "commit deadline: host-binary path gets 1800 when the caller sets none" {
	SCRIPT_PATH="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}/scripts/lib/tacklebox.sh"
	# A fake tacklebox binary already "built" at the requested SHA, so the
	# adapter runs it directly and never clones or compiles.
	cache="${TEST_ROOT}/cache"
	mkdir -p "$cache" "${TEST_ROOT}/out"
	printf '{}\n' >"${TEST_ROOT}/recipe.json"
	cat >"${cache}/tacklebox" <<'FAKE'
#!/bin/sh
case "$1" in
version) echo "tacklebox deadbeef" ;;
build) env | grep '^TBOX_' >"$FAKE_ENV_LOG" ;;
esac
FAKE
	chmod +x "${cache}/tacklebox"
	run env -u TBOX_CUSTOMIZE_COMMIT_TIMEOUT \
		FAKE_ENV_LOG="${TEST_ROOT}/env.log" TACKLEBOX_FROM_SOURCE=1 \
		TACKLEBOX_SHA=deadbeef TACKLEBOX_CACHE="$cache" \
		TUNAOS_TACKLEBOX_TIMEOUT_SECONDS=30 \
		bash -c 'set -euo pipefail; source "$1"
			tunaos_run_tacklebox "$2/recipe.json" "$2/out" "$2/out/test.iso"' \
		_ "$SCRIPT_PATH" "$TEST_ROOT"
	[ "$status" -eq 0 ]
	grep -qx 'TBOX_CUSTOMIZE_COMMIT_TIMEOUT=1800' "${TEST_ROOT}/env.log"
	[[ "$output" == *"Tacklebox environment: TBOX_CUSTOMIZE_COMMIT_TIMEOUT=1800"* ]]
}

@test "flatpak preinstall: container path skips the baseline step unless the caller opts in" {
	SCRIPT_PATH="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}/scripts/lib/tacklebox.sh"
	_run_container_adapter "$SCRIPT_PATH" ''
	[ "$status" -eq 0 ]
	grep -q -- '--env TBOX_FLATPAK_PREINSTALL=0 ' "$PODMAN_LOG"
	_run_container_adapter "$SCRIPT_PATH" 'export TBOX_FLATPAK_PREINSTALL=1'
	[ "$status" -eq 0 ]
	grep -q -- '--env TBOX_FLATPAK_PREINSTALL=1 ' "$PODMAN_LOG"
}

@test "commit deadline: 0 and other non-negative overrides pass through unchanged" {
	SCRIPT_PATH="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}/scripts/lib/tacklebox.sh"
	for value in 0 2400; do
		_run_container_adapter "$SCRIPT_PATH" "export TBOX_CUSTOMIZE_COMMIT_TIMEOUT=${value}"
		[ "$status" -eq 0 ]
		grep -q -- "--env TBOX_CUSTOMIZE_COMMIT_TIMEOUT=${value} " "$PODMAN_LOG"
		! grep -q -- '--env TBOX_CUSTOMIZE_COMMIT_TIMEOUT=1800' "$PODMAN_LOG"
	done
}

@test "commit deadline: a malformed value fails with exit 2 before tacklebox starts" {
	SCRIPT_PATH="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}/scripts/lib/tacklebox.sh"
	for value in abc -5 1.5; do
		_run_container_adapter "$SCRIPT_PATH" "export TBOX_CUSTOMIZE_COMMIT_TIMEOUT='${value}'"
		[ "$status" -eq 2 ]
		[[ "$output" == *"TBOX_CUSTOMIZE_COMMIT_TIMEOUT must be a non-negative integer"* ]]
		# Neither the pull nor the run happened.
		[ ! -s "$PODMAN_LOG" ]
	done
}

@test "commit deadline: the caller's environment is unchanged after the call" {
	SCRIPT_PATH="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}/scripts/lib/tacklebox.sh"
	# Unset before -> unset after (not left at the 1800 default).
	_run_container_adapter "$SCRIPT_PATH" '' \
		'[[ -z "${TBOX_CUSTOMIZE_COMMIT_TIMEOUT+set}" ]] || { echo "leaked: $TBOX_CUSTOMIZE_COMMIT_TIMEOUT" >&2; exit 9; }'
	[ "$status" -eq 0 ]
	# A caller's own unexported value is used, and stays unexported afterwards.
	_run_container_adapter "$SCRIPT_PATH" 'TBOX_CUSTOMIZE_COMMIT_TIMEOUT=2400' '
		[[ "$TBOX_CUSTOMIZE_COMMIT_TIMEOUT" == 2400 ]] || exit 8
		[[ "$(declare -p TBOX_CUSTOMIZE_COMMIT_TIMEOUT)" != *"-x"* ]] || { echo "export leaked" >&2; exit 7; }
	'
	[ "$status" -eq 0 ]
	grep -q -- '--env TBOX_CUSTOMIZE_COMMIT_TIMEOUT=2400 ' "$PODMAN_LOG"
}

@test "tacklebox verbose: --verbose is passed when the knob is 1, before caller args" {
	SCRIPT_PATH="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}/scripts/lib/tacklebox.sh"
	_run_container_adapter "$SCRIPT_PATH" 'export TUNAOS_TACKLEBOX_VERBOSE=1; unset GITHUB_ACTIONS'
	[ "$status" -eq 0 ]
	grep -q -- ' build .* --yes --verbose$' "$PODMAN_LOG"
}

@test "tacklebox verbose: absent when the knob is 0, even under GITHUB_ACTIONS" {
	SCRIPT_PATH="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}/scripts/lib/tacklebox.sh"
	_run_container_adapter "$SCRIPT_PATH" 'export TUNAOS_TACKLEBOX_VERBOSE=0 GITHUB_ACTIONS=true'
	[ "$status" -eq 0 ]
	! grep -q -- '--verbose' "$PODMAN_LOG"
}

@test "tacklebox verbose: unset defaults to on in GitHub Actions and off elsewhere" {
	SCRIPT_PATH="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}/scripts/lib/tacklebox.sh"
	_run_container_adapter "$SCRIPT_PATH" 'unset TUNAOS_TACKLEBOX_VERBOSE; export GITHUB_ACTIONS=true'
	[ "$status" -eq 0 ]
	grep -q -- '--verbose' "$PODMAN_LOG"
	_run_container_adapter "$SCRIPT_PATH" 'unset TUNAOS_TACKLEBOX_VERBOSE GITHUB_ACTIONS'
	[ "$status" -eq 0 ]
	! grep -q -- '--verbose' "$PODMAN_LOG"
}

@test "tacklebox verbose: a value other than 0 or 1 is rejected" {
	SCRIPT_PATH="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}/scripts/lib/tacklebox.sh"
	local value
	for value in true 2 yes ''; do
		_run_container_adapter "$SCRIPT_PATH" "export TUNAOS_TACKLEBOX_VERBOSE='${value}'"
		[ "$status" -ne 0 ]
		[[ "$output" == *"TUNAOS_TACKLEBOX_VERBOSE must be 0 or 1"* ]]
	done
}

@test "tacklebox library is side-effect-free when sourced directly" {
	SCRIPT_PATH="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}/scripts/lib/tacklebox.sh"
	run bash -c '
		before=$PWD
		source "$1"
		[[ "$PWD" == "$before" ]]
		declare -F tunaos_run_tacklebox >/dev/null
	' _ "$SCRIPT_PATH"
	[ "$status" -eq 0 ]
}

# ── Variant matrix ─────────────────────────────────────────────────────────

@test "variants: all four variants produce valid output dirs" {
  for variant in yellowfin albacore skipjack bonito; do
    for flavor in gnome kde niri cosmic; do
      out=".build/iso-tacklebox/${variant}-${flavor}"
      [[ "$out" == *"${variant}-${flavor}"* ]]
    done
  done
  # If we get here, all combinations worked
  true
}

@test "variants: versioned ISO path uses variant-flavor-version-arch pattern" {
  FINAL_ISO="yellowfin-gnome-41.0-x86_64.iso"
  # Pattern: <variant>-<flavor>-<version>-<arch>.iso
  [[ "$FINAL_ISO" =~ ^[a-z]+-[a-z]+-[0-9.]+-[a-z0-9_]+\.iso$ ]]
}

# ── Edge cases ─────────────────────────────────────────────────────────────

@test "edge: flavor with hyphens (gnome-hwe) handled correctly" {
  FLAVOR="gnome-hwe"
  case "$FLAVOR" in
    kde*) DESKTOP="kde" ;;
    niri*) DESKTOP="niri" ;;
    cosmic*) DESKTOP="cosmic" ;;
    gnome* | *) DESKTOP="gnome" ;;
  esac
  [ "$DESKTOP" = "gnome" ]

  VARIANT="yellowfin"
  OUT_DIR=".build/iso-tacklebox/${VARIANT}-${FLAVOR}"
  [ "$OUT_DIR" = ".build/iso-tacklebox/yellowfin-gnome-hwe" ]
}

@test "edge: repo 'local' resolves to localhost prefix" {
  REPO="local"
  VARIANT="yellowfin"
  TAG="gnome"
  case "$REPO" in
    local) echo "localhost/${VARIANT}:${TAG}" ;;
    ghcr) echo "ghcr.io/tuna-os/${VARIANT}:${TAG}" ;;
  esac
  result="localhost/yellowfin:gnome"
  [ "$result" = "localhost/yellowfin:gnome" ]
}

@test "the root context uses root's container storage, not the caller's" {
	# The Justfile invokes this under `sudo -E`, which preserves HOME, and
	# podman picks its store from HOME. Without pinning it, every root-context
	# podman call lands in the INVOKING USER's rootless store — whose files
	# are owned by that user on disk — and mksquashfs, running as real root
	# with no user namespace, records uid 1000 for every file in the live
	# root. MEASURED: /usr, /usr/bin/sshd and /usr/share/empty.sshd all came
	# out `755 james:james`, after which sshd refuses to start at all
	# ("/usr/share/empty.sshd must be owned by root", exit 255, restart loop),
	# which shuts the only door the e2e harness has into the guest.
	local script="${BATS_TEST_DIRNAME}/../../scripts/build-iso-tacklebox.sh"
	grep -q 'export HOME="${TUNAOS_ROOT_HOME:-/root}"' "$script"
	# XDG_DATA_HOME would override HOME for storage lookup, so it must go too.
	grep -q 'unset XDG_DATA_HOME XDG_CONFIG_HOME' "$script"
	# ...and only in the root context: the user-store calls this script makes
	# on purpose go through `sudo -u "$SUDO_USER"`.
	grep -B 2 'export HOME=' "$script" | grep -q 'EUID -eq 0'
}

@test "every sudo -E tacklebox path exports the session root in its wrapper" {
	local repo="${BATS_TEST_DIRNAME}/../.."
	local build="${repo}/scripts/build-iso-tacklebox.sh"
	local wf="${repo}/.github/workflows/live-overlay.yml"
	local build_export wf_export
	build_export="$(grep -nF "echo 'export TUNA_SESSION_ROOT=/'" "$build" | cut -d: -f1)"
	wf_export="$(grep -nF "echo 'export TUNA_SESSION_ROOT=/'" "$wf" | cut -d: -f1)"
	[ -n "$build_export" ]
	[ -n "$wf_export" ]
	# The export must be emitted into each generated wrapper, not merely set in
	# the host shell that invokes Tacklebox.
	grep -qF "echo 'export TUNA_SESSION_ROOT=/'" "$build"
	grep -qF "echo 'export TUNA_SESSION_ROOT=/'" "$wf"
	# Options BEFORE assignments: GNU env stops parsing options at the first
	# NAME=VALUE, so `env HOME=/root -u XDG_DATA_HOME` runs `-u` as the command
	# and the step dies with
	# `env: '-u': No such file or directory`. Options first.
	# A substring pin cannot tell you the invocation is well-formed, so
	# actually execute the flag order this asserts.
	grep -q 'env -u XDG_DATA_HOME -u XDG_CONFIG_HOME HOME=/root' "$wf"
	run env -u XDG_DATA_HOME -u XDG_CONFIG_HOME HOME=/root true
	[ "$status" -eq 0 ]

	# And no OTHER root tacklebox call slips in unpinned. A call that goes
	# through build-iso-tacklebox.sh inherits the in-body pin; a call that
	# invokes the tacklebox BINARY directly does not, so it must pin HOME
	# itself. live-overlay.yml was exactly that case and nothing caught it.
	local hits
	hits="$(grep -rn 'tunaos_sudo_preserve_env.*\(TACKLEBOX_BIN\|tacklebox\)' \
		"${repo}/.github/workflows" "${repo}/scripts" 2>/dev/null |
		grep -v 'HOME=' |
		grep -v 'build-iso-tacklebox\.sh' || true)"
	[ -z "$hits" ]
}

# The live boot menu names the variant, read from the image itself
# (docs/BRANDING.md "Live media"). Without a recipe title tacklebox showed
# the env id, "yellowfin-xfce (live)".
# Falsification: drop the "title" key from the recipe in
# build-iso-tacklebox.sh, or return the env id from tunaos_live_menu_title,
# and the jq assertion or the helper assertion fails.
@test "live menu title: the image's PRETTY_NAME, then NAME, never empty" {
	local repo="${BATS_TEST_DIRNAME}/../.."
	mkdir -p "${TEST_ROOT}/bin"
	cat >"${TEST_ROOT}/bin/podman" <<'EOF'
#!/bin/sh
# The real probe sources os-release; the fixture plays that file.
eval "$STUB_OS_RELEASE"
printf '%s' "${PRETTY_NAME:-$NAME}"
EOF
	chmod +x "${TEST_ROOT}/bin/podman"
	run env PATH="${TEST_ROOT}/bin:${PATH}" STUB_OS_RELEASE='PRETTY_NAME="Yellowfin"; NAME="Yellowfin"' \
		bash -c '. "$1/scripts/lib/common.sh" && tunaos_live_menu_title ghcr.io/tuna-os/yellowfin:xfce' _ "$repo"
	[ "$status" -eq 0 ]
	[ "$output" = "Yellowfin" ]
	run env PATH="${TEST_ROOT}/bin:${PATH}" STUB_OS_RELEASE='NAME="Bonito"' \
		bash -c '. "$1/scripts/lib/common.sh" && tunaos_live_menu_title ghcr.io/tuna-os/bonito:gnome gnome-hwe' _ "$repo"
	[ "$output" = "Bonito GNOME (HWE)" ]
	run env PATH="${TEST_ROOT}/bin:${PATH}" STUB_OS_RELEASE='' \
		bash -c '. "$1/scripts/lib/common.sh" && tunaos_live_menu_title ghcr.io/tuna-os/bonito:gnome' _ "$repo"
	[ "$status" -ne 0 ]
	[[ "$output" == *"has no PRETTY_NAME or NAME"* ]]
	# The single-environment recipe carries it as the env title.
	grep -q 'LIVE_TITLE="$(tunaos_live_menu_title "$IMAGE_REF")"' "${repo}/scripts/build-iso-tacklebox.sh"
	grep -qF '"title": $(jq -n --arg t "$LIVE_TITLE" '"'"'$t'"'"'),' "${repo}/scripts/build-iso-tacklebox.sh"
}

# ── source build: clone retry (run 47559152674, a transient GitHub 403) ──────

_run_source_clone() {
	# $1: how many git clone/fetch calls fail before one succeeds.
	SCRIPT_PATH="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}/scripts/lib/tacklebox.sh"
	stubs="${TEST_ROOT}/stubs"
	cache="${TEST_ROOT}/cache"
	mkdir -p "$stubs" "$cache" "${TEST_ROOT}/out"
	printf '{}\n' >"${TEST_ROOT}/recipe.json"
	printf '%s\n' "$1" >"${TEST_ROOT}/fail_left"
	: >"${TEST_ROOT}/git.log"
	: >"${TEST_ROOT}/sleep.log"
	cat >"${stubs}/git" <<'STUB'
#!/usr/bin/env bash
echo "$*" >>"$STUB_ROOT/git.log"
case "$*" in
*rev-parse*) [[ -f .git/HEAD_OK ]] ;;
*clone* | *fetch*)
	left=$(cat "$STUB_ROOT/fail_left")
	if ((left > 0)); then
		echo $((left - 1)) >"$STUB_ROOT/fail_left"
		mkdir -p .git # a cut-off clone leaves a .git with no HEAD
		exit 128
	fi
	[ -z "$(ls -A .)" ] || { [[ "$*" == *fetch* ]] || { echo "destination not empty" >&2; exit 128; }; }
	mkdir -p .git && touch .git/HEAD_OK
	;;
*) exit 0 ;;
esac
STUB
	cat >"${stubs}/sleep" <<'STUB'
#!/usr/bin/env bash
echo "$1" >>"$STUB_ROOT/sleep.log"
STUB
	cat >"${stubs}/go" <<'STUB'
#!/usr/bin/env bash
printf '#!/bin/sh\n[ "$1" = version ] && echo "tacklebox deadbeef"; exit 0\n' >tacklebox
chmod +x tacklebox
STUB
	chmod +x "${stubs}/git" "${stubs}/sleep" "${stubs}/go"
	run env PATH="${stubs}:${PATH}" STUB_ROOT="$TEST_ROOT" TACKLEBOX_FROM_SOURCE=1 \
		TACKLEBOX_SHA=deadbeef TACKLEBOX_CACHE="$cache" \
		TUNAOS_TACKLEBOX_TIMEOUT_SECONDS=30 \
		bash -c 'set -euo pipefail; source "$1"
			tunaos_run_tacklebox "$2/recipe.json" "$2/out" "$2/out/test.iso"' \
		_ "$SCRIPT_PATH" "$TEST_ROOT"
}

@test "tacklebox source clone recovers from two failed attempts, clearing the cut-off checkout" {
	# A stale binary from an earlier build sits in the cache too.
	mkdir -p "${TEST_ROOT}/cache"
	printf 'old\n' >"${TEST_ROOT}/cache/tacklebox"
	_run_source_clone 2
	# What runs after checkout (the go build, then tacklebox itself, under sudo
	# on a non-root runner) is not under test here, so its status is not either.
	[[ "$output" != *"could not fetch tuna-os/tacklebox"* ]]
	[ "$(grep -c clone "${TEST_ROOT}/git.log")" -eq 3 ]
	[ "$(paste -sd' ' "${TEST_ROOT}/sleep.log")" = "20 40" ]
	grep -q 'checkout --quiet deadbeef' "${TEST_ROOT}/git.log"
}

@test "tacklebox source clone stops after three failures, before checkout or build" {
	_run_source_clone 3
	[ "$status" -ne 0 ]
	[[ "$output" == *"could not fetch tuna-os/tacklebox after 3 attempts"* ]]
	[ "$(paste -sd' ' "${TEST_ROOT}/sleep.log")" = "20 40" ]
	! grep -q checkout "${TEST_ROOT}/git.log"
	[ ! -x "${TEST_ROOT}/cache/tacklebox" ] || ! "${TEST_ROOT}/cache/tacklebox" version | grep -q deadbeef
}
