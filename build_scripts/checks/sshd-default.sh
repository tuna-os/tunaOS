#!/usr/bin/env bash
# SSH is off by default on every base, also after the first boot (tunaOS#6031).
#
# `systemctl disable` at build time is not enough. When /etc/machine-id holds
# `uninitialized`, the first boot applies the presets. The dnf bases ship
# `enable sshd.service` in 90-default.preset, and a unit that no preset names
# is enabled where there is no `disable *`. The first preset file that names a
# unit wins, so 50- comes before the distribution's 90-*.
#
# Containerfile.final runs this for every variant, after the last package
# install. Not 40-services.sh: an overlay image chains on a published parent
# and never runs it, so it would keep the parent's old presets.
#
# ENABLE_SSHD=1 (dev ISOs and end-to-end tests) writes `enable` instead. The
# harness reaches those guests over SSH, and a base with `disable *` removes an
# enablement that no preset names.
#
# Presets only act on a first boot, and nothing here masks a unit. An installed
# system keeps the state its owner chose.
#
# Then the script applies the presets to a copy of the unit files, in both
# modes systemd is built with, and stops the build if the result is wrong.
# SSHD_ROOT is for the test suite.
set -euo pipefail

root="${SSHD_ROOT:-}"
preset="${root}/usr/lib/systemd/system-preset/50-tunaos-sshd.preset"

if [[ "${ENABLE_SSHD:-0}" == 1 ]]; then
	service=enable
else
	service=disable
fi

# Debian and Ubuntu name the unit ssh; every other base names it sshd. The
# socket would take port 22 from the service, so it is off in both cases.
install -d "${preset%/*}"
printf '%s\n' \
	"${service} sshd.service" "${service} ssh.service" \
	"disable sshd.socket" "disable ssh.socket" >"$preset"

scratch="$(mktemp -d)"
trap 'rm -rf "$scratch"' EXIT

# enabled_units ROOT: the SSH units that a target starts.
enabled_units() {
	local dir
	for dir in "$1/etc/systemd/system" "$1/usr/lib/systemd/system"; do
		[[ -d "$dir" ]] || continue
		find "$dir" -mindepth 2 -path '*.target.*/*' \
			\( -name ssh.service -o -name sshd.service -o -name ssh.socket -o -name sshd.socket \)
	done | sed 's#.*/##' | sort -u | tr '\n' ' '
}

# With ENABLE_SSHD=1 an overlay can still have SSH off here: its published
# parent has it off, and customize-live.sh enables it for the dev ISO.
built_on="$(enabled_units "$root")"

rc=0
for mode in none enable-only full; do
	copy="${scratch}/${mode}"
	for dir in usr/lib/systemd etc/systemd; do
		mkdir -p "${copy}/${dir}"
		for sub in system system-preset; do
			if [[ -d "${root}/${dir}/${sub}" ]]; then
				cp -a "${root}/${dir}/${sub}" "${copy}/${dir}/"
			fi
		done
	done
	# preset-all also reports units it cannot enable, such as a broken alias of
	# another package. Those are not this check's subject.
	if [[ "$mode" != none ]]; then
		systemctl --root="$copy" --preset-mode="$mode" preset-all >"${scratch}/${mode}.log" 2>&1 || true
	fi
	on="$(enabled_units "$copy")"
	if [[ "$service" == disable && -n "$on" ]]; then
		echo "ERROR: ENABLE_SSHD is not 1, but the image starts ${on}(presets: ${mode})" >&2
		rc=1
	elif [[ "$service" == enable && "$built_on" == *.service* && "$on" != *.service* ]]; then
		echo "ERROR: ENABLE_SSHD=1, but the presets turn SSH off (presets: ${mode})" >&2
		rc=1
	fi
done
if ((rc != 0)); then
	echo "TUNAOS_SSHD_DEFAULT_FAIL" >&2
	exit 1
fi
echo "TUNAOS_SSHD_DEFAULT_OK ssh=${service}d"
