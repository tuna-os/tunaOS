#!/usr/bin/env bash
# rpak-smoke.sh — real rpak/flatpak transactions in a built desktop image
# (tunaOS#4115). Run it INSIDE a disposable, privileged container of that
# image; .github/workflows/rpak-smoke.yml does. It installs and removes apps,
# edits the system remotes and /etc/hosts, so it refuses to run elsewhere.
#
#   IMAGE_REF=... IMAGE_DIGEST=... scripts/rpak-smoke.sh
#
# Each step prints `RESULT<TAB>id<TAB>status<TAB>detail`. status is pass, fail,
# `not run`, or observed (recorded, never judged). A step that could not run is
# `not run`, never pass.
#
# Exit: 0 every step ran and passed; 1 a step failed; 2 nothing failed but a
# step did not run; 3 refused (not a disposable container, or not root).
set -uo pipefail

# The SMOKE_* variables exist for tests/test_rpak_smoke.py.
flatpak_bin="${SMOKE_FLATPAK:-/usr/bin/flatpak}"
hosts_file="${SMOKE_HOSTS_FILE:-/etc/hosts}"
markers="${SMOKE_CONTAINER_MARKERS:-/run/.containerenv /.dockerenv}"
dbus_socket="${SMOKE_DBUS_SOCKET:-/run/dbus/system_bus_socket}"
contract="${SMOKE_RPAK_CONTRACT:-/usr/share/tunaos/experience-contracts/rpak}"
system_repo="${SMOKE_FLATPAK_REPO:-/var/lib/flatpak/repo}"
remotes_d="${SMOKE_REMOTES_D:-/etc/flatpak/remotes.d}"
toml="${TUNAOS_TOML:-$(dirname "${BASH_SOURCE[0]}")/../tunaos.toml}"
flathub_app="${FLATHUB_APP:-org.gnome.Calculator}"
# openh264 is a small extra-data ref: flatpak downloads it from Cisco.
extra_id="${EXTRA_DATA_ID:-org.freedesktop.Platform.openh264}"
extra_branch="${EXTRA_DATA_BRANCH:-2.5.1}"

in_container=0
for marker in ${markers}; do
	[[ -e "${marker}" ]] && in_container=1
done
if [[ "${in_container}" != 1 ]]; then
	echo "REFUSED: not inside a container; this script changes Flatpak installations and ${hosts_file}" >&2
	exit 3
fi
if [[ "$(id -u)" != 0 ]]; then
	echo "REFUSED: needs root inside the disposable container" >&2
	exit 3
fi

failed=0
skipped=0
result() { # id status [detail]
	printf 'RESULT\t%s\t%s\t%s\n' "$1" "$2" "${3:-}"
	case "$2" in
	fail) failed=1 ;;
	"not run") skipped=1 ;;
	esac
}
check() { # id command...
	local id="$1"
	shift
	if "$@"; then result "${id}" pass; else result "${id}" fail; fi
}
show() { # command... (logged, exit status preserved)
	echo "+ $*"
	"$@"
}
finish() {
	if [[ "${failed}" == 1 ]]; then exit 1; fi
	if [[ "${skipped}" == 1 ]]; then exit 2; fi
	exit 0
}

work="$(mktemp -d "${TMPDIR:-/var/tmp}/rpak-smoke.XXXXXX")" || exit 1
hosts_saved=""
cleanup() {
	[[ -n "${hosts_saved}" ]] && cat "${hosts_saved}" >"${hosts_file}"
	rm -rf "${work}"
}
trap cleanup EXIT
# Throwaway user installation and app data.
export HOME="${work}/home"
mkdir -p "${HOME}"
unset XDG_DATA_HOME FLATPAK_USER_DIR

echo "== identities"
echo "image ref: ${IMAGE_REF:-unknown}"
echo "image digest: ${IMAGE_DIGEST:-unknown}"
if [[ -n "${IMAGE_REF:-}" && -n "${IMAGE_DIGEST:-}" ]]; then
	result identity.image pass
else
	result identity.image "not run" "IMAGE_REF or IMAGE_DIGEST is unset"
fi

# (a) rpak exists and is not the engine.
rpak_bin="$(command -v rpak || true)"
if [[ -z "${rpak_bin}" ]]; then
	result a.binaries fail "this image has no rpak; it predates tunaOS#6198 or is not a desktop image"
	finish
fi
if [[ ! -x "${flatpak_bin}" ]]; then
	result a.binaries fail "${flatpak_bin} is missing"
	finish
fi
if [[ "${rpak_bin}" -ef "${flatpak_bin}" ]] || cmp -s "${rpak_bin}" "${flatpak_bin}"; then
	result a.binaries fail "${flatpak_bin} is rpak"
	finish
fi
result a.binaries pass
show sha256sum "${rpak_bin}"
if [[ -r "${contract}" ]]; then
	echo "rpak contract:"
	cat "${contract}"
	result identity.rpak-contract pass
else
	result identity.rpak-contract "not run" "${contract} is unreadable"
fi
show "${flatpak_bin}" --version

if [[ -S "${dbus_socket}" ]]; then
	result env.dbus pass
elif mkdir -p "$(dirname "${dbus_socket}")" && show dbus-daemon --system --fork --nopidfile; then
	result env.dbus pass
else
	result env.dbus "not run" "no system bus could be started"
fi

show "${flatpak_bin}" remotes --system --show-details

# (b) both remotes, system-wide, with GPG verification.
remote_row() { # name -> "name url prio options" rows, tab separated
	"${flatpak_bin}" remotes --system --columns=name,url,priority,options |
		awk -F'\t' -v n="$1" '$1 == n'
}
remote_ok() { # name
	local row
	row="$(remote_row "$1")"
	[[ -n "${row}" && "${row}" != *no-gpg-verify* ]]
}
declare -A have
for remote in flathub flatpark; do
	have[${remote}]=0
	remote_ok "${remote}" && have[${remote}]=1
done
if [[ "${have[flathub]}${have[flatpark]}" == 11 ]]; then
	result b.remotes pass
else
	result b.remotes fail "flathub and flatpark must both be system remotes with GPG verification"
fi

# (c) re-registration keeps a user's priority and URL.
remote_field() { remote_row "$1" | cut -f"$2"; }
re_register() {
	show "${flatpak_bin}" remote-add --system --if-not-exists "$1" "${remotes_d}/$1.flatpakrepo"
}
preserved() {
	local count prio url new_url="https://example.invalid/repo/" ok=0
	count="$("${flatpak_bin}" remotes --system --columns=name,url,priority,options | wc -l)"
	prio="$(remote_field flathub 3)"
	url="$(remote_field flatpark 2)"
	show "${flatpak_bin}" remote-modify --system --prio=7 flathub || ok=1
	show "${flatpak_bin}" remote-modify --system "--url=${new_url}" flatpark || ok=1
	re_register flathub || ok=1
	re_register flatpark || ok=1
	[[ "$(remote_field flathub 3)" == 7 ]] || ok=1
	[[ "$(remote_field flatpark 2)" == "${new_url}" ]] || ok=1
	[[ "$("${flatpak_bin}" remotes --system --columns=name,url,priority,options | wc -l)" == "${count}" ]] || ok=1
	show "${flatpak_bin}" remote-modify --system "--prio=${prio}" flathub || ok=1
	show "${flatpak_bin}" remote-modify --system "--url=${url}" flatpark || ok=1
	return "${ok}"
}
if [[ "${have[flathub]}${have[flatpark]}" == 11 ]]; then
	check c.remote-preserved preserved
else
	result c.remote-preserved "not run" "needs both remotes"
fi

rpak_do() { show rpak "$@"; }
identify() { # scope ref
	echo "installed: $1 $2 origin=$("${flatpak_bin}" info "--$1" --show-origin "$2" 2>/dev/null) commit=$("${flatpak_bin}" info "--$1" --show-commit "$2" 2>/dev/null)"
}
is_installed() { "${flatpak_bin}" info "--$1" "$2" >/dev/null 2>&1; }

# (e) a ref that does not exist.
if [[ "${have[flathub]}" == 1 ]]; then
	if rpak_do install --system -y --noninteractive flathub org.tunaos.DoesNotExist; then
		result e.missing-ref fail "installing a nonexistent ref exited 0"
	else
		result e.missing-ref pass
	fi
else
	result e.missing-ref "not run" "no flathub remote"
fi

# (f) and the failed extra-data fetch of (e). These run before any app install,
# so no runtime has pulled the extra-data ref in yet.
extra_ref="runtime/${extra_id}/$("${flatpak_bin}" --default-arch)/${extra_branch}"
extra_uri=""
extra_size=""
if [[ "${have[flathub]}" == 1 ]]; then
	metadata="$("${flatpak_bin}" remote-info --system --show-metadata flathub "${extra_ref}" || true)"
	extra_uri="$(sed -n '/^\[Extra Data\]/,$ s/^uri[0-9]*[[:space:]]*=[[:space:]]*//p' <<<"${metadata}" | head -1)"
	extra_size="$(sed -n '/^\[Extra Data\]/,$ s/^size[0-9]*[[:space:]]*=[[:space:]]*//p' <<<"${metadata}" | head -1)"
fi

remove_extra() {
	if is_installed system "${extra_ref}"; then
		show "${flatpak_bin}" uninstall --system -y --noninteractive "${extra_ref}" || return 1
	fi
	show rpak clean --system
}

extra_installed=0
if [[ -z "${extra_uri}" ]]; then
	result f.extra-data-redeploy "not run" "${extra_ref} is not shown to be extra-data"
elif ! remove_extra || ! rpak_do install --system -y --noninteractive flathub "${extra_ref}"; then
	result f.extra-data-redeploy "not run" "could not install ${extra_ref} afresh"
else
	extra_installed=1
	identify system "${extra_ref}"
	commit="$("${flatpak_bin}" info --system --show-commit "${extra_ref}")"
	commitmeta="${system_repo}/objects/${commit:0:2}/${commit:2}.commitmeta"
	meta_size=0
	[[ -f "${commitmeta}" ]] && meta_size="$(stat -c %s "${commitmeta}")"
	cached="unknown"
	if [[ "${extra_size}" =~ ^[0-9]+$ && -d "${system_repo}/objects" ]]; then
		cached="gone"
		((meta_size >= extra_size)) && cached="present"
	fi
	show rpak clean --system --dry-run
	redeploy=0
	# The stock engine, as offline and GUI installs use: rpak would pre-download.
	show "${flatpak_bin}" install --system -y --noninteractive --reinstall --no-pull flathub "${extra_ref}" || redeploy=$?
	after="not installed"
	is_installed system "${extra_ref}" && after="installed"
	result f.extra-data-redeploy observed \
		"cached-installer=${cached} commitmeta-bytes=${meta_size} extra-data-bytes=${extra_size:-unknown} no-pull-exit=${redeploy} ref-after=${after}"
fi

# The same ref installed a moment ago, so a failure with its host unreachable
# is the fetch and not the ref or the network.
host="${extra_uri#*://}"
host="${host%%/*}"
host="${host%%:*}"
if [[ "${extra_installed}" != 1 || -z "${host}" ]]; then
	result e.extra-data-failure "not run" "needs a successful extra-data install first"
elif ! remove_extra || ! cp "${hosts_file}" "${work}/hosts"; then
	result e.extra-data-failure "not run" "could not prepare the blocked fetch"
else
	hosts_saved="${work}/hosts"
	if ! { printf '127.0.0.1 %s\n::1 %s\n' "${host}" "${host}" && cat "${hosts_saved}"; } >"${hosts_file}"; then
		result e.extra-data-failure "not run" "${hosts_file} is not writable"
	else
		if rpak_do install --system -y --noninteractive flathub "${extra_ref}"; then
			result e.extra-data-failure fail "install exited 0 with ${host} unreachable"
		else
			result e.extra-data-failure pass
		fi
		cat "${hosts_saved}" >"${hosts_file}"
	fi
fi

# (d) install, update, list, uninstall; (g) app data survives the uninstall.
# The FlatPark app is one tunaos.toml preinstalls.
flatpark_app="$(awk '
	/^\[/ { section = ($0 == "[flatpak_preinstall]") }
	section && /remote[[:space:]]*=[[:space:]]*"flatpark"/ && match($0, /id[[:space:]]*=[[:space:]]*"[^"]+"/) {
		split(substr($0, RSTART, RLENGTH), quoted, "\""); print quoted[2]; exit
	}' "${toml}")"

transactions() { # scope remote app
	local scope="$1" remote="$2" app="$3" id="d.$1.$2" step data
	if [[ -z "${app}" ]]; then
		for step in install update list uninstall; do
			result "${id}.${step}" "not run" "no app id"
		done
		result "g.${scope}.${remote}" "not run" "no app id"
		return
	fi
	# A preinstalled copy would make install a no-op or a failure.
	if is_installed "${scope}" "${app}"; then
		show "${flatpak_bin}" uninstall "--${scope}" -y --noninteractive "${app}"
	fi
	if ! { rpak_do install "--${scope}" -y --noninteractive "${remote}" "${app}" &&
		is_installed "${scope}" "${app}"; }; then
		result "${id}.install" fail
		for step in update list uninstall; do
			result "${id}.${step}" "not run" "install failed"
		done
		result "g.${scope}.${remote}" "not run" "install failed"
		return
	fi
	if [[ "$("${flatpak_bin}" info "--${scope}" --show-origin "${app}")" == "${remote}" ]]; then
		result "${id}.install" pass
	else
		result "${id}.install" fail "origin is not ${remote}"
	fi
	identify "${scope}" "${app}"
	show "${flatpak_bin}" list "--${scope}" --columns=ref,origin,active
	check "${id}.update" rpak_do update "--${scope}" -y --noninteractive "${app}"
	if rpak_do list "--${scope}" --app --columns=application | grep -F "${app}" >/dev/null; then
		result "${id}.list" pass
	else
		result "${id}.list" fail
	fi
	data="${HOME}/.var/app/${app}/data/rpak-smoke-marker"
	mkdir -p "$(dirname "${data}")" && echo keep >"${data}"
	if rpak_do uninstall "--${scope}" -y --noninteractive "${app}" && ! is_installed "${scope}" "${app}"; then
		result "${id}.uninstall" pass
		check "g.${scope}.${remote}" test -f "${data}"
	else
		result "${id}.uninstall" fail
		result "g.${scope}.${remote}" "not run" "uninstall failed"
	fi
}

for scope in system user; do
	for remote in flathub flatpark; do
		app="${flathub_app}"
		[[ "${remote}" == flatpark ]] && app="${flatpark_app}"
		ready="${have[${remote}]}"
		if [[ "${scope}" == user ]]; then
			# Runtimes of FlatPark apps come from Flathub.
			show "${flatpak_bin}" remote-add --user --if-not-exists flathub "${remotes_d}/flathub.flatpakrepo" || ready=0
			show "${flatpak_bin}" remote-add --user --if-not-exists "${remote}" "${remotes_d}/${remote}.flatpakrepo" || ready=0
		fi
		if [[ "${ready}" == 1 ]]; then
			transactions "${scope}" "${remote}" "${app}"
		else
			for step in install update list uninstall; do
				result "d.${scope}.${remote}.${step}" "not run" "no ${scope} ${remote} remote"
			done
			result "g.${scope}.${remote}" "not run" "no ${scope} ${remote} remote"
		fi
	done
done

finish
