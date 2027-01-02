#!/usr/bin/env bats
# Dry-run coverage for installer-medium build scripts (tunaOS#4907, #4913).
#
# Every stage of build-medium.sh runs with --dry-run here: no root, no loop
# devices, no image builds. The tests assert each stage prints its contract
# command (bootc install with the cell backend, --el-torito=yes repart,
# CopyBlocks definitions, the fixed Flatpak set, chunked OCI layout).

REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
MEDIUM="${REPO_ROOT}/installer-medium"

@test "build-medium dry-run binds RAW/MNT and calls the real publish script" {
  run "${MEDIUM}/build-medium.sh" albacore:gnome /tmp/medium-test.iso --dry-run
  [ "$status" -eq 0 ]
  # RAW used to be unbound: the script died under set -u before any stage ran.
  [[ "$output" == *"/medium-raw.img"* ]]
  # There is no chunk-publish.sh; the producer is the Python script.
  [[ "$output" == *"chunk-publish.py"* ]]
  [[ "$output" == *"/tmp/medium-test.iso"* ]]
}

@test "build-to-disk resolves the cell and prints the bootc command" {
  run "${MEDIUM}/build-to-disk.sh" albacore:gnome /tmp/medium-test.raw --dry-run
  [ "$status" -eq 0 ]
  # GRUB cannot open the encrypted root: /boot is a partition of its own.
  [[ "$output" == *"bootc install to-filesystem"* ]]
  [[ "$output" == *"/boot 2048 MiB (ext4), root (xfs)"* ]]
  [[ "$output" == *"rhgb"* ]]
}

@test "build-to-disk prints composefs and systemd-boot for tromso:kde" {
  run "${MEDIUM}/build-to-disk.sh" tromso:kde /tmp/medium-test.raw --dry-run
  [ "$status" -eq 0 ]
  [[ "$output" == *"--composefs-backend"* ]]
  [[ "$output" == *"--bootloader systemd"* ]]
}

@test "each BuildStream sibling cell installs its own published image, ext4 on composefs" {
  for pair in tromso:kde=ghcr.io/tuna-os/tromso:latest brussels:xfce=ghcr.io/tuna-os/brussels:latest; do
    run "${MEDIUM}/build-to-disk.sh" "${pair%%=*}" /tmp/medium-test.raw --dry-run
    [ "$status" -eq 0 ]
    [[ "$output" == *"--target-imgref ${pair#*=} "* ]]
    [[ "$output" == *"--filesystem ext4 --composefs-backend --bootloader systemd"* ]]
    run bash -u "${MEDIUM}/verify-cell-layout.sh" "${pair%%=*}" --dry-run
    [ "$status" -eq 0 ]
    [[ "$output" == *"expects bootloader=systemd composeFsBackend=true filesystem=ext4"* ]]
  done
}

@test "only a sealed UKI cell installs with no kernel arguments" {
  # bootc refuses --karg for a prebuilt boot image (run 46966328356).
  run "${MEDIUM}/build-to-disk.sh" icefish:gnome /tmp/medium-test.raw --dry-run
  [ "$status" -eq 0 ]
  [[ "$output" == *"--filesystem ext4 --composefs-backend --bootloader systemd"* ]]
  [[ "$output" != *"--karg"* ]]
  # snapper:gnome carries its own live payload too, but its UKI is not sealed.
  for cell in tromso:kde snapper:gnome; do
    run "${MEDIUM}/build-to-disk.sh" "${cell}" /tmp/medium-test.raw --dry-run
    [[ "$output" == *"--karg rhgb --karg quiet"* ]]
  done
}

@test "add-live-entry dry-run names the grub entry and ESP payload" {
  run "${MEDIUM}/add-live-entry.sh" albacore:gnome /tmp/root /tmp/esp --dry-run
  [ "$status" -eq 0 ]
  [[ "$output" == *"grub"* ]]
  [[ "$output" == *"EFI/tunaos-live"* ]]
}

@test "add-live-entry dry-run names the systemd-boot entry and live initrd" {
  run "${MEDIUM}/add-live-entry.sh" tromso:kde /tmp/root /tmp/esp --dry-run
  [ "$status" -eq 0 ]
  [[ "$output" == *"systemd-boot"* ]]
  [[ "$output" == *"live initrd"* ]]
}

@test "build-hybrid dry-run requires --el-torito=yes" {
  run "${MEDIUM}/repart/build-hybrid.sh" albacore:gnome /tmp/medium-test.raw /tmp/medium-test.iso --dry-run
  [ "$status" -eq 0 ]
  [[ "$output" == *"--el-torito=yes"* ]]
}

@test "bake-flatpaks dry-run lists the fixed set for each cell" {
  run "${MEDIUM}/flatpak/bake-flatpaks.sh" albacore:gnome /tmp/root --dry-run
  [ "$status" -eq 0 ]
  [[ "$output" == *"org.mozilla.firefox"* ]]
  [[ "$output" == *"com.mattjakeman.ExtensionManager"* ]]
  # The suite and Compass come from FlatPark, Firefox from Flathub; nothing
  # comes from a tuna-os remote.
  [[ "$output" == *"flathub org.mozilla.firefox//stable"* ]]
  [[ "$output" == *"flatpark org.tunaos.letters//stable"* ]]
  [[ "$output" == *"flatpark org.tunaos.compass//stable"* ]]
  [[ "$output" != *" tuna-os "* ]]
  run "${MEDIUM}/flatpak/bake-flatpaks.sh" tromso:kde /tmp/root --dry-run
  [ "$status" -eq 0 ]
  [[ "$output" != *"ExtensionManager"* ]]
  # The image's own flatpak applies its remotes.d to the baked store
  # (tromso:kde FlatPark, run 48707206633).
  [[ "$output" == *"podman run medium-live-tromso-kde flatpak remotes --system"* ]]
  # No installer is a Flatpak of the medium: the check excuses none.
  run "${MEDIUM}/flatpak/bake-flatpaks.sh" bonito:xfce /tmp/root --dry-run
  [ "$status" -eq 0 ]
  [[ "$output" != *org.tunaos.Installer* ]]
}

@test "live layer ships a drop-in for every skipped unit" {
  for unit in flatpak-preinstall.service bootc-fetch-apply-updates.timer uupd.service \
      brew-setup.service bootloader-update.service remove-installer.service secure-boot-update.service \
      systemd-fsck@.service; do
    [ -f "${MEDIUM}/live/usr/lib/systemd/system/${unit}.d/50-medium-live.conf" ]
  done
  [ -f "${MEDIUM}/live/usr/lib/systemd/user/brew-preinstall.service.d/50-medium-live.conf" ]
  [ -f "${MEDIUM}/live/usr/lib/dracut/modules.d/90medium-sr0/medium-sr0.sh" ]
}

@test "the initrd attaches a disc in blocks of 512 bytes, keeps one with partitions and detaches any other" {
  # A pre-mount hook ran after the wait for the root device, which is on the disc.
  dir="${MEDIUM}/live/usr/lib/dracut/modules.d/90medium-sr0"
  ! grep -q 'inst_hook' "${dir}/module-setup.sh"
  grep -q 'SYSTEMD_WANTS}+="medium-sr0@%k.service"' "${dir}/61-medium-sr0.rules"
  bin="$(mktemp -d)"
  printf '#!/bin/sh\necho "losetup $*" >>"%s/log"\ncase "$*" in *--show*) echo /dev/loop9 ;; esac\n' "${bin}" >"${bin}/losetup"
  printf '#!/bin/sh\nexit 0\n' >"${bin}/udevadm"
  # The initrd of a GNOME OS image has no dd: nothing may call it.
  printf '#!/bin/sh\nexit 99\n' >"${bin}/dd"
  chmod +x "${bin}"/*
  sys="$(mktemp -d)"
  # A disc that holds no partition 1 is detached again.
  SYS_CLASS_BLOCK="${sys}" PATH="${bin}:${PATH}" run sh "${dir}/medium-sr0.sh" sr0
  [ "$status" -eq 0 ]
  [ "$(cat "${bin}/log")" = "losetup --read-only --partscan --sector-size 512 --find --show /dev/sr0
losetup --detach /dev/loop9" ]
  rm "${bin}/log"
  # The disc of the medium has the partitions of its GPT.
  touch "${sys}/loop9p1"
  SYS_CLASS_BLOCK="${sys}" PATH="${bin}:${PATH}" run sh "${dir}/medium-sr0.sh" sr0
  [ "$status" -eq 0 ]
  [ "$(cat "${bin}/log")" = "losetup --read-only --partscan --sector-size 512 --find --show /dev/sr0" ]
  rm -rf "${bin}" "${sys}"
}

# build-medium.sh itself: every supported cell of the resolver (promoted or
# not) must run end to end in dry-run mode under `bash -u`, so an unassigned
# variable (RAW, MNT) or a stage script that does not exist or is not
# executable fails here, not in CI. Prints "cell frontend desktop" rows.
medium_cells() {
	python3 -c 'import importlib.util, sys
from pathlib import Path
root = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("c", root / "scripts/lib/tunaos_config.py")
c = importlib.util.module_from_spec(spec); spec.loader.exec_module(c)
for row in c.installer_medium_policy().cells(c.load(root / "tunaos.toml")):
    print(row["cell"], row["frontend"], row["desktop"], row["live_payload"] or "layer")' "${REPO_ROOT}"
}

medium_cells_with_status() {
	python3 -c 'import importlib.util, sys
from pathlib import Path
root = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("c", root / "scripts/lib/tunaos_config.py")
c = importlib.util.module_from_spec(spec); spec.loader.exec_module(c)
for row in c.installer_medium_policy().resolve(c.load(root / "tunaos.toml")):
    if row["status"] == sys.argv[2]:
        print(row["cell"])' "${REPO_ROOT}" "$1"
}

# Dry-run one cell and check its output. Every failure prints the cell: this
# runs in a child of xargs, where neither bats' `run` nor its errexit applies.
check_medium_cell() {
	local script="$1" out="$2" cell="$3" frontend="$4" desktop="$5" payload="$6" output status=0
	fail() { echo "cell ${cell}: $1: ${output}"; exit 1; }
	output="$(bash -u "${script}" "${cell}" "${out}" --dry-run 2>&1)" || status=$?
	[[ "${status}" -eq 0 ]] || fail "exit ${status}"
	[[ "${output}" != *"unbound variable"* ]] || fail "unbound variable"
	# An image with its own live payload gets no layer and no probe (#5291).
	# Every other cell gets both.
	if [[ "${payload}" == image ]]; then
		[[ "${output}" != *"install-frontend:"* ]] || fail "layer on its own payload"
		[[ "${output}" != *"medium-probe.sh"* ]] || fail "probe of an image with its own payload"
	else
		[[ "${output}" == *"install-frontend: ${frontend} -> /stage"* ]] || fail "no frontend ${frontend}"
	fi
	[[ "${output}" != *"WARNING"* ]] || fail "warning"
	[[ "${output}" == *"verify-layout: ${cell} expects"* ]] || fail "no verify-layout"
	[[ "${output}" == *"build-to-disk.sh ${cell} "*"/medium-raw.img --dry-run"* ]] || fail "no build-to-disk"
	[[ "${output}" == *"flatpak: bake "*" apps for ${desktop} into"* ]] || fail "flatpak set is not for ${desktop}"
	[[ "${output}" == *"publish/chunk-publish.py ${cell} ${out} "*"--dry-run"* ]] || fail "no chunk-publish"
	[[ "${output}" == *"medium: ${out} ready"* ]] || fail "not ready"
	echo "checked ${cell}"
}

# Check the medium_cells rows on stdin with SCRIPT, four at a time (the runner
# has four vCPUs). A failing cell does not stop the others. Each cell logs to
# its own file, so the output of two cells never mixes.
check_medium_cells() {
	local script="$1" logs status=0
	logs="$(mktemp -d "${BATS_TEST_TMPDIR}/cells.XXXXXX")"
	export -f check_medium_cell
	# shellcheck disable=SC2016 # the child bash expands these
	xargs -P 4 -L 1 bash -c 'log="$1/${4//:/_}.log"; shift; (check_medium_cell "$@") >"${log}" 2>&1 || exit 1' \
		check "${logs}" "${script}" "${BATS_TEST_TMPDIR}/out.iso" || status=1
	cat "${logs}"/*.log
	return "${status}"
}

@test "build-medium dry-run completes under bash -u for every supported cell" {
	cells="$(medium_cells)"
	# More than the seven promoted cells: the loop covers the whole matrix.
	[ "$(wc -l <<<"${cells}")" -gt 7 ]
	run check_medium_cells "${MEDIUM}/build-medium.sh" <<<"${cells}"
	[ "${status}" -eq 0 ] || { grep -v '^checked ' <<<"${output}" >&2; false; }
	# Every cell ran to its last assertion.
	diff <(cut -d' ' -f1 <<<"${cells}" | sort) <(sed -n 's/^checked //p' <<<"${output}" | sort) >&2
}

@test "the cell check runs cells in parallel and names each cell that fails" {
	stub="${BATS_TEST_TMPDIR}/stub.sh"
	export MEET="${BATS_TEST_TMPDIR}/meet"
	mkdir "${MEET}"
	# v:a and v:b each wait for the other to start, so a serial run fails v:a.
	cat >"${stub}" <<-'EOF'
		touch "${MEET}/$1"
		case "$1" in
		v:a) peer=v:b ;;
		v:b) peer=v:a ;;
		v:bad) echo "stage broke"; exit 3 ;;
		*) peer="$1" ;;
		esac
		for _ in {1..100}; do [[ -e "${MEET}/${peer}" ]] && break; sleep 0.1; done
		[[ -e "${MEET}/${peer}" ]] || { echo "${peer} never started"; exit 1; }
		echo "install-frontend: gtk -> /stage"
		echo "verify-layout: $1 expects"
		echo "build-to-disk.sh $1 /w/medium-raw.img --dry-run"
		echo "flatpak: bake 1 apps for gnome into /x"
		[[ "$1" == v:short ]] || echo "publish/chunk-publish.py $1 $2 /l --dry-run"
		echo "medium: $2 ready"
	EOF
	run check_medium_cells "${stub}" <<<"$(printf '%s gtk gnome layer\n' v:a v:bad v:short v:b)"
	[ "${status}" -ne 0 ]
	[[ "${output}" == *"checked v:a"* && "${output}" == *"checked v:b"* ]] || { echo "${output}" >&2; false; }
	[[ "${output}" == *"cell v:bad: exit 3: stage broke"* ]]
	[[ "${output}" == *"cell v:short: no chunk-publish"* ]]
	[[ "${output}" != *"checked v:bad"* && "${output}" != *"checked v:short"* ]]
}

@test "build-medium refuses an unverified or headless cell with the reason" {
	for kind in unverified no-medium; do
		cell="$(medium_cells_with_status "${kind}" | head -1)"
		[ -n "${cell}" ]
		run bash -u "${MEDIUM}/build-medium.sh" "${cell}" "${BATS_TEST_TMPDIR}/out.iso" --dry-run
		[ "${status}" -ne 0 ]
		[[ "${output}" == *"is ${kind}"* ]]
		[[ "${output}" != *"ready"* ]]
	done
}

@test "resolve-cell-image prints the published ref, with the variant tag suffix" {
	run "${MEDIUM}/resolve-cell-image.sh" bonito:kde
	[ "$status" -eq 0 ]
	[[ "${output}" == *"/bonito:kde" ]]
	if medium_cells | grep -q '^bonito-rawhide:gnome '; then
		run "${MEDIUM}/resolve-cell-image.sh" bonito-rawhide:gnome
		[ "$status" -eq 0 ]
		[[ "${output}" == *"/bonito:gnome-rawhide" ]]
	fi
	run "${MEDIUM}/resolve-cell-image.sh" bonito:base
	[ "$status" -ne 0 ]
	[[ "${output}" == *"no-medium"* ]]
}

@test "a hardware flavor takes the frontend, flatpak set and input path of its desktop" {
	cell="$(medium_cells | awk '$1 ~ /:cosmic-/ {print $1; exit}')"
	[ -n "${cell}" ] || skip "no supported cosmic hardware cell in the evidence"
	run python3 "${REPO_ROOT}/scripts/installer-e2e/matrix.py" --cell "${cell}"
	[ "$status" -eq 0 ]
	[[ "${output}" == *'"input": "atspi"'* ]]
	[[ "${output}" == *'"gpu": true'* ]]
	[[ "${output}" == *'"frontend": "cosmic"'* ]]
}

@test "the workflow matrix is the promoted cells by default and any supported cell by name" {
	run python3 "${REPO_ROOT}/scripts/installer-e2e/matrix.py"
	[ "$status" -eq 0 ]
	[ "$(jq '.include | length' <<<"${output}")" -eq 9 ]
	[ "$(jq '[.include[] | select(.promoted)] | length' <<<"${output}")" -eq 9 ]
	run python3 "${REPO_ROOT}/scripts/installer-e2e/matrix.py" --cell bonito:base
	[ "$status" -ne 0 ]
	[[ "${output}" == *"no-medium"* ]]
	run python3 "${REPO_ROOT}/scripts/installer-e2e/matrix.py" --cell bonito:plasma
	[ "$status" -ne 0 ]
	# The arm64 medium lane takes marlin:gnome; the amd64 rows carry no arch (#6221).
	run python3 "${REPO_ROOT}/scripts/installer-e2e/matrix.py" --cell marlin:gnome --arch arm64
	[ "$status" -eq 0 ]
	[ "$(jq -r '.include[0].arch' <<<"${output}")" = arm64 ]
	run python3 "${REPO_ROOT}/scripts/installer-e2e/matrix.py" --cell marlin:gnome
	[ "$status" -eq 0 ]
	[ "$(jq -r '.include[0] | has("arch")' <<<"${output}")" = false ]
	run python3 "${REPO_ROOT}/scripts/installer-e2e/matrix.py" --cell yellowfin:tuna --arch arm64
	[ "$status" -eq 0 ]
	[ "$(jq -r '.include[0].arch' <<<"${output}")" = arm64 ]
	# A cell that still builds for amd64 only is refused for the arm64 lane.
	run python3 "${REPO_ROOT}/scripts/installer-e2e/matrix.py" --cell sailfin:tuna --arch arm64
	[ "$status" -ne 0 ]
	[[ "${output}" == *"does not build for arm64"* ]]
	# An arm64-only cell is supported for a build, but the workflow has no arm64 lane.
	if medium_cells | grep -q '^bonito:gnome-x13s '; then
		run python3 "${REPO_ROOT}/scripts/installer-e2e/matrix.py" --cell bonito:gnome-x13s
		[ "$status" -ne 0 ]
	fi
}

@test "verify-cell-layout prints the expected layout and the probe command in a dry run" {
	run bash -u "${MEDIUM}/verify-cell-layout.sh" bonito:kde --dry-run
	[ "$status" -eq 0 ]
	[[ "${output}" == *"expects bootloader=grub2 composeFsBackend=false filesystem=btrfs"* ]]
	[[ "${output}" == *"TUNAOS_INSTALLER_ALLOW_BTRFS=1"*"installer-recipe-backend.sh"*"medium-live-bonito-kde"* ]]
	run bash -u "${MEDIUM}/verify-cell-layout.sh" tromso:kde --dry-run
	[ "$status" -eq 0 ]
	[[ "${output}" == *"expects bootloader=systemd composeFsBackend=true filesystem=ext4"* ]]
	[[ "${output}" == *"medium-probe.sh"* ]]
	run bash -u "${MEDIUM}/verify-cell-layout.sh" icefish:gnome --dry-run
	[ "$status" -eq 0 ]
	[[ "${output}" == *"expects bootloader=systemd composeFsBackend=true filesystem=ext4"* ]]
	[[ "${output}" == *"carries its own live payload; layout declared in tunaos.toml, not probed"* ]]
	[[ "${output}" != *"medium-probe.sh"* ]]
}

@test "build-medium dry-run creates no work directory and needs no root" {
	run env MEDIUM_WORK="${BATS_TEST_TMPDIR}/work" bash -u "${MEDIUM}/build-medium.sh" \
		albacore:gnome "${BATS_TEST_TMPDIR}/out.iso" --dry-run
	[ "${status}" -eq 0 ]
	[ ! -e "${BATS_TEST_TMPDIR}/work" ]
	[ ! -e "${BATS_TEST_TMPDIR}/out.iso" ]
}

@test "every script build-medium.sh names exists and is executable" {
	scripts="$(grep -o '"\${HERE}/[A-Za-z0-9_./-]*"' "${MEDIUM}/build-medium.sh" | tr -d '"' | sed "s#\${HERE}#${MEDIUM}#" | sort -u)"
	[ -n "${scripts}" ]
	while read -r s; do
		[ -x "${s}" ] || { echo "not executable or missing: ${s}" >&2; false; }
	done <<<"${scripts}"
}

@test "installer-medium shell scripts pass shellcheck" {
	command -v shellcheck >/dev/null || skip "shellcheck not installed"
	run bash -c "cd '${REPO_ROOT}' && git ls-files 'installer-medium/*.sh' | xargs shellcheck"
	[ "${status}" -eq 0 ] || { echo "${output}" >&2; false; }
}

@test "live image build names the daemon, its pinned commit and the desktop frontend for every cell" {
	ref="$(python3 -c 'import sys, tomllib
print(tomllib.load(open(sys.argv[1] + "/tunaos.toml", "rb"))["installer_medium"]["fisherman_ref"])' "${REPO_ROOT}")"
	[[ "${ref}" =~ ^[0-9a-f]{40}$ ]]
	cells="$(medium_cells)"
	while read -r cell frontend _ payload; do
		run bash -u "${MEDIUM}/build-live-image.sh" "${cell}" --dry-run
		[ "${status}" -eq 0 ] || { echo "cell ${cell}: ${output}" >&2; false; }
		# The image carries fishermand and the frontend: no podman build at all.
		if [[ "${payload}" == image ]]; then
			[[ "${output}" != *"podman build"* && "${output}" != *"build-fishermand.sh"* ]]
			[[ "${output}" == *"no Containerfile.live layer"* ]]
			continue
		fi
		[[ "${output}" == *"podman build Containerfile.live"* ]]
		[[ "${output}" == *"live: frontend ${frontend}, fishermand https://github.com/tuna-os/fisherman.git @ ${ref}"* ]]
		[[ "${output}" == *"build-fishermand.sh"* || "${output}" == *"fishermand: "* ]]
		[[ "${output}" == *"install-frontend: ${frontend} -> /stage"* ]]
	done <<<"${cells}"
}

@test "build-medium runs the live layer, which carries the daemon and frontend, before repart" {
	run bash -u "${MEDIUM}/build-medium.sh" bonito:kde "${BATS_TEST_TMPDIR}/out.iso" --dry-run
	[ "${status}" -eq 0 ]
	live="${output%%build-to-disk.sh*}"
	[[ "${live}" == *"fishermand:"* ]]
	[[ "${live}" == *"install-frontend: kde"* ]]
	[[ "${output%%repart/build-hybrid.sh*}" == *"install-frontend: kde"* ]]
}

@test "the dispatcher rejects an unknown desktop and a host root" {
	run "${MEDIUM}/frontends/install-frontend.sh" plasma "${BATS_TEST_TMPDIR}"
	[ "${status}" -ne 0 ]
	[[ "${output}" == *"unknown desktop"* ]]
	run "${MEDIUM}/frontends/install-frontend.sh" gnome /
	[ "${status}" -ne 0 ]
	# `base` has no frontend: the dispatcher never invents one.
	run "${MEDIUM}/frontends/install-frontend.sh" base "${BATS_TEST_TMPDIR}"
	[ "${status}" -ne 0 ]
}

@test "build-fishermand refuses a branch ref and a non-https repo" {
	run "${MEDIUM}/daemon/build-fishermand.sh" https://github.com/tuna-os/fisherman.git dev /tmp/x --dry-run
	[ "${status}" -ne 0 ]
	run "${MEDIUM}/daemon/build-fishermand.sh" git@github.com:tuna-os/fisherman.git 2fc33965f294b4ceb3462c3b3877b1938ae77c5d /tmp/x --dry-run
	[ "${status}" -ne 0 ]
}

@test "fisherman-module-dir finds the Go module in the fisherman repo and in the installer repo" {
	old="${BATS_TEST_TMPDIR}/fisherman-repo"
	mkdir -p "${old}/fisherman/cmd/fishermand"
	touch "${old}/fisherman/go.mod"
	run "${MEDIUM}/daemon/fisherman-module-dir.sh" "${old}"
	[ "${status}" -eq 0 ]
	[ "${output}" = "${old}/fisherman" ]
	# tuna-os/installer#495: the module is one level down, under the project directory.
	new="${BATS_TEST_TMPDIR}/installer-repo"
	mkdir -p "${new}/fisherman/fisherman/cmd/fishermand" "${new}/fisherman/docs"
	touch "${new}/fisherman/fisherman/go.mod"
	run "${MEDIUM}/daemon/fisherman-module-dir.sh" "${new}"
	[ "${status}" -eq 0 ]
	[ "${output}" = "${new}/fisherman/fisherman" ]
	# A module without the daemon is no fisherman: say so, build nothing.
	bad="${BATS_TEST_TMPDIR}/other-repo"
	mkdir -p "${bad}/fisherman/cmd/fisherman"
	touch "${bad}/fisherman/go.mod"
	run "${MEDIUM}/daemon/fisherman-module-dir.sh" "${bad}"
	[ "${status}" -ne 0 ]
	[[ "${output}" == *"no Go module with cmd/fishermand"* ]]
}

@test "extensionless medium scripts pass shellcheck" {
	command -v shellcheck >/dev/null || skip "shellcheck not installed"
	run shellcheck "${MEDIUM}/frontends/medium-live-installer" "${MEDIUM}/live/usr/libexec/medium-fishermand" "${MEDIUM}/live/usr/libexec/medium-live-setup"
	[ "${status}" -eq 0 ] || { echo "${output}" >&2; false; }
}

@test "build-hybrid dry-run also names the hybrid verification" {
  run "${MEDIUM}/repart/build-hybrid.sh" albacore:gnome /tmp/medium-test.raw /tmp/medium-test.iso --dry-run
  [ "$status" -eq 0 ]
  [[ "$output" == *"El Torito"* ]]
  [[ "$output" == *"gpt"* ]]
}

@test "verify-hybrid rejects a file with no partition table" {
  command -v sfdisk >/dev/null || skip "sfdisk missing"
  f="$(mktemp)"; head -c 1048576 /dev/zero >"$f"
  run "${MEDIUM}/repart/verify-hybrid.sh" "$f"
  rm -f "$f"
  [ "$status" -ne 0 ]
}

# verify-hybrid is the gate that keeps both lanes: stub sfdisk and xorriso so
# the GPT and El Torito verdicts are tested without a built medium (#4913).
_verify_hybrid_stubs() {
  bin="$(mktemp -d)"
  cat >"${bin}/sfdisk" <<EOF
#!/bin/sh
printf '%s' '{"partitiontable":{"label":"$1","partitions":[{"type":"$2"}]}}'
EOF
  printf '#!/bin/sh\necho "%s"\n' "$3" >"${bin}/xorriso"
  chmod +x "${bin}/sfdisk" "${bin}/xorriso"
}

@test "verify-hybrid accepts a GPT with an ESP and a UEFI El Torito image" {
  _verify_hybrid_stubs gpt C12A7328-F81F-11D2-BA4B-00A0C93EC93B "El Torito boot img :   1  UEFI  y  none  0x0000  0x00  8192  42"
  PATH="${bin}:${PATH}" run "${MEDIUM}/repart/verify-hybrid.sh" /dev/null
  rm -rf "${bin}"
  [ "$status" -eq 0 ]
}

@test "verify-hybrid rejects an image with no El Torito boot image" {
  _verify_hybrid_stubs gpt C12A7328-F81F-11D2-BA4B-00A0C93EC93B "No El Torito info found"
  PATH="${bin}:${PATH}" run "${MEDIUM}/repart/verify-hybrid.sh" /dev/null
  rm -rf "${bin}"
  [ "$status" -ne 0 ]
}

@test "verify-hybrid rejects an MBR table and a GPT without an ESP" {
  _verify_hybrid_stubs dos C12A7328-F81F-11D2-BA4B-00A0C93EC93B "El Torito boot img : 1 UEFI"
  PATH="${bin}:${PATH}" run "${MEDIUM}/repart/verify-hybrid.sh" /dev/null
  [ "$status" -ne 0 ]
  rm -rf "${bin}"
  _verify_hybrid_stubs gpt 0FC63DAF-8483-4772-8E79-3D69D8477DE4 "El Torito boot img : 1 UEFI"
  PATH="${bin}:${PATH}" run "${MEDIUM}/repart/verify-hybrid.sh" /dev/null
  rm -rf "${bin}"
  [ "$status" -ne 0 ]
}

# The dry-run tests above never ran live-entry.py, so a wrong argument order
# in add-live-entry.sh reached the first real build (run 45551665028). These
# two run the script for real on a scratch tree; they need no root.
@test "add-live-entry writes the grub live entry and grubenv on a real tree" {
  T="$(mktemp -d)"
  mkdir -p "${T}/root/boot/loader/entries" "${T}/root/boot/grub2" "${T}/root/boot/ostree/x" "${T}/esp" "${T}/cwd"
  printf 'kernel' >"${T}/root/boot/ostree/x/vmlinuz"
  printf 'initrd' >"${T}/root/boot/ostree/x/initramfs.img"
  printf '# GRUB Environment Block\n' >"${T}/root/boot/grub2/grubenv"
  printf 'title OS\nversion 1\noptions root=UUID=x rw quiet\nlinux /boot/ostree/x/vmlinuz\ninitrd /boot/ostree/x/initramfs.img\n' \
    >"${T}/root/boot/loader/entries/ostree-1.conf"
  cd "${T}/cwd"
  run "${MEDIUM}/add-live-entry.sh" albacore:gnome "${T}/root" "${T}/esp"
  [ "$status" -eq 0 ]
  grep -q '^saved_entry=medium-live$' "${T}/root/boot/grub2/grubenv"
  # bootupd's grub.cfg ignores saved_entry: the default is in custom.cfg, once.
  [ "$(grep -c '^set default="medium-live"$' "${T}/root/boot/grub2/custom.cfg")" -eq 1 ]
  [ "$(stat -c %s "${T}/root/boot/grub2/grubenv")" -eq 1024 ]
  grep -q '^options root=UUID=x quiet ro tunaos.live$' "${T}/root/boot/loader/entries/medium-live.conf"
  # SELinux is enforcing in the live session too (run 45735319352).
  ! grep -q 'enforcing=' "${T}/root/boot/loader/entries/medium-live.conf"
  grep -q '^title OS Live (try or install)$' "${T}/root/boot/loader/entries/medium-live.conf"
  # MEDIUM_LIVE_KARGS adds arguments to the live entry only.
  rm "${T}/root/boot/loader/entries/medium-live.conf"
  MEDIUM_LIVE_KARGS="console=ttyS0,115200 loglevel=6" run "${MEDIUM}/add-live-entry.sh" albacore:gnome "${T}/root" "${T}/esp"
  [ "$status" -eq 0 ]
  grep -q '^options root=UUID=x quiet ro tunaos.live console=ttyS0,115200 loglevel=6$' "${T}/root/boot/loader/entries/medium-live.conf"
  ! grep -q 'console=ttyS0' "${T}/root/boot/loader/entries/ostree-1.conf"
  [ "$(grep -c '^set default="medium-live"$' "${T}/root/boot/grub2/custom.cfg")" -eq 1 ]
  [ "$(cat "${T}/esp/EFI/tunaos-live/vmlinuz")" = kernel ]
  [ "$(cat "${T}/esp/EFI/tunaos-live/initramfs.img")" = initrd ]
  # The config that Ventoy's GRUB2 mode loads (tunaOS#5908).
  grep -q 'linux /EFI/tunaos-live/vmlinuz root=UUID=x quiet ro tunaos.live console=ttyS0,115200 loglevel=6$' \
    "${T}/esp/EFI/tunaos-live/ventoy.cfg"
  # Nothing lands in the working directory.
  [ -z "$(find "${T}/cwd" -mindepth 1)" ]
  rm -rf "${T}"
}

# A fake podman for the cpio path: DIR/image is the mounted live image.
fake_podman() {
  mkdir -p "$1/bin" "$1/image"
  printf '#!/bin/sh\necho "$*" >>"%s/podman.calls"\n[ "$2" != mount ] || echo "%s/image"\n' "$1" "$1" >"$1/bin/podman"
  chmod +x "$1/bin/podman"
  PATH="$1/bin:${PATH}"
}

@test "add-live-entry writes the systemd-boot live entry and loader.conf on a real tree" {
  T="$(mktemp -d)"
  mkdir -p "${T}/root/tmp" "${T}/esp/loader/entries" "${T}/cwd"
  # A composefs root has no /usr: the modules are those of the image.
  mkdir -p "${T}/root/state/deploy/abc/etc"
  mods="${T}/image/usr/lib/modules/6.1"
  mkdir -p "${mods}/kernel/fs/exfat"
  touch "${mods}/kernel/fs/exfat/exfat.ko.zst" "${mods}/modules.dep"
  printf 'timeout 0\n' >"${T}/esp/loader/loader.conf"
  printf 'title OS\noptions root=UUID=x rw\nlinux /EFI/Linux/x/vmlinuz\ninitrd /EFI/Linux/x/initrd\n' \
    >"${T}/esp/loader/entries/os.conf"
  fake_podman "${T}"
  cd "${T}/cwd"
  run "${MEDIUM}/add-live-entry.sh" tromso:kde "${T}/root" "${T}/esp"
  [ "$status" -eq 0 ]
  [ "$(cat "${T}/podman.calls")" = "$(printf 'image mount medium-live-tromso-kde\nimage unmount medium-live-tromso-kde')" ]
  grep -q '^default medium-live.conf$' "${T}/esp/loader/loader.conf"
  grep -q '^timeout 5$' "${T}/esp/loader/loader.conf"
  grep -q 'ro tunaos.live$' "${T}/esp/loader/entries/medium-live.conf"
  [ -s "${T}/esp/EFI/Linux/medium-live/live.initrd" ]
  # An entry that names its root keeps that one root.
  [ "$(grep -o 'root=' "${T}/esp/loader/entries/medium-live.conf" | wc -l)" -eq 1 ]
  # Compressed: systemd-boot joins initrds with no padding, and the kernel
  # takes a plain cpio only at a 4-byte boundary (run 45897897992).
  gzip -t "${T}/esp/EFI/Linux/medium-live/live.initrd"
  gzip -dc "${T}/esp/EFI/Linux/medium-live/live.initrd" | cpio -t --quiet | grep -qx 'usr/lib/composefs/setup-root-conf.toml'
  # A BuildStream image has no dracut, so its initramfs has no medium-sr0:
  # the live initrd carries the loop attach of a CD boot (run 45923277131).
  # Owned by root, as the kernel creates them in the initramfs.
  gzip -dc "${T}/esp/EFI/Linux/medium-live/live.initrd" | cpio -tv --quiet >"${T}/live.list"
  for f in usr/libexec/medium-sr0.sh usr/lib/systemd/system/medium-sr0@.service usr/lib/udev/rules.d/61-medium-sr0.rules \
    usr/libexec/medium-exfat.sh usr/lib/systemd/system/medium-exfat@.service usr/lib/udev/rules.d/61-medium-exfat.rules; do
    grep -Eq " root +root .* ${f}\$" "${T}/live.list"
  done
  grep -Eq '^-rwxr-xr-x .* usr/libexec/medium-sr0.sh$' "${T}/live.list"
  grep -Eq '^-rwxr-xr-x .* usr/libexec/medium-exfat.sh$' "${T}/live.list"
  # The image's initrd can lack exfat: its module and the module index go in.
  grep -q ' usr/lib/modules/6.1/kernel/fs/exfat/exfat.ko.zst$' "${T}/live.list"
  grep -q ' usr/lib/modules/6.1/modules.dep$' "${T}/live.list"
  # The live initrd is a path on the ESP and comes after the image's own.
  [ "$(grep '^initrd ' "${T}/esp/loader/entries/medium-live.conf" | tail -1)" = "initrd /EFI/Linux/medium-live/live.initrd" ]
  ! grep -q "${T}" "${T}/esp/loader/entries/medium-live.conf"
  [ -z "$(find "${T}/cwd" -mindepth 1)" ]
  rm -rf "${T}"
}

@test "add-live-entry names the root of a bootc systemd-boot entry that has none" {
  # bootc writes no root= (gpt-auto finds it). A CD boot has no
  # LoaderDevicePartUUID, so nothing mounted /sysroot (run 45897897992).
  T="$(mktemp -d)"
  mkdir -p "${T}/root/tmp" "${T}/esp/loader/entries" "${T}/cwd"
  printf 'timeout 0\n' >"${T}/esp/loader/loader.conf"
  printf 'title OS\noptions composefs=abc rw\nlinux /EFI/Linux/x/vmlinuz\ninitrd /EFI/Linux/x/initrd\n' \
    >"${T}/esp/loader/entries/os.conf"
  fake_podman "${T}"
  cd "${T}/cwd"
  MEDIUM_ROOT_UUID=1234-abcd run "${MEDIUM}/add-live-entry.sh" tromso:kde "${T}/root" "${T}/esp"
  [ "$status" -eq 0 ]
  grep -q '^options composefs=abc ro tunaos.live root=UUID=1234-abcd' "${T}/esp/loader/entries/medium-live.conf"
  ! grep -q 'root=' "${T}/esp/loader/entries/os.conf"
  # An image with no exFAT module file says so in the build log.
  [[ "${output}" == *"no exFAT module"* ]]
  # No UUID to name (not a mount, no override): stop, do not ship a CD that cannot boot.
  rm "${T}/esp/loader/entries/medium-live.conf"
  run "${MEDIUM}/add-live-entry.sh" tromso:kde "${T}/root" "${T}/esp"
  [ "$status" -ne 0 ]
  rm -rf "${T}"
}

@test "add-live-entry keeps a sealed UKI's command line: its live kargs go in the addon" {
  # bootc's composefs UKI entry has no options line; composefs.digest= is
  # inside the UKI. An options line in the live entry would replace it when
  # Secure Boot is off (tunaOS#5291, Icefish). bootc writes `uki` with
  # systemd 258 or later, else `efi` (run 46968777722); the live entry keeps it.
  for key in efi uki; do
    T="$(mktemp -d)"
    mkdir -p "${T}/root/tmp" "${T}/esp/loader/entries" "${T}/esp/EFI/Linux/bootc" "${T}/cwd" "${T}/bin"
    printf 'timeout 0\n' >"${T}/esp/loader/loader.conf"
    printf 'uki' >"${T}/esp/EFI/Linux/bootc/bootc_composefs-abc.efi"
    printf 'title Icefish\n%s /EFI/Linux/bootc/bootc_composefs-abc.efi\nsort-key nixos\nversion 1\n' "${key}" \
      >"${T}/esp/loader/entries/bootc.conf"
    # ukify stand-in: record the command line it was asked to embed.
    cat >"${T}/bin/ukify" <<'STUB'
#!/bin/sh
for a; do
  case "$a" in
    --cmdline=*) cmdline="${a#--cmdline=}" ;;
    --output=*) out="${a#--output=}" ;;
  esac
done
printf '%s\n' "$cmdline" >"$out"
STUB
    chmod +x "${T}/bin/ukify"
    cd "${T}/cwd"
    PATH="${T}/bin:${PATH}" MEDIUM_ROOT_UUID=1234-abcd run "${MEDIUM}/add-live-entry.sh" tromso:kde "${T}/root" "${T}/esp"
    [ "$status" -eq 0 ] || { echo "${output}" >&2; false; }
    live="${T}/esp/loader/entries/medium-live.conf"
    grep -q "^${key} /EFI/Linux/medium-live/boot.efi\$" "${live}"
    ! grep -q '^options' "${live}"
    addon="${T}/esp/EFI/Linux/medium-live/boot.efi.extra.d/live.addon.efi"
    grep -q '^tunaos.live .*root=UUID=1234-abcd' "${addon}"
    [ "$(cat "${T}/esp/EFI/Linux/medium-live/boot.efi")" = uki ]
    ! grep -q 'tunaos.live' "${T}/esp/loader/entries/bootc.conf"
    # systemd-stub reads addons from <uki>.extra.d only.
    [ ! -e "${T}/esp/EFI/Linux/medium-live/boot.efi.d" ]
    rm -rf "${T}"
  done
}

@test "medium_var_dir finds the var directory of the deployment" {
  T="$(mktemp -d)"
  source "${MEDIUM}/medium-paths.sh"
  # A plain root: /var is ROOT/var.
  [ "$(medium_var_dir "${T}")" = "${T}/var" ]
  # ostree: the sysroot's own var is not what the system sees.
  mkdir -p "${T}/var" "${T}/ostree/deploy/default/var"
  [ "$(medium_var_dir "${T}")" = "${T}/ostree/deploy/default/var" ]
  # Two deployments: refuse, do not pick one.
  mkdir -p "${T}/state/deploy/abc/var"
  run medium_var_dir "${T}"
  [ "$status" -ne 0 ]
  rm -rf "${T}"
}

@test "place-sysext puts the image where the booted ostree system reads it" {
  T="$(mktemp -d)"
  mkdir -p "${T}/root/ostree/deploy/default/var"
  printf 'raw' >"${T}/sysext.raw"
  run "${MEDIUM}/sysext/place-sysext.sh" "${T}/root" "${T}/sysext.raw"
  [ "$status" -eq 0 ]
  [ -f "${T}/root/ostree/deploy/default/var/lib/extensions/medium-sysinstall.raw" ]
  [ ! -e "${T}/root/var/lib/extensions" ]
  rm -rf "${T}"
}

@test "the sysext carries the SELinux label of each path (run 45709421932)" {
  # An unlabeled sysext made /usr/lib64 unlabeled_t in the merged /usr, and
  # confined services could not load a library with enforcing=1.
  T="$(mktemp -d)"
  mkdir -p "${T}/usr/lib64/medium-sysinstall" "${T}/usr/libexec/medium-sysinstall" "${T}/usr/lib/extension-release.d"
  : >"${T}/usr/lib64/medium-sysinstall/libsystemd-shared-medium-sysinstall.so"
  : >"${T}/usr/libexec/medium-sysinstall/systemd-sysinstall"
  run "${MEDIUM}/sysext/selinux-pseudo.sh" "${T}"
  [ "$status" -eq 0 ]
  [[ "$output" == *"/usr x security.selinux=system_u:object_r:usr_t:s0"* ]]
  [[ "$output" == *"/usr/lib64 x security.selinux=system_u:object_r:lib_t:s0"* ]]
  [[ "$output" == *"/usr/lib64/medium-sysinstall/libsystemd-shared-medium-sysinstall.so x security.selinux=system_u:object_r:lib_t:s0"* ]]
  [[ "$output" == *"/usr/libexec/medium-sysinstall/systemd-sysinstall x security.selinux=system_u:object_r:bin_t:s0"* ]]
  [[ "$output" == *"/usr/lib/extension-release.d x security.selinux=system_u:object_r:lib_t:s0"* ]]
  # Every path of the tree has a line.
  [ "$(printf '%s\n' "$output" | wc -l)" -eq "$(cd "${T}" && find . -mindepth 1 | wc -l)" ]
  # The pack step uses the definitions and refuses an image without xattrs.
  grep -q -- '-pf /tmp/labels.pseudo' "${MEDIUM}/sysext/build-sysext.sh"
  grep -q 'Number of xattr ids' "${MEDIUM}/sysext/build-sysext.sh"
  rm -rf "${T}"
}

# ── live-media-preflight (tunaOS#4904) ───────────────────────────────────────
_preflight_root() {
	local r="${BATS_TEST_TMPDIR}/root" mode="$1"
	mkdir -p "${r}/etc/bootc-installer" "${r}/bin"
	cat >"${r}/etc/bootc-installer/recipe.json" <<'JSON'
{"imgref":"ghcr.io/tuna-os/x:latest","bootloader":"grub2","composeFsBackend":false,"filesystem":"xfs"}
JSON
	cat >"${r}/etc/bootc-installer/media-input.json" <<'JSON'
{"image":"containers-storage:ghcr.io/tuna-os/x:latest","targetImgref":"ghcr.io/tuna-os/x:latest"}
JSON
	cat >"${r}/bin/fisherman" <<EOF2
#!/usr/bin/env bash
# Fake fisherman: ${mode}. Blob hashing runs before disk validation.
case "${mode}" in
ok) echo "fisherman: fatal: invalid recipe: disk /never-a-device: stat /never-a-device: no such file or directory" >&2; exit 1 ;;
truncated) echo "fisherman: fatal: blob sha256:abc: hash mismatch (truncated blob)" >&2; exit 1 ;;
installs) exit 0 ;;
esac
EOF2
	chmod +x "${r}/bin/fisherman"
	echo "${r}"
}

@test "live-media-preflight passes only on the post-validation disk error" {
	r="$(_preflight_root ok)"
	run "${REPO_ROOT}/scripts/live-media-preflight.sh" --root "${r}" --fisherman /bin/fisherman
	[ "$status" -eq 0 ]
	[[ "$output" == *"every embedded blob verified"* ]]
}

@test "live-media-preflight fails on a truncated blob fixture" {
	r="$(_preflight_root truncated)"
	run "${REPO_ROOT}/scripts/live-media-preflight.sh" --root "${r}" --fisherman /bin/fisherman
	[ "$status" -eq 1 ]
	[[ "$output" == *"hash mismatch"* ]]
}

@test "live-media-preflight fails if fisherman would proceed to install" {
	r="$(_preflight_root installs)"
	run "${REPO_ROOT}/scripts/live-media-preflight.sh" --root "${r}" --fisherman /bin/fisherman
	[ "$status" -eq 1 ]
}

@test "live-media-preflight reports not run on a root with no receipt and never calls fisherman" {
	r="$(_preflight_root ok)"
	rm "${r}/etc/bootc-installer/media-input.json"
	printf '#!/usr/bin/env bash\ntouch "%s/called"\nexit 1\n' "${r}" >"${r}/bin/fisherman"
	run "${REPO_ROOT}/scripts/live-media-preflight.sh" --root "${r}" --fisherman /bin/fisherman
	[ "$status" -eq 0 ]
	[[ "$output" == *"not run"* ]]
	# tacklebox ISOs have no receipt but do embed an offline payload, so the
	# report must not claim that there was nothing to check.
	[[ "$output" == *"NOT verified"* ]]
	[[ "$output" != *"embeds no blobs"* ]]
	[ ! -e "${r}/called" ]
}

@test "live-media-preflight --iso fails on a missing ISO" {
	run "${REPO_ROOT}/scripts/live-media-preflight.sh" --iso "${BATS_TEST_TMPDIR}/nope.iso"
	[ "$status" -eq 1 ]
	[[ "$output" == *"no such ISO"* ]]
}

# Real ISO fixtures. The names and trees are the ones tacklebox writes
# (internal/target/iso.go, combinedSquashScript in internal/install/live.go).
_need_iso_tools() {
	{ command -v xorriso && command -v mksquashfs; } >/dev/null || skip "xorriso or squashfs-tools not installed"
}

# _preflight_iso OUT NAME=SRC...: OUT with one LiveOS/NAME per SRC. A directory
# becomes a squashfs; a file is placed as it is.
_preflight_iso() {
	local out="$1" tree="${BATS_TEST_TMPDIR}/iso" pair
	shift
	mkdir -p "${tree}/LiveOS"
	for pair in "$@"; do
		if [ -f "${pair#*=}" ]; then
			cp "${pair#*=}" "${tree}/LiveOS/${pair%%=*}"
		else
			mksquashfs "${pair#*=}" "${tree}/LiveOS/${pair%%=*}" -noappend -no-xattrs -quiet -no-progress >/dev/null
		fi
	done
	xorriso -outdev "${out}" -map "${tree}" / >/dev/null 2>&1
}

_preflight_store() {
	mkdir -p "${BATS_TEST_TMPDIR}/store/overlay"
	head -c 300000 /dev/urandom >"${BATS_TEST_TMPDIR}/store/overlay/layer"
	echo "${BATS_TEST_TMPDIR}/store"
}

@test "live-media-preflight --iso fails on a file with no /LiveOS rootfs" {
	_need_iso_tools
	printf 'not an iso' >"${BATS_TEST_TMPDIR}/bad.iso"
	run "${REPO_ROOT}/scripts/live-media-preflight.sh" --iso "${BATS_TEST_TMPDIR}/bad.iso"
	[ "$status" -ne 0 ]
	[[ "$output" == *"no rootfs image"* ]]
}

@test "live-media-preflight --iso reports not run on a per-cell tacklebox ISO, with and without a store" {
	_need_iso_tools
	r="$(_preflight_root installs)"
	rm "${r}/etc/bootc-installer/media-input.json" "${r}/etc/bootc-installer/recipe.json"
	# X13s media: one rootfs image and no offline store.
	_preflight_iso "${BATS_TEST_TMPDIR}/x13s.iso" "bonito-gnome-x13s.rootfs.sfs=${r}"
	run "${REPO_ROOT}/scripts/live-media-preflight.sh" --iso "${BATS_TEST_TMPDIR}/x13s.iso" --fisherman /bin/fisherman
	[ "$status" -eq 0 ]
	[[ "$output" == *"not run"* ]]
	_preflight_iso "${BATS_TEST_TMPDIR}/cell.iso" "store.squashfs.img=$(_preflight_store)"
	run "${REPO_ROOT}/scripts/live-media-preflight.sh" --iso "${BATS_TEST_TMPDIR}/cell.iso" --fisherman /bin/fisherman
	[ "$status" -eq 0 ]
	[[ "$output" == *"NOT verified"* ]]
	[[ "$output" != *"every embedded blob verified"* ]]
}

@test "live-media-preflight --iso fails on a truncated offline store without a receipt" {
	_need_iso_tools
	r="$(_preflight_root ok)"
	rm "${r}/etc/bootc-installer/media-input.json"
	_preflight_iso "${BATS_TEST_TMPDIR}/a.iso" "x-gnome.rootfs.sfs=${r}" "store.squashfs.img=$(_preflight_store)"
	truncate -s 200000 "${BATS_TEST_TMPDIR}/iso/LiveOS/store.squashfs.img"
	_preflight_iso "${BATS_TEST_TMPDIR}/b.iso"
	run "${REPO_ROOT}/scripts/live-media-preflight.sh" --iso "${BATS_TEST_TMPDIR}/b.iso" --fisherman /bin/fisherman
	[ "$status" -ne 0 ]
	[[ "$output" == *"store.squashfs.img"*"truncated or corrupt"* ]]
}

@test "live-media-preflight --iso checks every desktop of a combined group ISO" {
	_need_iso_tools
	c="${BATS_TEST_TMPDIR}/combined"
	mkdir -p "${c}"
	r="$(_preflight_root ok)"
	cp -a "${r}" "${c}/yellowfin-gnome"
	cp -a "${r}" "${c}/yellowfin-kde"
	rm "${c}/yellowfin-gnome/etc/bootc-installer/media-input.json"
	_preflight_iso "${BATS_TEST_TMPDIR}/ok.iso" "combined.rootfs.sfs=${c}" "store.squashfs.img=$(_preflight_store)"
	run "${REPO_ROOT}/scripts/live-media-preflight.sh" --iso "${BATS_TEST_TMPDIR}/ok.iso" --fisherman /bin/fisherman
	[ "$status" -eq 0 ]
	[[ "$output" == *"yellowfin-gnome"*"not run"*"yellowfin-kde"*"skipped"*"every embedded blob verified"* ]]
	# The last desktop's blob is truncated: the whole medium fails.
	_preflight_root truncated >/dev/null
	cp "${r}/bin/fisherman" "${c}/yellowfin-kde/bin/fisherman"
	_preflight_iso "${BATS_TEST_TMPDIR}/bad.iso" "combined.rootfs.sfs=${c}"
	run "${REPO_ROOT}/scripts/live-media-preflight.sh" --iso "${BATS_TEST_TMPDIR}/bad.iso" --fisherman /bin/fisherman
	[ "$status" -eq 1 ]
	[[ "$output" == *"hash mismatch"* ]]
}

# _preflight_erofs FILE: a plain file with the EROFS magic and nothing else.
_preflight_erofs() {
	head -c 8192 /dev/zero >"$1"
	printf '\xe2\xe1\xf5\xe0' | dd of="$1" bs=1 seek=1024 conv=notrunc status=none
}

@test "live-media-preflight --iso does not call an EROFS rootfs.sfs a corrupt squashfs" {
	_need_iso_tools
	_preflight_erofs "${BATS_TEST_TMPDIR}/erofs"
	_preflight_iso "${BATS_TEST_TMPDIR}/e.iso" "x.rootfs.sfs=${BATS_TEST_TMPDIR}/erofs"
	# As root the mount fails; as another user the script asks for root.
	run "${REPO_ROOT}/scripts/live-media-preflight.sh" --iso "${BATS_TEST_TMPDIR}/e.iso" --fisherman /bin/fisherman
	[ "$status" -ne 0 ]
	[[ "$output" == *"x.rootfs.sfs"*"EROFS"* ]]
	[[ "$output" != *"truncated or corrupt"* ]]
}

# Stubs for the root route: they record each mount, and copy the fixture root in
# place of the EROFS and overlay mounts.
_preflight_mount_stubs() {
	local b="${BATS_TEST_TMPDIR}/stubs"
	mkdir -p "${b}"
	printf '#!/bin/sh\necho 0\n' >"${b}/id"
	cat >"${b}/mount" <<EOF2
#!/usr/bin/env bash
echo "mount \$*" >>"${BATS_TEST_TMPDIR}/log"
case "\$*" in *"-t erofs"* | *"-t overlay"*) cp -a "$1/." "\${@: -1}/" ;; esac
EOF2
	cat >"${b}/umount" <<EOF2
#!/usr/bin/env bash
echo "umount \${@: -1}" >>"${BATS_TEST_TMPDIR}/log"
[ ! -e "${BATS_TEST_TMPDIR}/busy" ]
EOF2
	printf '#!/usr/bin/env bash\n"$1$2" "${@:3}"\n' >"${b}/chroot"
	chmod +x "${b}"/*
	mkdir -p "${BATS_TEST_TMPDIR}/work"
	: >"${BATS_TEST_TMPDIR}/log"
}

@test "live-media-preflight --iso mounts the ISO and the store read-only in an EROFS root, then unmounts in reverse" {
	_need_iso_tools
	r="$(_preflight_root ok)"
	mkdir -p "${r}/tmp" "${r}/run" "${r}/var/lib"
	_preflight_mount_stubs "${r}"
	_preflight_erofs "${BATS_TEST_TMPDIR}/erofs"
	_preflight_iso "${BATS_TEST_TMPDIR}/e.iso" "x.rootfs.sfs=${BATS_TEST_TMPDIR}/erofs" "store.squashfs.img=$(_preflight_store)"
	log="${BATS_TEST_TMPDIR}/log"
	run env PATH="${BATS_TEST_TMPDIR}/stubs:${PATH}" TMPDIR="${BATS_TEST_TMPDIR}/work" \
		"${REPO_ROOT}/scripts/live-media-preflight.sh" --iso "${BATS_TEST_TMPDIR}/e.iso" --fisherman /bin/fisherman
	[ "$status" -eq 0 ] || { echo "$output" >&2; false; }
	[[ "$output" == *"every embedded blob verified"* ]]
	grep -Eq 'mount .*loop,ro .*e\.iso .*/run/initramfs/live$' "${log}"
	grep -Eq 'mount .*loop,ro .*/var/lib/superiso-store$' "${log}"
	[ "$(sed -n 's/^umount //p' "${log}")" = "$(sed -n 's/^mount .* //p' "${log}" | tac)" ]
	[ -z "$(ls -A "${BATS_TEST_TMPDIR}/work")" ]

	# No receipt: "not run", and only the image itself is mounted.
	rm "${r}/etc/bootc-installer/media-input.json"
	: >"${log}"
	run env PATH="${BATS_TEST_TMPDIR}/stubs:${PATH}" TMPDIR="${BATS_TEST_TMPDIR}/work" \
		"${REPO_ROOT}/scripts/live-media-preflight.sh" --iso "${BATS_TEST_TMPDIR}/e.iso" --fisherman /bin/fisherman
	[ "$status" -eq 0 ]
	[[ "$output" == *"not run"* ]]
	[ "$(grep -c '^mount' "${log}")" -eq 1 ]

	# A failed unmount: a delete could reach the mounted medium, so keep the directory.
	touch "${BATS_TEST_TMPDIR}/busy"
	run env PATH="${BATS_TEST_TMPDIR}/stubs:${PATH}" TMPDIR="${BATS_TEST_TMPDIR}/work" \
		"${REPO_ROOT}/scripts/live-media-preflight.sh" --iso "${BATS_TEST_TMPDIR}/e.iso" --fisherman /bin/fisherman
	[ "$status" -ne 0 ]
	kept=("${BATS_TEST_TMPDIR}/work"/*)
	[ -d "${kept[0]}" ]
	[[ "$output" == *"${kept[0]}"* ]]
}

@test "live-media-preflight --iso names a missing tool instead of blaming the ISO" {
	mkdir "${BATS_TEST_TMPDIR}/path"
	for t in bash dirname sed; do ln -s "$(command -v "$t")" "${BATS_TEST_TMPDIR}/path/$t"; done
	touch "${BATS_TEST_TMPDIR}/x.iso"
	run env PATH="${BATS_TEST_TMPDIR}/path" bash "${REPO_ROOT}/scripts/live-media-preflight.sh" --iso "${BATS_TEST_TMPDIR}/x.iso"
	[ "$status" -ne 0 ]
	[[ "$output" == *"xorriso is not installed"* ]]
}

@test "medium-migrate-btrfs adds the target, drops zram and the seed through /var" {
  run env MIGRATE_DRY_RUN=1 MIGRATE_SEED_DEV=/dev/vda3 \
    "${MEDIUM}/hooks/medium-migrate-btrfs" /dev/mapper/root
  [ "$status" -eq 0 ]
  [[ "$output" == *"btrfs device add -f /dev/mapper/root /var"* ]]
  [[ "$output" == *"btrfs device remove /dev/vda3 /var"* ]]
  [[ "$output" != *"BlockDeviceReplace"* ]]
  add=${output%%device remove*}
  [[ "$add" == *"device add"* ]]
}

@test "medium-seed-zram is a no-op off the live medium" {
  run sh "${MEDIUM}/hooks/initrd-90medium-install/medium-seed-zram"
  [ "$status" -eq 0 ]
}

@test "medium-seed-zram and migrate scripts pass sh/bash syntax checks" {
  sh -n "${MEDIUM}/hooks/initrd-90medium-install/medium-seed-zram"
  bash -n "${MEDIUM}/hooks/medium-migrate-btrfs"
}

# A composefs root with one object and one entry: verity_tree ENTRY_DIR KARG.
# The fsverity stub logs its arguments; STUB_* spoil one of its answers.
verity_tree() {
  T="${BATS_TEST_TMPDIR}/verity"
  DIGEST="ab$(printf 'c%.0s' {1..126})"
  OBJ="${T}/root/composefs/objects/ab/${DIGEST:2}"
  ENTRY="${T}/$1/a.conf"
  mkdir -p "${OBJ%/*}" "${ENTRY%/*}" "${T}/esp" "${T}/bin"
  : >"${OBJ}"
  printf 'title a\noptions %s rw\n' "$2" >"${ENTRY}"
  cat >"${T}/bin/fsverity" <<'STUB'
#!/bin/sh
echo "$*" >>"$T/calls"
for last; do :; done
dir="${last%/*}"
name="${dir##*/}${last##*/}"
case "$1" in
measure) [ -n "${STUB_MEASURE-}" ] || exit 1; echo "$STUB_MEASURE $last" ;;
digest) echo "${STUB_DIGEST-$name}" ;;
enable) [ -z "${STUB_ENABLE_FAIL-}" ] ;;
esac
STUB
  chmod +x "${T}/bin/fsverity"
}
verity() {
  run env PATH="${T}/bin:${PATH}" T="${T}" MEDIUM_FINISH_ROOT="${T}/root" MEDIUM_FINISH_ESP="${T}/esp" "$@" \
    "${MEDIUM}/hooks/post.d/30-medium-composefs-verity" /dev/null
}

@test "30-medium-composefs-verity enables sha512 verity and makes each karg spelling strict" {
  for dir in root/boot/loader/entries esp/loader/entries; do
    for karg in 'composefs=?abc' 'composefs.digest=?v1-sha512-12:abc'; do
      rm -rf "${BATS_TEST_TMPDIR}/verity"
      verity_tree "${dir}" "${karg}"
      verity
      [ "$status" -eq 0 ] || { echo "$output" >&2; false; }
      grep -qxF -- "enable --hash-alg=sha512 --block-size=4096 ${OBJ}" "${T}/calls"
      grep -qxF -- "options ${karg/\?/} rw" "${ENTRY}"
    done
  done
}

@test "30-medium-composefs-verity keeps the karg optional when an object cannot be protected" {
  for spoil in STUB_ENABLE_FAIL=1 STUB_DIGEST=0000 STUB_MEASURE=sha256:0000; do
    rm -rf "${BATS_TEST_TMPDIR}/verity"
    verity_tree esp/loader/entries 'composefs=?abc'
    verity "${spoil}"
    [ "$status" -ne 0 ]
    grep -qF 'composefs=?abc' "${ENTRY}"
    # A content that does not match its name is never enabled.
    [ "${spoil}" = STUB_ENABLE_FAIL=1 ] || ! grep -q '^enable' "${T}/calls"
  done
}

@test "30-medium-composefs-verity accepts an object that has the right verity" {
  verity_tree esp/loader/entries 'composefs=?abc'
  verity STUB_MEASURE="sha512:${DIGEST}"
  [ "$status" -eq 0 ]
  ! grep -q '^enable' "${T}/calls"
  grep -qF 'options composefs=abc rw' "${ENTRY}"
}

@test "30-medium-composefs-verity refuses no entry, no object, a foreign file and a failed find" {
  verity_tree esp/loader/entries 'root=UUID=x'
  verity MEDIUM_VERITY_REQUIRED=1
  [ "$status" -ne 0 ]
  [[ "$output" == *"no boot entry"* ]]
  [ ! -e "${T}/calls" ]

  printf 'options composefs=?abc\n' >"${ENTRY}"
  : >"${T}/root/composefs/objects/ab/short"
  verity
  [ "$status" -ne 0 ]
  [[ "$output" == *"not named by a sha512 digest"* ]]

  rm "${T}/root/composefs/objects/ab/"*
  verity
  [ "$status" -ne 0 ]
  [[ "$output" == *"has no objects"* ]]

  : >"${OBJ}"
  printf '#!/bin/sh\nexit 1\n' >"${T}/bin/find"
  chmod +x "${T}/bin/find"
  verity
  [ "$status" -ne 0 ]
  [[ "$output" == *"cannot list"* ]]
  grep -qF 'composefs=?abc' "${ENTRY}"
}

@test "30-medium-composefs-verity refuses a session with no fsverity" {
  verity_tree esp/loader/entries 'composefs=?abc'
  rm "${T}/bin/fsverity"
  # Only the tools of the hook: the host may have its own fsverity.
  mkdir "${T}/host"
  for tool in find grep mktemp rm sed tr; do
    ln -s "$(command -v "${tool}")" "${T}/host/${tool}"
  done
  verity PATH="${T}/bin:${T}/host"
  [ "$status" -ne 0 ]
  [[ "$output" == *"fsverity-utils"* ]]
  grep -qF 'composefs=?abc' "${ENTRY}"
}

@test "30-medium-composefs-verity skips an ostree root that has a composefs repository" {
  verity_tree root/boot/loader/entries 'root=UUID=x ostree=/x'
  # No fsverity: an ostree session does not need it.
  rm "${T}/bin/fsverity"
  mkdir "${T}/host"
  for tool in find grep mktemp rm sed tr; do
    ln -s "$(command -v "${tool}")" "${T}/host/${tool}"
  done
  verity PATH="${T}/bin:${T}/host"
  [ "$status" -eq 0 ] || { echo "$output" >&2; false; }
  [[ "$output" == *"no boot entry has a composefs karg, nothing to do"* ]]
}

@test "30-medium-composefs-verity changes nothing in either dry run" {
  for var in MEDIUM_VERITY_DRY_RUN MEDIUM_FINISH_DRY_RUN; do
    rm -rf "${BATS_TEST_TMPDIR}/verity"
    verity_tree root/boot/loader/entries 'composefs=?abc'
    verity "${var}=1"
    [ "$status" -eq 0 ]
    [[ "$output" == *"fsverity enable --hash-alg=sha512"* ]]
    [[ "$output" == *"strict composefs karg"* ]]
    [ ! -e "${T}/calls" ]
    grep -qF 'composefs=?abc' "${ENTRY}"
  done
}

@test "30-medium-composefs-verity skips an ostree root and an unset caller, unless composefs is required" {
  T="${BATS_TEST_TMPDIR}"
  verity
  [ "$status" -eq 0 ]
  [[ "$output" == *"no composefs repository"* ]]
  verity MEDIUM_VERITY_REQUIRED=1
  [ "$status" -ne 0 ]
  run env -u MEDIUM_FINISH_ROOT -u MEDIUM_FINISH_ESP "${MEDIUM}/hooks/post.d/30-medium-composefs-verity" /dev/null
  [ "$status" -eq 0 ]
  [[ "$output" == *"MEDIUM_FINISH_ROOT/ESP unset, nothing to do"* ]]
}

@test "the default build never seeds the medium (tunaOS#4908)" {
  run env -u MEDIUM_BTRFS_SEED "${MEDIUM}/build-medium.sh" bonito:gnome /tmp/medium-test.iso --dry-run
  [ "$status" -eq 0 ]
  [[ "$output" != *"seed-medium.sh"* ]]
  [[ "$output" != *"btrfstune"* ]]
  default="$output"
  run env MEDIUM_BTRFS_SEED=0 "${MEDIUM}/build-medium.sh" bonito:gnome /tmp/medium-test.iso --dry-run
  [ "$status" -eq 0 ]
  [ "$output" = "$default" ]
}

@test "MEDIUM_BTRFS_SEED=1 seeds after the Flatpak bake and before chunk-publish" {
  run env MEDIUM_BTRFS_SEED=1 "${MEDIUM}/build-medium.sh" bonito:gnome /tmp/medium-test.iso --dry-run
  [ "$status" -eq 0 ]
  # A seed cannot be mounted read-write, and the bake writes to the root.
  order="$(grep -oE '^medium: [^ ]*/(bake-flatpaks\.sh|seed-medium\.sh|chunk-publish\.py)' <<<"$output" | sed 's|.*/||' | paste -sd' ')"
  [ "$order" = "bake-flatpaks.sh seed-medium.sh chunk-publish.py" ]
  [[ "$output" == *"btrfstune -S 1"* ]]
}

@test "a btrfs seed build refuses an xfs cell and an unknown switch value" {
  run "${MEDIUM}/seed-medium.sh" albacore:gnome /tmp/medium-test.iso --dry-run
  [ "$status" -ne 0 ]
  [[ "$output" == *"albacore:gnome"*"xfs"* ]]
  [[ "$output" != *"btrfstune"* ]]
  run env MEDIUM_BTRFS_SEED=1 "${MEDIUM}/build-medium.sh" albacore:gnome /tmp/medium-test.iso --dry-run
  [ "$status" -ne 0 ]
  run env MEDIUM_BTRFS_SEED=true "${MEDIUM}/build-medium.sh" bonito:gnome /tmp/medium-test.iso --dry-run
  [ "$status" -ne 0 ]
  [[ "$output" == *"MEDIUM_BTRFS_SEED"* ]]
}
