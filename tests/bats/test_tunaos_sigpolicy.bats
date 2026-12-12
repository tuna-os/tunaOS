#!/usr/bin/env bats
# tuna-os/tunaOS#4695: installed systems accepted unsigned ghcr.io/tuna-os
# images, because common's policy.json has no scope for that namespace and its
# catch-all is insecureAcceptAnything.
#
#   build_scripts/bootc/tunaos-sigpolicy.sh   writes the scope (flag on)
#   build_scripts/checks/verify-sigpolicy.sh  asserts it on the final image
#   build_scripts/bootc/containers-policy.sh  must not drop it while repairing
#   .github/scripts/cosign-key-sign.sh        adds the signature devices read
#
# The policy under test is the REAL common policy
# (tests/fixtures/ublue-common-policy.json), as in
# test_bootc_containers_policy.bats.

REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
WRITER="${REPO_ROOT}/build_scripts/bootc/tunaos-sigpolicy.sh"
CHECK="${REPO_ROOT}/build_scripts/checks/verify-sigpolicy.sh"
REPAIR="${REPO_ROOT}/build_scripts/bootc/containers-policy.sh"
KEYSIGN="${REPO_ROOT}/.github/scripts/cosign-key-sign.sh"
REAL_POLICY="${REPO_ROOT}/tests/fixtures/ublue-common-policy.json"
FLAG="${REPO_ROOT}/build_scripts/bootc/cosign-image-policy.env"

setup() {
	ROOTFS="${BATS_TEST_TMPDIR}/root"
	BIN="${BATS_TEST_TMPDIR}/bin"
	mkdir -p "$ROOTFS/etc/containers" "$ROOTFS/usr/share/ublue-os" "$BIN"
	cp "$REAL_POLICY" "$ROOTFS/etc/containers/policy.json"
	printf '{"image-ref": "ostree-image-signed:docker://ghcr.io/tuna-os/yellowfin"}\n' \
		>"$ROOTFS/usr/share/ublue-os/image-info.json"

	PUB="${BATS_TEST_TMPDIR}/cosign-image-policy.pub"
	printf -- '-----BEGIN PUBLIC KEY-----\nMFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEtest\n-----END PUBLIC KEY-----\n' >"$PUB"
	ON="${BATS_TEST_TMPDIR}/on.env"
	OFF="${BATS_TEST_TMPDIR}/off.env"
	echo 'TUNAOS_SIGPOLICY_ENFORCE=1' >"$ON"
	echo 'TUNAOS_SIGPOLICY_ENFORCE=0' >"$OFF"

	# A skopeo that loads every policy: the writer's own load probe passes.
	printf '#!/usr/bin/env bash\necho "FATA initializing source: no such file" >&2\nexit 1\n' >"$BIN/skopeo"
	chmod +x "$BIN/skopeo"
}

write_policy() { # <flag file> [extra env...]
	local conf="$1"
	shift
	run env PATH="$BIN:$PATH" TUNAOS_SYSROOT="$ROOTFS" TUNAOS_SIGPOLICY_CONF="$conf" \
		TUNAOS_SIGPOLICY_PUBKEY="$PUB" IMAGE_REGISTRY=ghcr.io IMAGE_VENDOR=tuna-os "$@" \
		bash "$WRITER"
}

check_policy() { # <flag file>
	run env TUNAOS_SYSROOT="$ROOTFS" TUNAOS_SIGPOLICY_CONF="$1" TUNAOS_SIGPOLICY_PUBKEY="$PUB" \
		bash "$CHECK"
}

pol() { cat "$ROOTFS/etc/containers/policy.json"; }
scope() { jq -c --arg s "$1" '.transports.docker[$s]' <<<"$(pol)"; }

# ── the flag ────────────────────────────────────────────────────────────────

@test "the shipped flag is off until a VM shows signed accepted and unsigned rejected" {
	# Flipping it is the owner's step (runbooks/enable-image-signature-enforcement.md).
	# This test is the reminder that the flip is deliberate, not a side effect.
	# shellcheck disable=SC1090
	source "$FLAG"
	[ "$TUNAOS_SIGPOLICY_ENFORCE" = 0 ]
}

@test "90-image-info.sh runs the writer, and nothing exits before it" {
	# Being invoked is not being reached (AGENTS.md).
	local info="${REPO_ROOT}/build_scripts/90-image-info.sh" call first_exit
	call="$(grep -n '^/run/context/build_scripts/bootc/tunaos-sigpolicy.sh$' "$info" | cut -d: -f1)"
	[ -n "$call" ]
	first_exit="$(grep -n '^exit 0' "$info" | head -1 | cut -d: -f1)"
	[ -z "$first_exit" ] || [ "$first_exit" -gt "$call" ]
}

# ── the writer ──────────────────────────────────────────────────────────────

@test "tunaos-sigpolicy.sh: off leaves the common policy byte-for-byte" {
	write_policy "$OFF"
	[ "$status" -eq 0 ]
	cmp "$REAL_POLICY" "$ROOTFS/etc/containers/policy.json"
	[ ! -e "$ROOTFS/etc/containers/registries.d" ]
	[ ! -e "$ROOTFS/usr/share/tunaos/signature-scope" ]
}

@test "tunaos-sigpolicy.sh: on, ghcr.io/tuna-os requires the key signature" {
	write_policy "$ON"
	[ "$status" -eq 0 ]
	[ "$(scope ghcr.io/tuna-os)" = '[{"type":"sigstoreSigned","keyPath":"/usr/lib/pki/containers/tuna-os.pub","signedIdentity":{"type":"matchRepository"}}]' ]
	cmp "$PUB" "$ROOTFS/usr/lib/pki/containers/tuna-os.pub"
	grep -qx '  ghcr.io/tuna-os:' "$ROOTFS/etc/containers/registries.d/tuna-os.yaml"
	grep -qx '    use-sigstore-attachments: true' "$ROOTFS/etc/containers/registries.d/tuna-os.yaml"
	[ "$(cat "$ROOTFS/usr/share/tunaos/signature-scope")" = ghcr.io/tuna-os ]
}

@test "tunaos-sigpolicy.sh: on, nothing else in the policy changes" {
	write_policy "$ON"
	[ "$status" -eq 0 ]
	[ "$(jq -S 'del(.transports.docker["ghcr.io/tuna-os"])' <<<"$(pol)")" = "$(jq -S . "$REAL_POLICY")" ]
}

@test "tunaos-sigpolicy.sh: running twice gives the same policy" {
	# 90-image-info.sh runs once per stage: base, then each desktop.
	write_policy "$ON"
	local first
	first="$(pol)"
	write_policy "$ON"
	[ "$status" -eq 0 ]
	[ "$(pol)" = "$first" ]
}

@test "tunaos-sigpolicy.sh: the scope follows the publish destination, lowercased" {
	write_policy "$ON" IMAGE_REGISTRY=quay.io IMAGE_VENDOR=Acme
	[ "$status" -eq 0 ]
	[ "$(jq -r '.[0].keyPath' <<<"$(scope quay.io/acme)")" = /usr/lib/pki/containers/acme.pub ]
	[ "$(scope ghcr.io/tuna-os)" = null ]
}

@test "tunaos-sigpolicy.sh: on without the public key fails and changes nothing" {
	rm -f "$PUB"
	write_policy "$ON"
	[ "$status" -ne 0 ]
	[[ "$output" == *"not a PEM public key"* ]]
	cmp "$REAL_POLICY" "$ROOTFS/etc/containers/policy.json"
}

@test "tunaos-sigpolicy.sh: a flag that is neither 0 nor 1 fails" {
	echo 'TUNAOS_SIGPOLICY_ENFORCE=yes' >"$ON"
	write_policy "$ON"
	[ "$status" -ne 0 ]
	cmp "$REAL_POLICY" "$ROOTFS/etc/containers/policy.json"
}

@test "tunaos-sigpolicy.sh: a policy this image's skopeo cannot load fails the build" {
	printf '#!/usr/bin/env bash\necho "Error loading trust policy: invalid policy" >&2\nexit 1\n' >"$BIN/skopeo"
	write_policy "$ON"
	[ "$status" -ne 0 ]
	[[ "$output" == *"does not load"* ]]
}

@test "tunaos-sigpolicy.sh: a base without a policy gets the scope on a permissive default" {
	rm -f "$ROOTFS/etc/containers/policy.json"
	write_policy "$ON"
	[ "$status" -eq 0 ]
	[ "$(jq -r '.default[0].type' <<<"$(pol)")" = insecureAcceptAnything ]
	[ "$(jq -r '.[0].type' <<<"$(scope ghcr.io/tuna-os)")" = sigstoreSigned ]
}

@test "tunaos-sigpolicy.sh: passes shellcheck" {
	command -v shellcheck >/dev/null || skip "shellcheck not installed"
	run shellcheck -x --severity=warning "$WRITER" "$CHECK" "$KEYSIGN"
	[ "$status" -eq 0 ]
}

# ── the final-image check ───────────────────────────────────────────────────

@test "verify-sigpolicy.sh: off passes and says so" {
	check_policy "$OFF"
	[ "$status" -eq 0 ]
	[[ "$output" == *TUNAOS_SIGPOLICY_OFF* ]]
}

@test "verify-sigpolicy.sh: on, the common policy alone fails (the #4695 image)" {
	check_policy "$ON"
	[ "$status" -ne 0 ]
	[[ "$output" == *"TUNAOS_SIGPOLICY_FAIL"* ]]
}

@test "verify-sigpolicy.sh: on, the writer's result passes" {
	write_policy "$ON"
	check_policy "$ON"
	[ "$status" -eq 0 ]
	[[ "$output" == *"TUNAOS_SIGPOLICY_OK ghcr.io/tuna-os"* ]]
}

@test "verify-sigpolicy.sh: a scope that also accepts anything fails" {
	write_policy "$ON"
	jq '.transports.docker["ghcr.io/tuna-os"] += [{"type":"insecureAcceptAnything"}]' <<<"$(pol)" \
		>"$BATS_TEST_TMPDIR/p" && mv "$BATS_TEST_TMPDIR/p" "$ROOTFS/etc/containers/policy.json"
	check_policy "$ON"
	[ "$status" -ne 0 ]
	[[ "$output" == *"other than sigstoreSigned"* ]]
}

@test "verify-sigpolicy.sh: a narrower scope that overrides it fails" {
	write_policy "$ON"
	jq '.transports.docker["ghcr.io/tuna-os/yellowfin"] = [{"type":"insecureAcceptAnything"}]' <<<"$(pol)" \
		>"$BATS_TEST_TMPDIR/p" && mv "$BATS_TEST_TMPDIR/p" "$ROOTFS/etc/containers/policy.json"
	check_policy "$ON"
	[ "$status" -ne 0 ]
	[[ "$output" == *"override"* ]]
}

@test "verify-sigpolicy.sh: an image carrying a different key fails" {
	write_policy "$ON"
	echo tampered >>"$ROOTFS/usr/lib/pki/containers/tuna-os.pub"
	check_policy "$ON"
	[ "$status" -ne 0 ]
	[[ "$output" == *"is not"* ]]
}

@test "verify-sigpolicy.sh: no use-sigstore-attachments fails" {
	# Without it containers/image never reads the .sig tag and rejects every
	# signed update as unsigned.
	write_policy "$ON"
	rm "$ROOTFS/etc/containers/registries.d/tuna-os.yaml"
	check_policy "$ON"
	[ "$status" -ne 0 ]
	[[ "$output" == *"registries.d"* ]]
}

@test "verify-sigpolicy.sh: the same namespace in two registries.d files fails" {
	write_policy "$ON"
	cp "$ROOTFS/etc/containers/registries.d/tuna-os.yaml" "$ROOTFS/etc/containers/registries.d/dup.yaml"
	check_policy "$ON"
	[ "$status" -ne 0 ]
	[[ "$output" == *"exactly once"* ]]
}

@test "verify-sigpolicy.sh: a scope for another namespace than image-ref fails" {
	write_policy "$ON" IMAGE_VENDOR=someone-else
	check_policy "$ON"
	[ "$status" -ne 0 ]
	[[ "$output" == *"not the image-ref namespace"* ]]
}

@test "verify-sigpolicy.sh: an unverified image-ref fails" {
	write_policy "$ON"
	printf '{"image-ref": "ostree-unverified-registry:ghcr.io/tuna-os/yellowfin"}\n' \
		>"$ROOTFS/usr/share/ublue-os/image-info.json"
	check_policy "$ON"
	[ "$status" -ne 0 ]
}

# ── containers-policy.sh keeps the scope ────────────────────────────────────

@test "containers-policy.sh: step 2 keeps this project's scope" {
	# A skopeo that rejects keyPaths AND signedBy: step 1 is not enough, step 2
	# drops signature requirements, and must leave ghcr.io/tuna-os alone.
	write_policy "$ON"
	cat >"$BIN/skopeo" <<'EOF'
#!/usr/bin/env bash
[[ "${1:-}" == "--version" ]] && { echo "skopeo version 0"; exit 0; }
pol="${TUNAOS_SYSROOT:-}/etc/containers/policy.json"
if grep -qE '"keyPaths"|"signedBy"' "$pol"; then
  echo 'level=fatal msg="Error loading trust policy: invalid policy"' >&2
  exit 1
fi
echo "FATA initializing source: no such file" >&2
exit 1
EOF
	chmod +x "$BIN/skopeo"
	run env PATH="$BIN:$PATH" TUNAOS_SYSROOT="$ROOTFS" bash "$REPAIR"
	[ "$status" -eq 0 ]
	[ "$(scope ghcr.io/ublue-os)" = null ]
	[ "$(jq -r '.[0].keyPath' <<<"$(scope ghcr.io/tuna-os)")" = /usr/lib/pki/containers/tuna-os.pub ]
	check_policy "$ON"
	[ "$status" -eq 0 ]
}

# ── CI key signature ────────────────────────────────────────────────────────

REF="ghcr.io/tuna-os/yellowfin@sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"

key_sign() { # <flag file> [env...]
	local conf="$1"
	shift
	printf '#!/usr/bin/env bash\necho "$*" >>"%s/cosign.log"\n' "$BATS_TEST_TMPDIR" >"$BIN/cosign"
	chmod +x "$BIN/cosign"
	run env PATH="$BIN:$PATH" TUNAOS_SIGPOLICY_CONF="$conf" TUNAOS_SIGPOLICY_PUBKEY="$PUB" "$@" \
		bash "$KEYSIGN" "$REF"
}

@test "cosign-key-sign.sh: off and no key is a notice, nothing signed" {
	key_sign "$OFF" COSIGN_PRIVATE_KEY=
	[ "$status" -eq 0 ]
	[[ "$output" == *"::notice::"* ]]
	[ ! -e "$BATS_TEST_TMPDIR/cosign.log" ]
}

@test "cosign-key-sign.sh: on and no key fails promotion" {
	key_sign "$ON" COSIGN_PRIVATE_KEY=
	[ "$status" -ne 0 ]
	[[ "$output" == *"::error::"* ]]
}

@test "cosign-key-sign.sh: on and no public key fails promotion" {
	rm -f "$PUB"
	key_sign "$ON" COSIGN_PRIVATE_KEY=secret
	[ "$status" -ne 0 ]
}

@test "cosign-key-sign.sh: signs the legacy .sig format and verifies only it" {
	key_sign "$OFF" COSIGN_PRIVATE_KEY=secret
	[ "$status" -eq 0 ]
	grep -qx "sign --yes --key env://COSIGN_PRIVATE_KEY --new-bundle-format=false --use-signing-config=false $REF" \
		"$BATS_TEST_TMPDIR/cosign.log"
	grep -qx "verify --key $PUB --new-bundle-format=false $REF" "$BATS_TEST_TMPDIR/cosign.log"
}

@test "cosign-key-sign.sh: a tag instead of a digest is refused" {
	printf '#!/usr/bin/env bash\necho "$*" >>"%s/cosign.log"\n' "$BATS_TEST_TMPDIR" >"$BIN/cosign"
	chmod +x "$BIN/cosign"
	run env PATH="$BIN:$PATH" TUNAOS_SIGPOLICY_CONF="$OFF" COSIGN_PRIVATE_KEY=secret \
		TUNAOS_SIGPOLICY_PUBKEY="$PUB" bash "$KEYSIGN" ghcr.io/tuna-os/yellowfin:gnome
	[ "$status" -eq 2 ]
	[ ! -e "$BATS_TEST_TMPDIR/cosign.log" ]
}
