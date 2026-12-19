#!/usr/bin/env bats
# Unit tests for build_scripts/bootc/dracut-config.sh
#
# The script exists to make "this image is composefs" and "its initramfs can
# mount erofs" the same fact rather than two that drift. Five of six variants
# enabled composefs and only Arch carried the driver, because the fix was made
# while chasing marlin and had nowhere shared to live.
#
# Run: bats tests/bats/test_bootc_dracut_config.bats

REPO_ROOT="${REPO_ROOT:-$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)}"
SCRIPT="${REPO_ROOT}/build_scripts/bootc/dracut-config.sh"

# Build a fake image tree: $1 = composefs yes/no, remaining args = driver names
# to present as modules.
_fixture() {
  local composefs="$1"; shift
  local root="${BATS_TEST_TMPDIR}/${composefs}-$*"
  root="${root// /_}"
  mkdir -p "${root}/usr/lib/ostree" "${root}/usr/lib/modules/6.1.0-test/kernel/fs"
  if [ "$composefs" = yes ]; then
    printf '[composefs]\nenabled = yes\n\n[sysroot]\nreadonly = true\n' \
      >"${root}/usr/lib/ostree/prepare-root.conf"
  else
    printf '[composefs]\nenabled = no\n\n[sysroot]\nreadonly = true\n' \
      >"${root}/usr/lib/ostree/prepare-root.conf"
  fi
  local drv
  for drv in "$@"; do
    mkdir -p "${root}/usr/lib/modules/6.1.0-test/kernel/fs/${drv}"
    touch "${root}/usr/lib/modules/6.1.0-test/kernel/fs/${drv}/${drv}.ko"
  done
  echo "$root"
}

_conf() { cat "${1}/usr/lib/dracut/dracut.conf.d/30-bootc-container-build.conf"; }

@test "composefs image gets the erofs driver" {
  local root; root="$(_fixture yes erofs overlay)"
  run env TUNAOS_SYSROOT="$root" bash "$SCRIPT"
  [ "$status" -eq 0 ]
  local conf; conf="$(_conf "$root")"
  [[ "$conf" == *"add_drivers"* ]]
  [[ "$conf" == *erofs* ]]
  [[ "$conf" == *overlay* ]]
}

@test "early KMS display drivers are added when present as modules" {
  # Without early KMS drivers in the initramfs, fbcon defers console takeover,
  # Plymouth cannot render its graphical boot splash, and disk encryption
  # (LUKS) boots to a blank screen until late userspace starts the desktop.
  local root; root="$(_fixture no i915 amdgpu virtio_gpu)"
  run env TUNAOS_SYSROOT="$root" bash "$SCRIPT"
  [ "$status" -eq 0 ]
  local conf; conf="$(_conf "$root")"
  [[ "$conf" == *"add_drivers"* ]]
  [[ "$conf" == *i915* ]]
  [[ "$conf" == *amdgpu* ]]
  [[ "$conf" == *virtio_gpu* ]]
}

@test "non-composefs image gets no composefs drivers" {
  # el10 is deliberately traditional ostree. Adding erofs there would be cargo
  # cult, and the point of detecting rather than hardcoding is that it doesn't.
  local root; root="$(_fixture no erofs overlay)"
  run env TUNAOS_SYSROOT="$root" bash "$SCRIPT"
  [ "$status" -eq 0 ]
  local conf; conf="$(_conf "$root")"
  [[ "$conf" != *erofs* ]]
}

@test "a driver the kernel lacks is skipped, not requested" {
  # dracut-install treats add_drivers on an unknown name as an error, so
  # listing erofs unconditionally would break any base that builds it in (=y)
  # or omits it — turning a fix for one variant into a build failure on others.
  local root; root="$(_fixture yes)"   # composefs, but NO modules present
  run env TUNAOS_SYSROOT="$root" bash "$SCRIPT"
  [ "$status" -eq 0 ]
  local conf; conf="$(_conf "$root")"
  [[ "$conf" != *"add_drivers"* ]]
  [[ "$output" == *"not a module"* ]]
}

@test "every image gets bootc, crypt and dm modules" {
  # crypt/dm named explicitly: openSUSE's dracut defaults to hostonly, so a
  # rebuild on a non-LUKS machine silently drops the modules that unlock the
  # disk, and the image boots to an emergency shell instead.
  local root; root="$(_fixture no)"
  run env TUNAOS_SYSROOT="$root" bash "$SCRIPT"
  [ "$status" -eq 0 ]
  local conf; conf="$(_conf "$root")"
  [[ "$conf" == *"add_dracutmodules"* ]]
  [[ "$conf" == *bootc* ]]
  [[ "$conf" == *crypt* ]]
  [[ "$conf" == *" dm "* ]]
}

@test "initrd carries losetup, udevadm and mount for the wootc hook (tunaOS#4818)" {
  local root; root="$(_fixture no)"
  mkdir -p "${root}/usr/bin"
  local t
  for t in losetup udevadm mount; do printf '#!/bin/sh\n' >"${root}/usr/bin/${t}"; chmod +x "${root}/usr/bin/${t}"; done
  run env TUNAOS_SYSROOT="$root" bash "$SCRIPT"
  [ "$status" -eq 0 ]
  local conf; conf="$(_conf "$root")"
  [[ "$conf" == *"install_items+="*"/usr/bin/losetup"* ]]
  [[ "$conf" == *"/usr/bin/udevadm"* ]]
  [[ "$conf" == *"/usr/bin/mount"* ]]
}

@test "every image's initrd carries bash (tunaOS#4818)" {
  # wootc's Phase-2 attach hook is a bash script; dracut picks dash otherwise.
  local root; root="$(_fixture no)"
  run env TUNAOS_SYSROOT="$root" bash "$SCRIPT"
  [ "$status" -eq 0 ]
  [[ "$(_conf "$root")" == *" bash "* ]]
  grep -qE '^add_dracutmodules\+=".* bash ' \
    "${REPO_ROOT}/build_scripts/bootc/sandbox/usr/lib/dracut/dracut.conf.d/20-bootc-base.conf"
}

# tunaOS#5175: marlin's initramfs had no libtss2 and no systemd tpm2 token
# plugin, so the TPM-enrolled LUKS root never opened. dracut's tpm2-tss check()
# returns 255 (only if another module requires it), so the module has to be
# asked for whenever the TPM2 userspace is installed, and omitted when it is not.
_fake_bin() {
  local bin="${BATS_TEST_TMPDIR}/bin-$1"
  mkdir -p "$bin"
  if [ "$1" = tpm2 ]; then
    printf '#!/bin/sh\n' >"${bin}/tpm2_pcrread"
    chmod +x "${bin}/tpm2_pcrread"
  fi
  echo "$bin"
}

@test "an image with the TPM2 userspace asks for the tpm2-tss module" {
  local root bin; root="$(_fixture no)"; bin="$(_fake_bin tpm2)"
  run env PATH="${bin}:${PATH}" TUNAOS_SYSROOT="$root" bash "$SCRIPT"
  [ "$status" -eq 0 ]
  local conf; conf="$(_conf "$root")"
  [[ "$conf" == *"add_dracutmodules+=\" bootc crypt dm bash tpm2-tss \""* ]]
  [[ "$conf" != *"omit_dracutmodules+=\" tpm2-tss"* ]]
}

@test "an image without the TPM2 userspace omits tpm2-tss instead" {
  local root bin; root="$(_fixture no)"; bin="$(_fake_bin none)"
  # tpm2_pcrread must not resolve from the host either.
  run env PATH="${bin}:/usr/bin:/bin" TUNAOS_SYSROOT="$root" bash -c '
    command -v tpm2_pcrread >/dev/null 2>&1 && exit 77
    exec bash "$0"' "$SCRIPT"
  if [ "$status" -eq 77 ]; then skip "host has tpm2_pcrread"; fi
  [ "$status" -eq 0 ]
  local conf; conf="$(_conf "$root")"
  [[ "$conf" == *"omit_dracutmodules+=\" tpm2-tss"* ]]
  [[ "$conf" != *"bash tpm2-tss"* ]]
}

@test "marlin installs tpm2-tools so the module can be asked for" {
  grep -vE '^[[:space:]]*#' "${REPO_ROOT}/Containerfile.arch" | grep -qE '(^|[[:space:]])tpm2-tools([[:space:]]|\\|$)'
}

@test "the 51bootc systemd path fix is written for every base" {
  # openSUSE's dracut leaves systemdsystemconfdir empty, so 51bootc's
  # wants-symlink lands at the initramfs root where systemd never scans:
  # the unit ships and is never pulled in, nothing consumes composefs=, and
  # switch-root finds no prepared root.
  local root; root="$(_fixture yes erofs)"
  run env TUNAOS_SYSROOT="$root" bash "$SCRIPT"
  [ "$status" -eq 0 ]
  grep -qF 'systemdsystemconfdir=/etc/systemd/system' \
    "${root}/usr/lib/dracut/dracut.conf.d/30-fix-bootc-module.conf"
  grep -qF 'systemdsystemunitdir=/usr/lib/systemd/system' \
    "${root}/usr/lib/dracut/dracut.conf.d/30-fix-bootc-module.conf"
}

@test "passes shellcheck" {
  if command -v shellcheck &>/dev/null; then
    run shellcheck --severity=error --exclude=SC1091,SC2114 "$SCRIPT"
    [ "$status" -eq 0 ]
  else
    skip "shellcheck not installed"
  fi
}

@test "composefs is declared before dracut-config.sh reads it" {
  # dracut-config.sh derives its driver set from prepare-root.conf. A
  # Containerfile that runs it BEFORE writing that file gets composefs=0 and an
  # initramfs with no erofs — silently, because every step still exits 0.
  #
  # The fixture tests above cannot catch this: it is an ordering property of
  # the Containerfile, not of the script. Wiring arch had exactly this bug on
  # the first attempt.
  local cf
  for cf in "${REPO_ROOT}"/Containerfile.*; do
    grep -q 'dracut-config\.sh' "$cf" 2>/dev/null || continue
    local decl call
    decl=$(grep -n 'prepare-root\.conf' "$cf" | grep -v '^\s*#' | head -1 | cut -d: -f1)
    call=$(grep -n 'dracut-config\.sh' "$cf" | grep -vE ':[[:space:]]*#' | head -1 | cut -d: -f1)
    [ -n "$call" ] || continue
    if [ -n "$decl" ] && [ "$decl" -gt "$call" ]; then
      echo "FAIL: $(basename "$cf") writes prepare-root.conf at line ${decl}," >&2
      echo "      after dracut-config.sh at line ${call} — composefs will read as off." >&2
      return 1
    fi
  done
}

@test "Ubuntu sandbox dracut conf also lists the attach-hook tools (tunaOS#4818)" {
  local f="${REPO_ROOT}/build_scripts/bootc/sandbox/usr/lib/dracut/dracut.conf.d/20-bootc-base.conf"
  local t
  for t in losetup udevadm mount; do
    grep -qE "^install_optional_items\+=.*/usr/bin/${t} " "$f"
  done
}
