#!/usr/bin/env bats
# tunaOS#4859: a TunaOS image has only the Flatpak remotes tunaos.toml
# configures.
#
# bonito enabled flatpak-add-fedora-repos.service (Fedora's flatpak package),
# which added the `fedora` and `fedora-testing` remotes on first boot.
# 40-services.sh masks it on every base, and
# build_scripts/checks/verify-flatpak-remotes.sh stops the build when the unit
# is enabled, another enabled unit runs `flatpak remote-add`, or a remotes.d
# drop-in names a remote outside the configured set ({flathub, flatpark} for
# TunaOS, which runs no tuna-os remote of its own). The check runs here
# against fixture roots shaped like the measured bonito image
# (ghcr.io/tuna-os/bonito 4da19013091a: the preset link and the flathub
# drop-in; its tuna-os drop-in is a fork's case below).
#
# Falsification: delete the mask from 40-services.sh, and the fixture built
# from its unit-policy lines keeps the preset link, so the check fails. Leave
# a fedora, a fedora-testing or a Fedora-filtered flathub drop-in, or enable a
# second remote-add unit, and the check exits non-zero with
# TUNAOS_FLATPAK_REMOTES_FAIL.

REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
CHECK="${REPO_ROOT}/build_scripts/checks/verify-flatpak-remotes.sh"
FEDORA_UNIT="flatpak-add-fedora-repos.service"

setup() {
	ROOT="${BATS_TEST_TMPDIR}/root"
	mkdir -p "${ROOT}/usr/lib/systemd/system" "${ROOT}/etc/systemd/system/multi-user.target.wants" \
		"${ROOT}/etc/flatpak/remotes.d" "${ROOT}/usr/share/flatpak/remotes.d"
	# The unit Fedora's flatpak-1.18.4-1.fc44 ships, and its preset link.
	cat >"${ROOT}/usr/lib/systemd/system/${FEDORA_UNIT}" <<'EOF'
[Unit]
Description=Add Fedora flatpak repositories

[Service]
Type=oneshot
ExecStart=/usr/bin/flatpak remote-add --system --if-not-exists --title "Fedora Flatpaks" fedora oci+https://registry.fedoraproject.org

[Install]
WantedBy=multi-user.target
EOF
	ln -s "/usr/lib/systemd/system/${FEDORA_UNIT}" \
		"${ROOT}/etc/systemd/system/multi-user.target.wants/${FEDORA_UNIT}"
	printf '[Flatpak Repo]\nTitle=Flathub\nUrl=https://dl.flathub.org/repo/\n' \
		>"${ROOT}/etc/flatpak/remotes.d/flathub.flatpakrepo"
	export TUNAOS_FLATPAK_CHECK_ROOT="${ROOT}"
	export TUNAOS_IDENTITY_ENV="${REPO_ROOT}/build_scripts/lib/identity.env"
}

# What 40-services.sh does to the unit, applied to the fixture root: every
# systemctl line of the script that names the Fedora unit.
apply_unit_policy() {
	local line
	while IFS= read -r line; do
		[[ "${line}" == "systemctl mask ${FEDORA_UNIT}" ]] || {
			echo "unexpected policy line: ${line}" >&2
			return 1
		}
		ln -sf /dev/null "${ROOT}/etc/systemd/system/${FEDORA_UNIT}"
	done < <(grep -E "^[[:space:]]*systemctl .*${FEDORA_UNIT}" "${REPO_ROOT}/build_scripts/40-services.sh" | sed 's/^[[:space:]]*//')
}

@test "the measured bonito image fails the check as it was" {
	run "${CHECK}"
	[ "$status" -ne 0 ]
	[[ "$output" == *"${FEDORA_UNIT} is enabled"* ]]
	[[ "$output" == *TUNAOS_FLATPAK_REMOTES_FAIL* ]]
}

@test "40-services.sh masks the Fedora unit and the check passes" {
	apply_unit_policy
	[ -L "${ROOT}/etc/systemd/system/${FEDORA_UNIT}" ]
	run "${CHECK}"
	[ "$status" -eq 0 ]
	[[ "$output" == *"TUNAOS_FLATPAK_REMOTES_OK fedora-unit=masked remotes=flathub"* ]]
	[ "$(cat "${ROOT}/usr/share/tunaos/flatpak-remotes.expected")" = "$(printf 'flathub\thttps://dl.flathub.org/repo/')" ]
}

@test "a fork's tuna-os drop-in passes only when its remote_url is set" {
	apply_unit_policy
	printf '[Flatpak Repo]\nTitle=Acme Flatpaks\nUrl=oci+https://acme.example/flatpak\n' \
		>"${ROOT}/etc/flatpak/remotes.d/tuna-os.flatpakrepo"
	sed 's|^TUNAOS_FLATPAK_REMOTE_URL=.*|TUNAOS_FLATPAK_REMOTE_URL=https://acme.example/flatpak/acme.flatpakrepo|' "${TUNAOS_IDENTITY_ENV}" >"${BATS_TEST_TMPDIR}/identity.env"
	TUNAOS_IDENTITY_ENV="${BATS_TEST_TMPDIR}/identity.env" run "${CHECK}"
	[ "$status" -eq 0 ]
	[[ "$output" == *"remotes=flathub,tuna-os"* ]]
}

@test "a base without the unit passes as not-found" {
	rm "${ROOT}/usr/lib/systemd/system/${FEDORA_UNIT}" "${ROOT}/etc/systemd/system/multi-user.target.wants/${FEDORA_UNIT}"
	run "${CHECK}"
	[ "$status" -eq 0 ]
	[[ "$output" == *"fedora-unit=not-found"* ]]
}

@test "a fedora or fedora-testing drop-in fails the check" {
	apply_unit_policy
	for name in fedora fedora-testing; do
		printf '[Flatpak Repo]\nUrl=oci+https://registry.fedoraproject.org\n' \
			>"${ROOT}/usr/share/flatpak/remotes.d/${name}.flatpakrepo"
		run "${CHECK}"
		[ "$status" -ne 0 ]
		[[ "$output" == *"adds remote '${name}'"* ]]
		rm "${ROOT}/usr/share/flatpak/remotes.d/${name}.flatpakrepo"
	done
}

@test "flathub at another URL fails the check" {
	apply_unit_policy
	printf '[Flatpak Repo]\nUrl=https://flathub.example/repo/\n' >"${ROOT}/etc/flatpak/remotes.d/flathub.flatpakrepo"
	run "${CHECK}"
	[ "$status" -ne 0 ]
	[[ "$output" == *"points flathub at https://flathub.example/repo/"* ]]
}

@test "another enabled unit that runs flatpak remote-add fails the check" {
	apply_unit_policy
	printf '[Service]\nExecStart=/usr/bin/flatpak remote-add --system other https://other.example/repo\n' \
		>"${ROOT}/usr/lib/systemd/system/vendor-remote.service"
	ln -s /usr/lib/systemd/system/vendor-remote.service "${ROOT}/etc/systemd/system/multi-user.target.wants/vendor-remote.service"
	run "${CHECK}"
	[ "$status" -ne 0 ]
	[[ "$output" == *"vendor-remote.service runs 'flatpak remote-add' and is enabled"* ]]
}

@test "with no [flatpak_preinstall] remote_url, a tuna-os drop-in fails the check" {
	apply_unit_policy
	# The drop-in the measured bonito image carried.
	printf '[Flatpak Repo]\nTitle=TunaOS Flatpaks\nUrl=oci+https://tunaos.org/flatpak\n' \
		>"${ROOT}/etc/flatpak/remotes.d/tuna-os.flatpakrepo"
	sed 's/^TUNAOS_FLATPAK_REMOTE_URL=.*/TUNAOS_FLATPAK_REMOTE_URL=/' "${TUNAOS_IDENTITY_ENV}" >"${BATS_TEST_TMPDIR}/identity.env"
	TUNAOS_IDENTITY_ENV="${BATS_TEST_TMPDIR}/identity.env" run "${CHECK}"
	[ "$status" -ne 0 ]
	[[ "$output" == *"adds remote 'tuna-os'"* ]]
}

@test "the build runs the check in the base and desktop stages" {
	grep -qxF '/run/context/build_scripts/checks/verify-flatpak-remotes.sh' "${REPO_ROOT}/build_scripts/99-cleanup.sh"
	grep -qxF '"$(dirname "${BASH_SOURCE[0]}")/../checks/verify-flatpak-remotes.sh"' "${REPO_ROOT}/build_scripts/desktop/tuna-flatpak-remote.sh"
	# Every desktop manifest runs that hook, so every desktop stage runs the check.
	for manifest in "${REPO_ROOT}"/manifests/desktops/*.yaml; do
		grep -q '"tuna-flatpak-remote.sh"' "${manifest}" || {
			echo "${manifest} does not run tuna-flatpak-remote.sh" >&2
			return 1
		}
	done
}

# tunaOS#4115: FlatPark is a configured remote, pinned to one primary key.
flatpark_dropin() {
	local home="${BATS_TEST_TMPDIR}/gnupg" n
	mkdir -p "${home}" && chmod 700 "${home}"
	for n in "$@"; do
		GNUPGHOME="${home}" gpg --batch --passphrase '' --quick-gen-key "FlatPark Test ${n} <t${n}@example.org>" ed25519 sign never 2>/dev/null
	done
	printf '[Flatpak Repo]\nTitle=FlatPark\nUrl=https://dl.flatpark.org/\nGPGKey=%s\n' \
		"$(GNUPGHOME="${home}" gpg --export | base64 -w0)" >"${ROOT}/etc/flatpak/remotes.d/flatpark.flatpakrepo"
	GNUPGHOME="${home}" gpg --with-colons --list-keys | awk -F: '$1=="pub"{p=1;next} $1=="fpr"&&p{print $10;exit}'
}

with_pin() {
	sed "s/^TUNAOS_FLATPARK_GPG_FINGERPRINT=.*/TUNAOS_FLATPARK_GPG_FINGERPRINT=$1/" "${REPO_ROOT}/build_scripts/lib/identity.env" >"${BATS_TEST_TMPDIR}/identity.env"
	export TUNAOS_IDENTITY_ENV="${BATS_TEST_TMPDIR}/identity.env"
}

@test "a flatpark drop-in embedding exactly the pinned key passes and is expected at boot" {
	apply_unit_policy
	pin="$(flatpark_dropin 1)"
	with_pin "${pin}"
	run "${CHECK}"
	[ "$status" -eq 0 ]
	grep -q '^flatpark	https://dl.flatpark.org/$' "${ROOT}/usr/share/tunaos/flatpak-remotes.expected"
}

@test "a flatpark drop-in carrying a second, unpinned key fails the check" {
	apply_unit_policy
	pin="$(flatpark_dropin 1 2)"
	with_pin "${pin}"
	run "${CHECK}"
	[ "$status" -ne 0 ]
	[[ "$output" == *"not only the pinned ${pin}"* ]]
}

# Debian installs gpg without gpg-agent (only a Recommends there). gpg 2.4 then
# imports the public keys and still exits 2, which stopped flounder-sid:tuna.
@test "the pin step works where gpg has no gpg-agent" {
	apply_unit_policy
	pin="$(flatpark_dropin 1 2)"
	with_pin "${pin}"
	mkdir -p "${BATS_TEST_TMPDIR}/bin"
	printf '#!/bin/sh\nexec %s --agent-program /nonexistent/gpg-agent "$@"\n' "$(command -v gpg)" \
		>"${BATS_TEST_TMPDIR}/bin/gpg"
	chmod +x "${BATS_TEST_TMPDIR}/bin/gpg"
	PATH="${BATS_TEST_TMPDIR}/bin:${PATH}" run "${REPO_ROOT}/build_scripts/lib/flatpakrepo-pin.sh" \
		"${ROOT}/etc/flatpak/remotes.d/flatpark.flatpakrepo" "${pin}"
	[ "$status" -eq 0 ]
	PATH="${BATS_TEST_TMPDIR}/bin:${PATH}" run "${CHECK}"
	[ "$status" -eq 0 ]
}

# flatpak reads a drop-in with GKeyFile, so the key it uses is the last GPGKey
# of [Flatpak Repo]. The line can be indented or have a space before "=", the
# group can occur again, and a GPGKey of another group is no key.
other_key() {
	local home="${BATS_TEST_TMPDIR}/gnupg-other"
	mkdir -p "${home}" && chmod 700 "${home}"
	GNUPGHOME="${home}" gpg --batch --passphrase '' --quick-gen-key "FlatPark Other <other@example.org>" ed25519 sign never 2>/dev/null
	GNUPGHOME="${home}" gpg --export | base64 -w0
}

# flatpark_tail LINES: the drop-in again, with LINES (printf %b) after Url=.
flatpark_tail() {
	printf '[Flatpak Repo]\nTitle=FlatPark\nUrl=https://dl.flatpark.org/\n%b' "$1" \
		>"${ROOT}/etc/flatpak/remotes.d/flatpark.flatpakrepo"
}

@test "a flatpark drop-in is judged by the key that flatpak reads from it" {
	apply_unit_policy
	pin="$(flatpark_dropin 1)"
	with_pin "${pin}"
	pinned="$(sed -n 's/^GPGKey=//p' "${ROOT}/etc/flatpak/remotes.d/flatpark.flatpakrepo")"
	other="$(other_key)"
	[ -n "${pinned}" ]
	[ -n "${other}" ]
	[ "${pinned}" != "${other}" ]

	# After the pinned key, a line that flatpak reads as GPGKey replaces it.
	for later in "GPGKey =${other}" "  GPGKey=${other}" "[Other]\nA=b\n[Flatpak Repo]\nGPGKey=${other}"; do
		flatpark_tail "GPGKey=${pinned}\n${later}\n"
		run "${CHECK}"
		[ "$status" -ne 0 ]
	done

	# The pinned key under another group: flatpak reads no key.
	flatpark_tail "[Other]\nGPGKey=${pinned}\n"
	run "${CHECK}"
	[ "$status" -ne 0 ]

	# Lines that flatpak does not read as its key change nothing.
	flatpark_tail "GPGKey=${pinned}\n# GPGKey=${other}\n[Other]\nGPGKey=${other}\n"
	run "${CHECK}"
	[ "$status" -eq 0 ]
}

@test "a flatpark drop-in whose key is not the pinned one fails the check" {
	apply_unit_policy
	flatpark_dropin 1 >/dev/null
	run "${CHECK}"
	[ "$status" -ne 0 ]
	[[ "$output" == *"not only the pinned A2A6AE245C8B2FC3A5CCCC5487283E7A6DFC22BC"* ]]
}

@test "with no flatpark remote configured, a flatpark drop-in fails the check" {
	apply_unit_policy
	flatpark_dropin 1 >/dev/null
	sed 's/^TUNAOS_FLATPARK_REMOTE_URL=.*/TUNAOS_FLATPARK_REMOTE_URL=/' "${REPO_ROOT}/build_scripts/lib/identity.env" >"${BATS_TEST_TMPDIR}/identity.env"
	TUNAOS_IDENTITY_ENV="${BATS_TEST_TMPDIR}/identity.env" run "${CHECK}"
	[ "$status" -ne 0 ]
	[[ "$output" == *"adds remote 'flatpark'"* ]]
}

# A fork that runs its own oci remote: the tuna-os drop-in plus the identity
# remote_url that makes the check accept it.
fork_oci_remote() {
	printf '[Flatpak Repo]\nTitle=Acme Flatpaks\nUrl=oci+https://acme.example/flatpak\n' \
		>"${ROOT}/etc/flatpak/remotes.d/tuna-os.flatpakrepo"
	sed 's|^TUNAOS_FLATPAK_REMOTE_URL=.*|TUNAOS_FLATPAK_REMOTE_URL=https://acme.example/flatpak/acme.flatpakrepo|' "${REPO_ROOT}/build_scripts/lib/identity.env" >"${BATS_TEST_TMPDIR}/identity.env"
	export TUNAOS_IDENTITY_ENV="${BATS_TEST_TMPDIR}/identity.env"
}

# tunaOS#5266: a remote must require a publisher signature. Report-only until
# the signing key exists; TUNAOS_FLATPAK_SIGNATURE_MODE=enforce makes it fail.
@test "unsigned remotes are reported and the check still passes by default" {
	apply_unit_policy
	fork_oci_remote
	run "${CHECK}"
	[ "$status" -eq 0 ]
	[[ "$output" == *"remote 'tuna-os' (oci+https://acme.example/flatpak) has no GPGKey and SignatureLookaside"* ]]
	[[ "$output" == *"remote 'flathub'"*"has no GPGKey"* ]]
}

@test "in enforce mode an unsigned oci remote fails the check" {
	apply_unit_policy
	fork_oci_remote
	TUNAOS_FLATPAK_SIGNATURE_MODE=enforce run "${CHECK}"
	[ "$status" -ne 0 ]
	[[ "$output" == *"remote 'tuna-os'"*"no GPGKey and SignatureLookaside"* ]]
	[[ "$output" == *TUNAOS_FLATPAK_REMOTES_FAIL* ]]
}

@test "in enforce mode an oci remote with a key but no lookaside fails" {
	apply_unit_policy
	fork_oci_remote
	printf 'GPGKey=AAAA\n' >>"${ROOT}/etc/flatpak/remotes.d/flathub.flatpakrepo"
	printf 'GPGKey=AAAA\n' >>"${ROOT}/etc/flatpak/remotes.d/tuna-os.flatpakrepo"
	TUNAOS_FLATPAK_SIGNATURE_MODE=enforce run "${CHECK}"
	[ "$status" -ne 0 ]
	[[ "$output" == *"remote 'tuna-os'"*"has no SignatureLookaside"* ]]
	[[ "$output" != *"remote 'flathub'"* ]]
}

@test "in enforce mode remotes with a key (and a lookaside for oci) pass" {
	apply_unit_policy
	fork_oci_remote
	printf 'GPGKey=AAAA\n' >>"${ROOT}/etc/flatpak/remotes.d/flathub.flatpakrepo"
	printf 'GPGKey=AAAA\nSignatureLookaside=https://tunaos.org/flatpak/sigstore\n' >>"${ROOT}/etc/flatpak/remotes.d/tuna-os.flatpakrepo"
	TUNAOS_FLATPAK_SIGNATURE_MODE=enforce run "${CHECK}"
	[ "$status" -eq 0 ]
	[[ "$output" != *WARN* ]]
}

@test "an allowed remote name pointed at Fedora fails the check (tunaOS#5526)" {
	apply_unit_policy
	printf '[Flatpak Repo]\nUrl=oci+https://registry.fedoraproject.org\n' >"${ROOT}/etc/flatpak/remotes.d/tuna-os.flatpakrepo"
	run "${CHECK}"
	[ "$status" -ne 0 ]
	[[ "$output" == *"points at Fedora"* ]]
}

@test "a fedora remote in the system repo config fails the check (tunaOS#5526)" {
	apply_unit_policy
	mkdir -p "${ROOT}/var/lib/flatpak/repo"
	printf '[core]\nrepo_version=1\n[remote "fedora"]\nurl=oci+https://registry.fedoraproject.org\n' >"${ROOT}/var/lib/flatpak/repo/config"
	run "${CHECK}"
	[ "$status" -ne 0 ]
	[[ "$output" == *"has remote 'fedora'"* ]]
	[[ "$output" == *TUNAOS_FLATPAK_REMOTES_FAIL* ]]
}

# Debian's gpg package does not depend on gpg-agent. gpg then imports the public
# key and still exits 2, which stopped flounder-sid:tuna in the pin step.
@test "the flatpark pin step works with a gpg that has no gpg-agent" {
	pin="$(flatpark_dropin 1)"
	real_gpg="$(command -v gpg)"
	mkdir -p "${BATS_TEST_TMPDIR}/noagent"
	printf '#!/bin/sh\nexec "%s" --agent-program /nonexistent/gpg-agent "$@"\n' "${real_gpg}" \
		>"${BATS_TEST_TMPDIR}/noagent/gpg"
	chmod +x "${BATS_TEST_TMPDIR}/noagent/gpg"
	PATH="${BATS_TEST_TMPDIR}/noagent:${PATH}" run "${REPO_ROOT}/build_scripts/lib/flatpakrepo-pin.sh" \
		"${ROOT}/etc/flatpak/remotes.d/flatpark.flatpakrepo" "${pin}"
	echo "$output"
	[ "$status" -eq 0 ]
}
