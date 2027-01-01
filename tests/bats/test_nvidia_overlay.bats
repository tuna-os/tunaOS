#!/usr/bin/env bats
# The NVIDIA overlay must actually install a driver, and the contract must
# actually verify one.
#
# Failure mode these tests pin: run_buildscripts_for (build_scripts/lib.sh)
# resolves ${BUILD_SCRIPTS_PATH}/overrides/<what> and RETURNS 0 when the
# directory is missing ("No build script overrides ... skipping"). For the
# nvidia overlay that silent skip published *-nvidia images containing no
# kernel module, no userspace driver, no kargs and no nouveau blacklist —
# the akmods RPMs were bind-mounted and never consumed. A missing or
# mis-named overrides/nvidia directory must be a TEST failure here, never a
# silent no-op again.

REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
NVIDIA_DIR="${REPO_ROOT}/build_scripts/overlay/overrides/nvidia"
INSTALL_SH="${NVIDIA_DIR}/20-nvidia.sh"
VERIFY_SH="${REPO_ROOT}/build_scripts/checks/verify-nvidia.sh"
OVERLAY_SH="${REPO_ROOT}/build_scripts/overlay/nvidia.sh"

# ── wiring: the silent-skip hole stays closed ──────────────────────────────

@test "nvidia overrides directory exists where run_buildscripts_for looks" {
  # nvidia.sh executes with $0 = build_scripts/overlay/nvidia.sh, so lib.sh's
  # BUILD_SCRIPTS_PATH is build_scripts/overlay and the resolved overrides
  # path is build_scripts/overlay/overrides/nvidia. Anywhere else is skipped.
  run test -d "$NVIDIA_DIR"
  [ "$status" -eq 0 ]
}

@test "nvidia overrides directory contains an executable matching run_buildscripts_for's find pattern" {
  # run_buildscripts_for finds only `-maxdepth 1 -iname "*-*.sh" -type f`.
  # A script named without a hyphen (e.g. nvidia.sh) would be skipped.
  local found=0 f
  for f in "$NVIDIA_DIR"/*-*.sh; do
    [ -f "$f" ] || continue
    [ -x "$f" ] || { echo "not executable: $f" >&2; continue; }
    found=1
  done
  [ "$found" -eq 1 ]
}

@test "overlay nvidia.sh runs the overrides and then the fatal contract" {
  run grep -F 'run_buildscripts_for nvidia' "$OVERLAY_SH"
  [ "$status" -eq 0 ]
  # Bare call (no `|| true`, no `-`, only leading whitespace allowed): under
  # set -e a failed contract fails the build. tunaOS#624 split this into a
  # per-family dispatch (rpm/pacman/apt), so each family's own contract
  # script must appear this way, not just the rpm one.
  run grep -E '^[[:space:]]*/run/context/build_scripts/checks/verify-nvidia\.sh$' "$OVERLAY_SH"
  [ "$status" -eq 0 ]
  run grep -E '^[[:space:]]*/run/context/build_scripts/checks/verify-nvidia-arch\.sh$' "$OVERLAY_SH"
  [ "$status" -eq 0 ]
  run grep -E '^[[:space:]]*/run/context/build_scripts/checks/verify-nvidia-debian\.sh$' "$OVERLAY_SH"
  [ "$status" -eq 0 ]
  # And each auditor ships in the image for the published-image sweep.
  run grep -c -F '/usr/libexec/tunaos/verify-nvidia' "$OVERLAY_SH"
  [ "$status" -eq 0 ]
  [ "$output" -eq 3 ]
}

@test "overlay nvidia.sh dispatches by package family, never runs two families' overrides" {
  # Each branch must call exactly one of nvidia / nvidia-arch / nvidia-debian
  # overrides — running the rpm overrides on a pacman or apt base would fail
  # outright (they invoke rpm/dnf directly), not silently no-op.
  run grep -F 'IS_ARCH' "$OVERLAY_SH"
  [ "$status" -eq 0 ]
  run grep -F 'IS_DEBIAN' "$OVERLAY_SH"
  [ "$status" -eq 0 ]
  run grep -F 'run_buildscripts_for nvidia-arch' "$OVERLAY_SH"
  [ "$status" -eq 0 ]
  run grep -F 'run_buildscripts_for nvidia-debian' "$OVERLAY_SH"
  [ "$status" -eq 0 ]
}

# ── install layer: the load-bearing lines of 20-nvidia.sh ──────────────────

@test "20-nvidia.sh installs the akmods kmod with an exact kernel EVR match" {
  # The glob kmod-nvidia-${KERNEL_VRA}-*.rpm is the mechanism that makes a
  # kernel/kmod mismatch a loud dnf failure instead of a black screen.
  run grep -F '/tmp/akmods-nvidia-open-rpms/kmods/kmod-nvidia-"${KERNEL_VRA}"-*.rpm' "$INSTALL_SH"
  [ "$status" -eq 0 ]
  run grep -F "KERNEL_VRA=\"\$(rpm -q \"\$KERNEL_NAME\" --queryformat '%{EVR}.%{ARCH}')\"" "$INSTALL_SH"
  [ "$status" -eq 0 ]
}

@test "20-nvidia.sh refuses version skew between kmod and userspace driver" {
  run grep -F '"$KMOD_VERSION" != "$DRIVER_VERSION"' "$INSTALL_SH"
  [ "$status" -eq 0 ]
  # The mismatch branch must exit non-zero, not warn.
  run grep -A2 -F '"$KMOD_VERSION" != "$DRIVER_VERSION"' "$INSTALL_SH"
  [[ "$output" == *"exit 1"* ]]
}

@test "20-nvidia.sh takes the driver userspace from the akmods bundle, matched to the kmod" {
  # negativo17 keeps only its newest driver. When it moved ahead of the
  # centos-10 bundle (kmod 615.78.08, repo 620.85.02), every skipjack *-nvidia
  # cell died on "Unable to find a match: nvidia-driver-3:615.78.08" (run
  # 47559152674). The bundle ships its own userspace; it must be installed in
  # the kmod's transaction, at the kmod's version.
  run grep -F 'AKMODS_NVIDIA_USERSPACE_DIR="/tmp/akmods-nvidia-open-rpms/nvidia"' "$INSTALL_SH"
  [ "$status" -eq 0 ]
  run grep -A2 -F '/tmp/akmods-nvidia-open-rpms/kmods/kmod-nvidia-"${KERNEL_VRA}"-*.rpm \' "$INSTALL_SH"
  [[ "$output" == *'"${BUNDLE_USERSPACE_RPMS[@]}"'* ]]
  run grep -F '"${_nv_version}" != "${BUNDLE_KMOD_VERSION}"' "$INSTALL_SH"
  [ "$status" -eq 0 ]
  # A bundle without a usable set falls back to the version-pinned repo install.
  run grep -F '"nvidia-driver-${NVIDIA_PKG_VERSION}"' "$INSTALL_SH"
  [ "$status" -eq 0 ]
  run grep -F '"${NVIDIA_REPO_USERSPACE[@]}"' "$INSTALL_SH"
  [ "$status" -eq 0 ]
}

@test "20-nvidia.sh blacklists nouveau and sets the modeset karg" {
  run grep -F 'blacklist nouveau' "$INSTALL_SH"
  [ "$status" -eq 0 ]
  run grep -F 'nvidia-drm.modeset=1' "$INSTALL_SH"
  [ "$status" -eq 0 ]
  run grep -F '/usr/lib/bootc/kargs.d/00-nvidia.toml' "$INSTALL_SH"
  [ "$status" -eq 0 ]
}

@test "20-nvidia.sh avoids dnf config-manager (dnf4/dnf5 split across variants)" {
  # EL10 variants carry dnf4 (--set-enabled), bonito carries dnf5 (setopt);
  # either spelling breaks the other family. Repos are enabled per
  # transaction instead.
  # Match only code, not the header comment that documents this rule.
  run grep -E '^[^#]*dnf config-manager' "$INSTALL_SH"
  [ "$status" -ne 0 ]
  # The repo is derived (epel-nvidia vs fedora-nvidia) and enabled
  # per-transaction through the variable, never hardcoded.
  run grep -F -- '--enablerepo="${NVIDIA_REPO_ID}"' "$INSTALL_SH"
  [ "$status" -eq 0 ]
}

@test "20-nvidia.sh rebuilds the initramfs after installing the driver" {
  run grep -E 'dracut .*--kver "\$QUALIFIED_KERNEL"' "$INSTALL_SH"
  [ "$status" -eq 0 ]
}

@test "20-nvidia.sh force-includes sr_mod/cdrom/virtio_blk alongside the GPU drivers (tunaos#1499)" {
  # --no-hostonly alone stopped guaranteeing these three in the rebuilt
  # initramfs (10/10 red Bonito nightlies 08-03..08-13, verify-nvidia.sh's
  # boot-driver-parity check: sr_mod/cdrom/virtio_blk missing, the other 5
  # required drivers unaffected). Same fix mechanism as i915/amdgpu on the
  # same line: force them in via the 99-nvidia.conf force_drivers sed rather
  # than trust generic-mode autodetection.
  run grep -E 's@ nvidia @.*sr_mod.*cdrom.*virtio_blk.*@g' "$INSTALL_SH"
  [ "$status" -eq 0 ]
  # Applied to the dracut.conf.d file that actually gets sourced, and after
  # the omit_drivers->force_drivers rename (so it lands in force_drivers,
  # not a dead omit_drivers key).
  run awk '/omit_drivers.*force_drivers/{print NR; exit}' "$INSTALL_SH"
  local rename_line="$output"
  run awk '/sr_mod.*cdrom.*virtio_blk/{print NR; exit}' "$INSTALL_SH"
  [ -n "$rename_line" ] && [ -n "$output" ] && [ "$rename_line" -lt "$output" ]
}

# ── contract: verify-nvidia.sh behavioral tests against a fixture root ─────
#
# The script takes TUNAOS_NVIDIA_VERIFY_ROOT (same pattern as
# TUNAOS_OS_RELEASE in verify-branding.sh) and resolves rpm/modinfo/
# systemctl from PATH, so the real logic runs against a fake tree and stub
# tools. Each mutation below was verified to fail before the corresponding
# fixture piece existed.

KVER="6.12.0-55.el10.x86_64"

make_stub_tools() {
  # rpm stub: answers -q kernel and -q <pkg> --queryformat %{VERSION}.
  mkdir -p "${BATS_TEST_TMPDIR}/bin"
  cat > "${BATS_TEST_TMPDIR}/bin/rpm" <<STUB
#!/usr/bin/env bash
args="\$*"
case "\$args" in
  *"-q kernel"*) echo "${KVER}"; exit 0 ;;
  # -ql answers with the module files the kmod OWNS — the probe the contract
  # uses since the wmi-ec-backlight false match (run 31196251408): a name
  # glob found a mainline nvidia-prefixed module and failed modinfo on it.
  # The REAL recorded form, measured from the akmods bundle (rpm -qlp): the
  # kmod RPM records /lib/modules/... (UsrMove), while the files resolve to
  # /usr/lib/modules on disk. The fixture must model that mismatch — a stub
  # answering /usr/lib/... is how the probe's /usr-demanding filter passed
  # 23/23 locally while failing on the real image (run 31202648166).
  *"-ql kmod-nvidia"*) echo "/lib/modules/${KVER}/extra/nvidia/nvidia.ko.xz"; exit 0 ;;
  *kmod-nvidia*|*nvidia-driver-cuda*|*nvidia-container-toolkit*) printf '580.10.01'; exit 0 ;;
  *nvidia-driver*) printf '580.10.01'; exit 0 ;;
esac
exit 1
STUB
  cat > "${BATS_TEST_TMPDIR}/bin/modinfo" <<'STUB'
#!/usr/bin/env bash
echo "580.10.01"
STUB
  cat > "${BATS_TEST_TMPDIR}/bin/systemctl" <<'STUB'
#!/usr/bin/env bash
exit 0
STUB
  # lsinitrd stub: emits the boot-driver set the parity check demands
  # (paths as the real lsinitrd prints them, measured on yellowfin:kde).
  cat > "${BATS_TEST_TMPDIR}/bin/lsinitrd" <<STUB
#!/usr/bin/env bash
for d in sr_mod cdrom isofs squashfs virtio_scsi virtio_blk overlay loop; do
  echo "usr/lib/modules/${KVER}/kernel/drivers/misc/\${d}.ko.xz"
done
STUB
  chmod +x "${BATS_TEST_TMPDIR}/bin/"*
}

make_good_root() {
  local r="${BATS_TEST_TMPDIR}/root"
  mkdir -p \
    "$r/usr/lib/modules/${KVER}/extra/nvidia" \
    "$r/usr/lib/modprobe.d" \
    "$r/usr/lib/bootc/kargs.d" \
    "$r/usr/share/glvnd/egl_vendor.d" \
    "$r/usr/share/vulkan/icd.d" \
    "$r/usr/lib64/gbm" \
    "$r/usr/lib/dracut/dracut.conf.d" \
    "$r/usr/lib/systemd/system"
  touch "$r/usr/lib/modules/${KVER}/extra/nvidia/nvidia.ko.xz"
  echo initrd > "$r/usr/lib/modules/${KVER}/initramfs.img"
  echo "blacklist nouveau" > "$r/usr/lib/modprobe.d/00-nouveau-blacklist.conf"
  echo 'kargs = ["rd.driver.blacklist=nouveau", "modprobe.blacklist=nouveau", "nvidia-drm.modeset=1"]' \
    > "$r/usr/lib/bootc/kargs.d/00-nvidia.toml"
  echo '{}' > "$r/usr/share/glvnd/egl_vendor.d/10_nvidia.json"
  echo '{}' > "$r/usr/share/vulkan/icd.d/nvidia_icd.x86_64.json"
  touch "$r/usr/lib64/libEGL_nvidia.so.0" "$r/usr/lib64/libGLX_nvidia.so.0"
  touch "$r/usr/lib64/gbm/nvidia-drm_gbm.so"
  echo 'force_drivers+=" i915 amdgpu nvidia nvidia-drm "' \
    > "$r/usr/lib/dracut/dracut.conf.d/99-nvidia.conf"
  echo "$r"
}

run_verify() {
  PATH="${BATS_TEST_TMPDIR}/bin:$PATH" \
    TUNAOS_NVIDIA_VERIFY_ROOT="$1" \
    run bash "$VERIFY_SH"
}

@test "verify-nvidia passes on a complete driver install" {
  make_stub_tools
  root="$(make_good_root)"
  run_verify "$root"
  [ "$status" -eq 0 ]
  [[ "$output" == *"TUNAOS_NVIDIA_CONTRACT_OK"* ]]
}

@test "verify-nvidia fails when the kmod is for a different kernel" {
  make_stub_tools
  root="$(make_good_root)"
  rm "$root/usr/lib/modules/${KVER}/extra/nvidia/nvidia.ko.xz"
  run_verify "$root"
  [ "$status" -ne 0 ]
  [[ "$output" == *"TUNAOS_NVIDIA_CONTRACT_FAIL"* ]]
}

@test "verify-nvidia fails on kmod/userspace version skew" {
  make_stub_tools
  # Re-stub rpm so nvidia-driver reports a different version. Order matters:
  # the kmod-nvidia arm must match before the nvidia-driver arm, since
  # "kmod-nvidia" contains "nvidia-driver" as a substring? It does not — but
  # keep the arms explicit so the stub stays legible.
  cat > "${BATS_TEST_TMPDIR}/bin/rpm" <<STUB
#!/usr/bin/env bash
args="\$*"
case "\$args" in
  *"-q kernel"*) echo "${KVER}"; exit 0 ;;
  *kmod-nvidia*) printf '580.10.01'; exit 0 ;;
  *nvidia-driver-cuda*|*nvidia-container-toolkit*) printf '580.10.01'; exit 0 ;;
  *nvidia-driver*) printf '570.99.99'; exit 0 ;;
esac
exit 1
STUB
  chmod +x "${BATS_TEST_TMPDIR}/bin/rpm"
  root="$(make_good_root)"
  run_verify "$root"
  [ "$status" -ne 0 ]
  [[ "$output" == *"version skew"* ]]
}

@test "verify-nvidia fails when the Wayland GBM backend is missing" {
  make_stub_tools
  root="$(make_good_root)"
  rm "$root/usr/lib64/gbm/nvidia-drm_gbm.so"
  run_verify "$root"
  [ "$status" -ne 0 ]
  [[ "$output" == *"nvidia-drm_gbm.so"* ]]
}

@test "verify-nvidia fails when the modeset karg is absent" {
  make_stub_tools
  root="$(make_good_root)"
  echo 'kargs = ["rd.driver.blacklist=nouveau"]' \
    > "$root/usr/lib/bootc/kargs.d/00-nvidia.toml"
  run_verify "$root"
  [ "$status" -ne 0 ]
  [[ "$output" == *"nvidia-drm.modeset=1"* ]]
}

# ── initramfs parity: builtin drivers count (tunaos#1561) ─────────────────
#
# The floor list was measured on EL10, where CONFIG_BLK_DEV_SR=m and
# CONFIG_VIRTIO_BLK=m so every driver in it is a .ko. Fedora 43 sets both =y,
# making sr_mod, cdrom (selected by BLK_DEV_SR) and virtio_blk vmlinuz
# builtins with no .ko anywhere — and the check that demanded a .ko turned
# that into a deterministic FAIL on every bonito/bonito-rawhide nvidia flavor
# and gnome-nvidia-hwe on three EL variants, while gnome-hwe on the same
# kernel passed the qcow2 boot gate. These tests pin the fc43 *shape* — which
# drivers are .ko and which are builtin — so a future kernel that really does
# drop a boot driver still fails. The fixture keeps the EL10 $KVER string
# because nothing in the check branches on the version; only the shape counts,
# and hardcoding an fc43 exemption is precisely what the fix avoids.

# lsinitrd stub carrying only the drivers that are =m on BOTH configs.
stub_lsinitrd_modular_only() {
  cat > "${BATS_TEST_TMPDIR}/bin/lsinitrd" <<STUB
#!/usr/bin/env bash
for d in isofs squashfs virtio_scsi overlay loop; do
  echo "usr/lib/modules/${KVER}/kernel/fs/\${d}.ko.xz"
done
STUB
  chmod +x "${BATS_TEST_TMPDIR}/bin/lsinitrd"
}

# modules.builtin as the kernel ships it: relative paths, no compression
# suffix, one per line.
write_modules_builtin() {
  local root="$1"; shift
  local d
  : > "$root/usr/lib/modules/${KVER}/modules.builtin"
  for d in "$@"; do
    echo "kernel/drivers/${d}.ko" >> "$root/usr/lib/modules/${KVER}/modules.builtin"
  done
}

@test "verify-nvidia passes when the missing boot drivers are kernel builtins" {
  make_stub_tools
  root="$(make_good_root)"
  stub_lsinitrd_modular_only
  write_modules_builtin "$root" scsi/sr_mod cdrom/cdrom block/virtio_blk
  run_verify "$root"
  [ "$status" -eq 0 ]
  [[ "$output" == *"TUNAOS_NVIDIA_CONTRACT_OK"* ]]
  [[ "$output" == *"sr_mod is built into the kernel"* ]]
}

@test "verify-nvidia still fails a boot driver that is neither packed nor builtin" {
  make_stub_tools
  root="$(make_good_root)"
  stub_lsinitrd_modular_only
  # virtio_blk deliberately absent from both — an installed disk cannot boot.
  write_modules_builtin "$root" scsi/sr_mod cdrom/cdrom
  run_verify "$root"
  [ "$status" -ne 0 ]
  [[ "$output" == *"TUNAOS_NVIDIA_CONTRACT_FAIL"* ]]
  [[ "$output" == *"virtio_blk"* ]]
  [[ "$output" == *"not built into the kernel"* ]]
}

@test "verify-nvidia says so when modules.builtin cannot be read at all" {
  make_stub_tools
  root="$(make_good_root)"
  stub_lsinitrd_modular_only
  # No modules.builtin: builtin status is unprovable. That is still a FAIL,
  # but it must not be reported as "not builtin" — a missing record and a
  # measured absence are different diagnoses.
  rm -f "$root/usr/lib/modules/${KVER}/modules.builtin"
  run_verify "$root"
  [ "$status" -ne 0 ]
  [[ "$output" == *"modules.builtin is missing or empty"* ]]
}

@test "a builtin entry cannot be satisfied by a different module that contains its name" {
  make_stub_tools
  root="$(make_good_root)"
  stub_lsinitrd_modular_only
  # pktcdvd.ko must not satisfy cdrom; sr_mod/virtio_blk are real so cdrom is
  # the only driver left to fail.
  write_modules_builtin "$root" scsi/sr_mod block/virtio_blk block/pktcdvd
  run_verify "$root"
  [ "$status" -ne 0 ]
  [[ "$output" == *"initramfs is missing cdrom"* ]]
}

@test "verify-nvidia fails when a shipped suspend unit is disabled" {
  make_stub_tools
  root="$(make_good_root)"
  touch "$root/usr/lib/systemd/system/nvidia-suspend.service"
  cat > "${BATS_TEST_TMPDIR}/bin/systemctl" <<'STUB'
#!/usr/bin/env bash
exit 1
STUB
  chmod +x "${BATS_TEST_TMPDIR}/bin/systemctl"
  run_verify "$root"
  [ "$status" -ne 0 ]
  [[ "$output" == *"nvidia-suspend.service is shipped but not enabled"* ]]
}

# ── modprobe autoload path: no pipe into grep -q (tunaOS#4449) ───────────────
#
# `lsinitrd | grep -q` under pipefail reports a PRESENT path absent: grep -q
# exits on its first match while lsinitrd is still writing a
# multi-thousand-line listing, the producer dies of SIGPIPE (exit 141), and
# the pipeline fails. The gate must grep the listing captured for the
# boot-driver floor instead. The stub below puts the path on line 1 followed
# by ~200k filler lines, so the old pipe deterministically SIGPIPEs while
# capture-first passes on the same bytes (both measured locally: 141 vs 0).

@test "verify-nvidia modprobe gate survives a long initramfs listing" {
  make_stub_tools
  root="$(make_good_root)"
  echo 'CONFIG_MODPROBE_PATH="/usr/sbin/modprobe"' \
    > "$root/usr/lib/modules/${KVER}/config"
  mkdir -p "$root/usr/sbin" && touch "$root/usr/sbin/modprobe"
  cat > "${BATS_TEST_TMPDIR}/bin/lsinitrd" <<STUB
#!/usr/bin/env bash
echo "-rw-r--r-- 1 root root 12345 Jan  1  2020 usr/sbin/modprobe"
for d in sr_mod cdrom isofs squashfs virtio_scsi virtio_blk overlay loop; do
  echo "usr/lib/modules/${KVER}/kernel/drivers/misc/\${d}.ko.xz"
done
seq -f "filler-%g" 1 200000
STUB
  chmod +x "${BATS_TEST_TMPDIR}/bin/lsinitrd"
  run_verify "$root"
  [ "$status" -eq 0 ]
  [[ "$output" == *"exists in the image and the initramfs"* ]]
}

# ── kernel alignment (10-kernel-swap.sh) ───────────────────────────────────
#
# First contact (kde-nvidia proof run 31189433990): the exact-EVR gate fired
# because yellowfin's Kitten kernel and the akmods kmod kernel disagreed.
# The fix is bluefin-lts's mechanism — swap the image kernel to the one in
# the akmods /kernel-rpms cache, mounted from the SAME image as the kmods —
# so equality holds by construction. These tests run the real script against
# fixtures (TUNAOS_AKMODS_DIR / TUNAOS_KERNEL_RPMS_DIR / TUNAOS_AKMODS_CERT_DIR)
# with rpm/dnf/curl/uname stubbed on PATH.

SWAP_SH="${NVIDIA_DIR}/10-kernel-swap.sh"
AKMODS_KVER="6.12.0-247.el10.x86_64"

@test "kernel-swap exists, is executable, and sorts before the driver install" {
  [ -x "$SWAP_SH" ]
  # run_buildscripts_for sorts human-numerically; 10- must precede 20-.
  local first
  first="$(find "$NVIDIA_DIR" -maxdepth 1 -iname '*-*.sh' -type f | sort | head -1)"
  [ "$(basename "$first")" = "10-kernel-swap.sh" ]
}

@test "Containerfile.overlay mounts the akmods kernel cache alongside the kmods" {
  # Both mounts must come from the SAME akmods stage — that identity is the
  # by-construction guarantee.
  grep -qF 'from=akmods_nvidia_open,src=/rpms,dst=/tmp/akmods-nvidia-open-rpms' "${REPO_ROOT}/Containerfile.overlay"
  grep -qF 'from=akmods_nvidia_open,src=/kernel-rpms,dst=/tmp/kernel-rpms' "${REPO_ROOT}/Containerfile.overlay"
}

make_swap_stubs() {
  # $1 = EVR.ARCH that stubbed `rpm -q kernel` reports as installed
  mkdir -p "${BATS_TEST_TMPDIR}/bin"
  cat > "${BATS_TEST_TMPDIR}/bin/uname" <<'STUB'
#!/usr/bin/env bash
echo x86_64
STUB
  cat > "${BATS_TEST_TMPDIR}/bin/rpm" <<STUB
#!/usr/bin/env bash
echo "rpm \$*" >> "${BATS_TEST_TMPDIR}/tool.log"
case "\$*" in
  *"-q kernel"*) echo "$1"; exit 0 ;;
  *"--eval"*) echo "${BATS_TEST_TMPDIR}/rpmdb"; exit 0 ;;
  *"--rebuilddb"*)
    # Real rpm leaves the completed rebuild dir behind when its rename
    # endgame fails; the salvage path picks that up.
    if [[ "\${TUNAOS_TEST_REBUILD_RC:-0}" != 0 ]]; then
      mkdir -p "${BATS_TEST_TMPDIR}/rpmrebuilddb.42"
      echo rebuilt > "${BATS_TEST_TMPDIR}/rpmrebuilddb.42/rpmdb.sqlite"
    fi
    exit "\${TUNAOS_TEST_REBUILD_RC:-0}"
    ;;
esac
exit 0
STUB
  cat > "${BATS_TEST_TMPDIR}/bin/dnf" <<STUB
#!/usr/bin/env bash
echo "dnf \$*" >> "${BATS_TEST_TMPDIR}/tool.log"
exit 0
STUB
  cat > "${BATS_TEST_TMPDIR}/bin/curl" <<STUB
#!/usr/bin/env bash
echo "curl \$*" >> "${BATS_TEST_TMPDIR}/tool.log"
while [[ \$# -gt 0 ]]; do
  [[ "\$1" == -*o ]] && echo not-the-pinned-certificate > "\$2"
  shift
done
exit 0
STUB
  # The stubbed curl has no real certificate to give; the MOK certificate
  # tests below remove this stub to run the real checksum.
  cat > "${BATS_TEST_TMPDIR}/bin/sha256sum" <<STUB
#!/usr/bin/env bash
sed 's/^/sha256sum-stdin /' >> "${BATS_TEST_TMPDIR}/tool.log"
exit 0
STUB
  chmod +x "${BATS_TEST_TMPDIR}/bin/"*
}

make_swap_fixture() {
  mkdir -p "${BATS_TEST_TMPDIR}/akmods/kmods" "${BATS_TEST_TMPDIR}/kernel-rpms"
  touch "${BATS_TEST_TMPDIR}/akmods/kmods/kmod-nvidia-${AKMODS_KVER}-580.10.01-1.el10.x86_64.rpm"
  for p in kernel kernel-core kernel-modules kernel-modules-core kernel-modules-extra; do
    touch "${BATS_TEST_TMPDIR}/kernel-rpms/${p}-${AKMODS_KVER}.rpm"
  done
  # The rpmdb dir the stubbed `rpm --eval %_dbpath` names; the copy-up
  # guard round-trips it (cp -a → rm -rf → mv), and the sentinel proves
  # the contents survive the trip.
  mkdir -p "${BATS_TEST_TMPDIR}/rpmdb"
  echo sentinel > "${BATS_TEST_TMPDIR}/rpmdb/rpmdb.sqlite"
}

run_swap() {
  # TUNAOS_MODULES_ROOT is not optional here: the stale-tree cleanup would
  # otherwise iterate the TEST HOST's real /usr/lib/modules.
  mkdir -p "${BATS_TEST_TMPDIR}/modules"
  PATH="${BATS_TEST_TMPDIR}/bin:$PATH" \
    TUNAOS_AKMODS_DIR="${BATS_TEST_TMPDIR}/akmods" \
    TUNAOS_KERNEL_RPMS_DIR="${BATS_TEST_TMPDIR}/kernel-rpms" \
    TUNAOS_AKMODS_CERT_DIR="${BATS_TEST_TMPDIR}/certs" \
    TUNAOS_MODULES_ROOT="${BATS_TEST_TMPDIR}/modules" \
    run bash "$SWAP_SH"
}

@test "kernel-swap prints both bundle listings before touching anything" {
  make_swap_stubs "$AKMODS_KVER"
  make_swap_fixture
  run_swap
  [ "$status" -eq 0 ]
  [[ "$output" == *"akmods bundle contents"* ]]
  [[ "$output" == *"kmod-nvidia-${AKMODS_KVER}"* ]]
  [[ "$output" == *"akmods kernel cache contents"* ]]
  [[ "$output" == *"kernel-core-${AKMODS_KVER}.rpm"* ]]
}

@test "kernel-swap is a no-op when the image kernel already matches" {
  make_swap_stubs "$AKMODS_KVER"
  make_swap_fixture
  run_swap
  [ "$status" -eq 0 ]
  [[ "$output" == *"no swap needed"* ]]
  # No erase and no kernel install happened — and no rebuilddb either: the
  # copy-up guard exists to protect rpm WRITES, and the aligned branch
  # makes none, so running it there would only add risk to green cells.
  ! grep -q 'rpm --erase' "${BATS_TEST_TMPDIR}/tool.log"
  ! grep -q 'dnf -y install' "${BATS_TEST_TMPDIR}/tool.log"
  ! grep -q -- '--rebuilddb' "${BATS_TEST_TMPDIR}/tool.log"
}

@test "kernel-swap rebuilds the inherited rpmdb before its first destructive write" {
  # tunaOS#1823 on EL10 (#1725): the swap's rpm --erase/-ivh run against a
  # sqlite rpmdb inherited from a lower overlay layer, and every EL10
  # *-nvidia leg died in that transaction with "database disk image is
  # malformed" (albacore run 32090745718). The guard must force the db
  # through copy-up BEFORE the first write — rebuilddb after an erase has
  # already corrupted the db protects nothing, so the ORDER is the contract.
  make_swap_stubs "6.12.0-250.el10.x86_64"
  make_swap_fixture
  run_swap
  [ "$status" -eq 0 ]
  [[ "$output" == *"TUNAOS_RPMDB_PROBE=rebuilt-pre-swap"* ]]
  local rebuild_line first_erase_line
  rebuild_line="$(grep -n -- '--rebuilddb' "${BATS_TEST_TMPDIR}/tool.log" | head -1 | cut -d: -f1)"
  first_erase_line="$(grep -n -- '--erase' "${BATS_TEST_TMPDIR}/tool.log" | head -1 | cut -d: -f1)"
  [ -n "$rebuild_line" ]
  [ -n "$first_erase_line" ]
  [ "$rebuild_line" -lt "$first_erase_line" ]
}

@test "kernel-swap recreates the rpmdb dir in the upper layer before rebuilding it" {
  # Run 32143809963: the bare rebuild died at 'failed to replace old
  # database with new database' — overlayfs refuses the rebuild's final
  # directory rename while the dbpath is a lower-layer dir (EXDEV). The
  # guard must round-trip the directory (cp -a → rm -rf → mv) so every
  # later write is same-device, and must not lose the db doing it.
  make_swap_stubs "6.12.0-250.el10.x86_64"
  make_swap_fixture
  run_swap
  [ "$status" -eq 0 ]
  [ -d "${BATS_TEST_TMPDIR}/rpmdb" ]
  [ "$(cat "${BATS_TEST_TMPDIR}/rpmdb/rpmdb.sqlite")" = "sentinel" ]
  [ ! -e "${BATS_TEST_TMPDIR}/rpmdb.tbox-copyup" ]
}

@test "kernel-swap resolves a symlinked dbpath and round-trips the real directory" {
  # Round 2 of tunaOS#1823 (nightly 32323650607): the round-trip ran and
  # the rebuild still died at 'could not move new database in place' —
  # because on bootc/ostree images %_dbpath is a SYMLINK into
  # /usr/lib/sysimage/rpm, so round-tripping the literal path moved the
  # symlink and left the real directory in the lower layer. The guard
  # must readlink -f first and round-trip what the path resolves to.
  make_swap_stubs "6.12.0-250.el10.x86_64"
  make_swap_fixture
  rm -rf "${BATS_TEST_TMPDIR}/rpmdb"
  mkdir -p "${BATS_TEST_TMPDIR}/sysimage-rpm"
  echo sentinel > "${BATS_TEST_TMPDIR}/sysimage-rpm/rpmdb.sqlite"
  ln -s "${BATS_TEST_TMPDIR}/sysimage-rpm" "${BATS_TEST_TMPDIR}/rpmdb"
  run_swap
  [ "$status" -eq 0 ]
  # The REAL directory was round-tripped and survived intact...
  [ "$(cat "${BATS_TEST_TMPDIR}/sysimage-rpm/rpmdb.sqlite")" = "sentinel" ]
  [ ! -e "${BATS_TEST_TMPDIR}/sysimage-rpm.tbox-copyup" ]
  # ...and the symlink still points at it.
  [ -L "${BATS_TEST_TMPDIR}/rpmdb" ]
  [ "$(cat "${BATS_TEST_TMPDIR}/rpmdb/rpmdb.sqlite")" = "sentinel" ]
}

@test "kernel-swap salvages a completed rebuild file-level when rpm's rename fails" {
  # Round 4 of tunaOS#1823 (run 32339591457): the desktop-nvidia legs
  # inherit a db their stage-2 already corrupted at rest, so the
  # transaction NEEDS the rebuild's product — and rpm builds it, then
  # throws it away at the failing rename, printing 'replace files in ...
  # with files from .../rpmrebuilddb.NN to recover'. The guard must do
  # exactly that: a file-level swap, no directory rename involved.
  make_swap_stubs "6.12.0-250.el10.x86_64"
  make_swap_fixture
  TUNAOS_TEST_REBUILD_RC=1 run_swap
  [ "$status" -eq 0 ]
  [[ "$output" == *"TUNAOS_RPMDB_PROBE=rebuilt-salvaged"* ]]
  # The db dir now holds the rebuilt content, not the pre-rebuild one...
  [ "$(cat "${BATS_TEST_TMPDIR}/rpmdb/rpmdb.sqlite")" = "rebuilt" ]
  # ...and no rebuild residue remains beside it.
  [ ! -e "${BATS_TEST_TMPDIR}/rpmrebuilddb.42" ]
}

@test "kernel-swap replaces a mismatched kernel with the akmods one" {
  make_swap_stubs "6.12.0-250.el10.x86_64"  # the first-contact Kitten kernel
  make_swap_fixture
  run_swap
  [ "$status" -eq 0 ]
  [[ "$output" == *"swapping image kernel"* ]]
  grep -q -- '--erase kernel' "${BATS_TEST_TMPDIR}/tool.log"
  grep -q "rpm -ivh .*kernel-core-${AKMODS_KVER}.rpm" "${BATS_TEST_TMPDIR}/tool.log"
}

@test "kernel-swap replaces the parent's kernel-devel lock (tunaos#6068)" {
  make_swap_stubs "6.12.0-295.el10.x86_64"
  make_swap_fixture
  run_swap
  [ "$status" -eq 0 ]
  deleted="$(grep -n 'versionlock delete .*kernel-devel kernel-devel-matched' "${BATS_TEST_TMPDIR}/tool.log" | cut -d: -f1)"
  added="$(grep -n "versionlock add kernel-devel-${AKMODS_KVER%.*} " "${BATS_TEST_TMPDIR}/tool.log" | cut -d: -f1)"
  [ -n "$deleted" ] && [ -n "$added" ] && [ "$deleted" -lt "$added" ]
}

@test "kernel-swap installs the akmods kernel set with signature checking off" {
  # bonito-rawhide's kernel cache RPMs are not GPG-signed by ublue-os's
  # akmods build (true for every consumer, not just rawhide) -- run
  # 31663771496 died here on fedora-bootc:rawhide with "does not verify:
  # no signature" on all six kernel packages, while bonito installs the
  # identical unsigned set from the identical akmods bundle without
  # incident. The RPMs' bytes are fixed by the akmods-nvidia-open
  # digest in registry-map.yaml (tunaOS#4697); --nosignature drops
  # a GPG check that source was never going to pass, not one that would
  # have caught tampering.
  make_swap_stubs "6.12.0-250.el10.x86_64"
  make_swap_fixture
  run_swap
  [ "$status" -eq 0 ]
  grep -q -- 'rpm -ivh --nosignature' "${BATS_TEST_TMPDIR}/tool.log"
}

@test "kernel-swap keeps automatic dracut temporary output on the boot filesystem" {
  # The kernel RPM's post-transaction scriptlet invokes dracut before the
  # overlay's explicit rebuild. With /boot mounted as tmpfs, leaving dracut's
  # default temp directory elsewhere makes its final rename fail with EXDEV.
  grep -qF 'TMPDIR=/boot rpm -ivh --nosignature' "$SWAP_SH"
}

@test "kernel-swap fails loudly when the cache holds no kernel at all" {
  make_swap_stubs "$AKMODS_KVER"
  make_swap_fixture
  rm "${BATS_TEST_TMPDIR}/kernel-rpms/"*
  run_swap
  [ "$status" -ne 0 ]
  [[ "$output" == *"could not detect a kernel version"* ]]
}

@test "kernel-swap refuses a MOK certificate that is not the pinned one" {
  # tunaOS#4697: users enroll this file in their firmware's MOK list.
  make_swap_stubs "$AKMODS_KVER"
  make_swap_fixture
  rm "${BATS_TEST_TMPDIR}/bin/sha256sum"
  run_swap
  [ "$status" -ne 0 ]
  [[ "$output" == *"akmods-ublue.der: FAILED"* ]]
}

@test "kernel-swap fetches the MOK certificate from a commit and checks its hash" {
  make_swap_stubs "$AKMODS_KVER"
  make_swap_fixture
  run_swap
  [ "$status" -eq 0 ]
  grep -qE 'curl .*ublue-os/akmods/raw/[0-9a-f]{40}/certs/public_key\.der' "${BATS_TEST_TMPDIR}/tool.log"
  grep -qE 'sha256sum-stdin [0-9a-f]{64}  .*/certs/akmods-ublue\.der$' "${BATS_TEST_TMPDIR}/tool.log"
}

@test "kernel-swap refuses to run on non-x86_64" {
  make_swap_stubs "$AKMODS_KVER"
  make_swap_fixture
  cat > "${BATS_TEST_TMPDIR}/bin/uname" <<'STUB'
#!/usr/bin/env bash
echo aarch64
STUB
  chmod +x "${BATS_TEST_TMPDIR}/bin/uname"
  run_swap
  [ "$status" -ne 0 ]
  [[ "$output" == *"only supports x86_64"* ]]
}

@test "20-nvidia.sh derives the userspace repo family from the akmods dist tag" {
  # .elNN → epel-nvidia, .fcNN → fedora-nvidia, fallback fedora-43. The el
  # arm must be checked FIRST (an .el10 bundle must never land on Fedora
  # userspace — first contact showed the centos-10 bundle is .el10-tagged).
  grep -qF 'AKMODS_EL_VERSION=' "$INSTALL_SH"
  grep -qF 'NVIDIA_REPO_ID="epel-nvidia"' "$INSTALL_SH"
  run awk '/AKMODS_EL_VERSION.\}. \]\]/{print NR; exit}' "$INSTALL_SH"
  local el_line="$output"
  run awk '/AKMODS_FEDORA_VERSION.\}. \]\]/{print NR; exit}' "$INSTALL_SH"
  [ -n "$el_line" ] && [ -n "$output" ] && [ "$el_line" -lt "$output" ]
  # Both driver transactions must enable the derived repo, not a hardcoded one.
  grep -qF 'NVIDIA_REPO_ARGS=(--enablerepo="${NVIDIA_REPO_ID}")' "$INSTALL_SH"
  run grep -c 'dnf -y install "${NVIDIA_REPO_ARGS\[@\]}"' "$INSTALL_SH"
  [ "$output" -eq 2 ]
}

@test "every *-nvidia flavor in build-config is linux/amd64 only" {
  command -v python3 >/dev/null || skip "python3 not installed"
  python3 -c "import yaml" 2>/dev/null || skip "pyyaml not installed"
  run python3 -c "
import yaml
d = yaml.safe_load(open('${REPO_ROOT}/.github/build-config.yml'))
bad = [(v['id'], f['id'], f.get('platforms'))
       for v in d['variants'] for f in v['flavors']
       if 'nvidia' in f['id'] and f.get('platforms') != ['linux/amd64']]
assert not bad, bad
print('ok')
"
  [ "$status" -eq 0 ]
}

# ── stale kernel trees and initramfs parity (run 31208526159) ──────────────
#
# rpm --erase keeps a module directory alive when it holds generated
# (unowned) files, and later driver scriptlets repopulate its metadata. The
# yellowfin:kde-nvidia live ISO resolved its kernel version against that
# husk, generated an initrd with tacklebox hooks and ZERO drivers, and hung
# in dracut with no sr0 — while the swapped kernel's own initramfs, one
# directory over, carried every driver the boot needed (measured: parent
# 705 modules, nvidia 720, both including sr_mod/cdrom/isofs/virtio_scsi).

@test "kernel-swap removes the stale kernel tree the erase leaves behind" {
  make_swap_stubs "6.12.0-250.el10.x86_64"
  make_swap_fixture
  # The husk: generated files survive the rpm erase.
  mkdir -p "${BATS_TEST_TMPDIR}/modules/6.12.0-250.el10.x86_64/kernel"
  touch "${BATS_TEST_TMPDIR}/modules/6.12.0-250.el10.x86_64/modules.dep"
  mkdir -p "${BATS_TEST_TMPDIR}/modules/${AKMODS_KVER}"
  run_swap
  [ "$status" -eq 0 ]
  [[ "$output" == *"removing stale kernel module tree"* ]]
  [ ! -d "${BATS_TEST_TMPDIR}/modules/6.12.0-250.el10.x86_64" ]
  [ -d "${BATS_TEST_TMPDIR}/modules/${AKMODS_KVER}" ]
}

@test "kernel-swap leaves the module root alone when already aligned" {
  make_swap_stubs "$AKMODS_KVER"
  make_swap_fixture
  mkdir -p "${BATS_TEST_TMPDIR}/modules/${AKMODS_KVER}"
  run_swap
  [ "$status" -eq 0 ]
  [[ "$output" != *"removing stale kernel module tree"* ]]
  [ -d "${BATS_TEST_TMPDIR}/modules/${AKMODS_KVER}" ]
}

@test "verify-nvidia fails when a stale second kernel tree survives" {
  make_stub_tools
  root="$(make_good_root)"
  mkdir -p "$root/usr/lib/modules/6.12.0-250.el10.x86_64"
  run_verify "$root"
  [ "$status" -ne 0 ]
  [[ "$output" == *"kernel module trees under /usr/lib/modules"* ]]
}

# ── kabi entries are not kernel trees (#1118, run 31235806989) ─────────────
#
# The driver transaction pulls kernel-abi-stablelists from baseos. Its whole
# payload under /lib/modules is the five entries reproduced below (read out
# of the rpm header of kernel-abi-stablelists-6.12.0-254.el10.noarch):
# kabi-current, a symlink to the kabi-rhel103 DIRECTORY, plus kabi-rhel100
# through kabi-rhel103. Counting every /usr/lib/modules entry read that as
# "6 kernel module trees" and failed six *-nvidia amd64 variants whose other
# assertions all passed. They hold kabi_stablelist_<arch> text files: no
# vmlinuz, no modules.dep, no kernel-release name.

make_kabi_entries() {
  local r="$1"
  mkdir -p "$r/usr/lib/modules/kabi-rhel10"{0,1,2,3}
  for n in 0 1 2 3; do
    touch "$r/usr/lib/modules/kabi-rhel10${n}/kabi_stablelist_x86_64"
  done
  ln -sfn kabi-rhel103 "$r/usr/lib/modules/kabi-current"
}

@test "verify-nvidia passes with kernel-abi-stablelists' kabi entries present" {
  make_stub_tools
  root="$(make_good_root)"
  make_kabi_entries "$root"
  run_verify "$root"
  [ "$status" -eq 0 ]
  [[ "$output" == *"single kernel module tree (${KVER})"* ]]
  # Reported as evidence, not counted — a silent skip would hide a real
  # surprise entry the next time one appears.
  [[ "$output" == *"non-kernel /usr/lib/modules entries"* ]]
  [[ "$output" == *"kabi-current"* ]]
}

@test "verify-nvidia still fails on a stale kernel tree beside the kabi entries" {
  make_stub_tools
  root="$(make_good_root)"
  make_kabi_entries "$root"
  mkdir -p "$root/usr/lib/modules/6.12.0-250.el10.x86_64"
  run_verify "$root"
  [ "$status" -ne 0 ]
  [[ "$output" == *"2 kernel module trees under /usr/lib/modules"* ]]
  # The names, so the next failure diagnoses itself.
  [[ "$output" == *"6.12.0-250.el10.x86_64"* ]]
}

@test "kernel-swap does not delete the rpm-owned kabi entries" {
  make_swap_stubs "6.12.0-250.el10.x86_64"
  make_swap_fixture
  mkdir -p "${BATS_TEST_TMPDIR}/modules/6.12.0-250.el10.x86_64"
  mkdir -p "${BATS_TEST_TMPDIR}/modules/${AKMODS_KVER}"
  mkdir -p "${BATS_TEST_TMPDIR}/modules/kabi-rhel103"
  touch "${BATS_TEST_TMPDIR}/modules/kabi-rhel103/kabi_stablelist_x86_64"
  ln -sfn kabi-rhel103 "${BATS_TEST_TMPDIR}/modules/kabi-current"
  run_swap
  [ "$status" -eq 0 ]
  [ ! -d "${BATS_TEST_TMPDIR}/modules/6.12.0-250.el10.x86_64" ]
  [ -f "${BATS_TEST_TMPDIR}/modules/kabi-rhel103/kabi_stablelist_x86_64" ]
  [ -L "${BATS_TEST_TMPDIR}/modules/kabi-current" ]
  [[ "$output" == *"keeping non-kernel /usr/lib/modules entry kabi-rhel103"* ]]
}

@test "verify-nvidia fails when the initramfs lacks a boot-critical driver" {
  make_stub_tools
  root="$(make_good_root)"
  # lsinitrd that forgot the CD/SCSI path — the exact live-ISO hang shape.
  cat > "${BATS_TEST_TMPDIR}/bin/lsinitrd" <<STUB
#!/usr/bin/env bash
for d in squashfs virtio_blk overlay loop; do
  echo "usr/lib/modules/${KVER}/kernel/drivers/misc/\${d}.ko.xz"
done
STUB
  chmod +x "${BATS_TEST_TMPDIR}/bin/lsinitrd"
  run_verify "$root"
  [ "$status" -ne 0 ]
  [[ "$output" == *"initramfs is missing sr_mod"* ]]
  [[ "$output" == *"initramfs is missing virtio_scsi"* ]]
}

@test "verify-nvidia fails when the installed kernel has no initramfs at all" {
  make_stub_tools
  root="$(make_good_root)"
  rm "$root/usr/lib/modules/${KVER}/initramfs.img"
  run_verify "$root"
  [ "$status" -ne 0 ]
  [[ "$output" == *"missing or empty initramfs"* ]]
}

# ── kernel module autoload path (tunaOS#2518) ──────────────────────────────
#
# An EL10 *-nvidia-hwe image runs a Fedora kernel whose CONFIG_MODPROBE_PATH is
# /usr/bin/modprobe. EL10 only ships /usr/sbin/modprobe, so the kernel could not
# autoload fs-xfs and sysroot.mount failed with "unknown filesystem type 'xfs'"
# even though xfs.ko.xz was in the initramfs.

write_kernel_config() {
  # $1 root, $2 CONFIG_MODPROBE_PATH value
  printf 'CONFIG_MODULES=y\nCONFIG_MODPROBE_PATH="%s"\n' "$2" \
    > "$1/usr/lib/modules/${KVER}/config"
}

stub_lsinitrd_with() {
  # The boot-driver set plus the given extra lsinitrd lines, in the long form
  # real lsinitrd prints.
  cat > "${BATS_TEST_TMPDIR}/bin/lsinitrd" <<STUB
#!/usr/bin/env bash
for d in sr_mod cdrom isofs squashfs virtio_scsi virtio_blk overlay loop; do
  echo "-rw-r--r--   1 root     root         1000 Jan  1  1970 usr/lib/modules/${KVER}/kernel/drivers/misc/\${d}.ko.xz"
done
$(for l in "$@"; do printf 'echo "%s"\n' "$l"; done)
STUB
  chmod +x "${BATS_TEST_TMPDIR}/bin/lsinitrd"
}

@test "verify-nvidia fails when the kernel's modprobe path does not exist in the image" {
  make_stub_tools
  root="$(make_good_root)"
  write_kernel_config "$root" /usr/bin/modprobe
  mkdir -p "$root/usr/sbin" "$root/usr/bin"
  touch "$root/usr/bin/kmod"
  ln -s ../bin/kmod "$root/usr/sbin/modprobe"
  run_verify "$root"
  [ "$status" -ne 0 ]
  [[ "$output" == *"/usr/bin/modprobe to autoload modules and it does not exist"* ]]
}

@test "verify-nvidia fails when the initramfs lacks the kernel's modprobe path" {
  make_stub_tools
  root="$(make_good_root)"
  write_kernel_config "$root" /usr/bin/modprobe
  mkdir -p "$root/usr/bin"
  touch "$root/usr/bin/kmod"
  ln -s kmod "$root/usr/bin/modprobe"
  # initramfs has only the EL10 spelling of modprobe
  stub_lsinitrd_with "lrwxrwxrwx   1 root     root           11 Jan  1  1970 usr/sbin/modprobe -> ../bin/kmod"
  run_verify "$root"
  [ "$status" -ne 0 ]
  [[ "$output" == *"initramfs does not carry /usr/bin/modprobe"* ]]
}

@test "verify-nvidia passes when the kernel's modprobe path is in the image and the initramfs" {
  make_stub_tools
  root="$(make_good_root)"
  write_kernel_config "$root" /usr/bin/modprobe
  mkdir -p "$root/usr/bin"
  touch "$root/usr/bin/kmod"
  ln -s kmod "$root/usr/bin/modprobe"
  stub_lsinitrd_with "lrwxrwxrwx   1 root     root            4 Jan  1  1970 usr/bin/modprobe -> kmod"
  run_verify "$root"
  [ "$status" -eq 0 ]
  [[ "$output" == *"modprobe path /usr/bin/modprobe exists in the image and the initramfs"* ]]
}

@test "verify-nvidia accepts an EL10 kernel whose modprobe path already resolves" {
  make_stub_tools
  root="$(make_good_root)"
  write_kernel_config "$root" /usr/sbin/modprobe
  mkdir -p "$root/usr/bin" "$root/usr/sbin"
  touch "$root/usr/bin/kmod"
  ln -s ../bin/kmod "$root/usr/sbin/modprobe"
  stub_lsinitrd_with "lrwxrwxrwx   1 root     root           11 Jan  1  1970 usr/sbin/modprobe -> ../bin/kmod"
  run_verify "$root"
  [ "$status" -eq 0 ]
  [[ "$output" == *"modprobe path /usr/sbin/modprobe exists in the image and the initramfs"* ]]
}

@test "20-nvidia.sh links the kernel's modprobe path and carries it into the initramfs (tunaOS#2518)" {
  # Reads the path from the kernel's own config rather than hardcoding Fedora's
  # /usr/bin/modprobe, so a kernel whose path already exists changes nothing.
  run grep -F 'CONFIG_MODPROBE_PATH' "$INSTALL_SH"
  [ "$status" -eq 0 ]
  run grep -E 'DRACUT_EXTRA_ARGS\+=\(--install "\$KERNEL_MODPROBE_PATH"\)' "$INSTALL_SH"
  [ "$status" -eq 0 ]
  run grep -E '^/usr/bin/dracut .*"\$\{DRACUT_EXTRA_ARGS\[@\]\}"' "$INSTALL_SH"
  [ "$status" -eq 0 ]
  # The link is made before the initramfs is rebuilt.
  run awk '/ln -s .*KERNEL_MODPROBE_PATH/{print NR; exit}' "$INSTALL_SH"
  local link_line="$output"
  run awk '/^\/usr\/bin\/dracut /{print NR; exit}' "$INSTALL_SH"
  [ -n "$link_line" ] && [ -n "$output" ] && [ "$link_line" -lt "$output" ]
  # --filesystems is what #2517 showed breaks the non-HWE cells.
  run grep -E '^[^#]*--filesystems' "$INSTALL_SH"
  [ "$status" -ne 0 ]
}

# Runs 20-nvidia.sh's bundle selection and its first dnf transaction against a
# fixture bundle, with rpm reading name and version from the file name and dnf
# logging what it was asked to install.
_bundle_transaction() {
  export NVIDIA_REPO_ID="${NVIDIA_REPO_ID:-epel-nvidia}"
  local root="$BATS_TEST_TMPDIR/bundle"
  local start end
  start=$(grep -n '^AKMODS_NVIDIA_USERSPACE_DIR=' "$INSTALL_SH" | cut -d: -f1)
  end=$(grep -n '"${BUNDLE_USERSPACE_RPMS\[@\]}"$' "$INSTALL_SH" | head -1 | cut -d: -f1)
  echo "ID=${BUNDLE_BASE_ID:-almalinux}" >"$BATS_TEST_TMPDIR/os-release"
  sed -n "${start},${end}p" "$INSTALL_SH" |
    sed -e "s#/tmp/akmods-nvidia-open-rpms#${root}#g" -e "s#/etc/os-release#$BATS_TEST_TMPDIR/os-release#g" \
      >"$BATS_TEST_TMPDIR/block.sh"
  run bash -c '
    set -euo pipefail
    rpm() { local f="${*: -1}"; f="${f##*/}"; f="${f%.rpm}"; f="${f%.*}"; f="${f%-*}"
      case "$*" in *NAME*) printf %s "${f%-*}" ;; *) printf %s "${f##*-}" ;; esac; }
    uname() { echo x86_64; }
    KERNEL_VRA=6.12.0-273.el10.x86_64
    NVIDIA_REPO_ARGS=(--enablerepo="$NVIDIA_REPO_ID") NVIDIA_SELINUX_RPMS=()
    dnf() { printf "%s\n" "$@" | sed "s#.*/##" >"$DNF_LOG"; }
    source "$1"
  ' _ "$BATS_TEST_TMPDIR/block.sh"
}

_make_bundle() {
  local root="$BATS_TEST_TMPDIR/bundle" pkg
  mkdir -p "$root/nvidia" "$root/kmods" "$root/ublue-os"
  touch "$root/kmods/kmod-nvidia-6.12.0-273.el10.x86_64-615.78.08-1.el10.x86_64.rpm"
  touch "$root/ublue-os/ublue-os-nvidia-addons-0.15-2.el10.noarch.rpm"
  touch "$root/nvidia/nvidia-kmod-common-615.78.08-1.el10.noarch.rpm"
  for pkg in nvidia-modprobe nvidia-driver nvidia-driver-libs nvidia-driver-common \
    nvidia-driver-cuda nvidia-driver-cuda-libs libnvidia-fbc nvidia-settings \
    nvidia-persistenced nvidia-libXNVCtrl nvidia-libXNVCtrl-devel; do
    touch "$root/nvidia/${pkg}-615.78.08-1.el10.x86_64.rpm"
  done
  touch "$root/nvidia/nvidia-driver-libs-615.78.08-1.el10.i686.rpm"
  touch "$root/nvidia/nvidia-xconfig-620.85.02-1.el10.x86_64.rpm"
}

@test "20-nvidia.sh installs the bundle's companion RPMs (nvidia-libXNVCtrl) at the kmod's version" {
  # Run 47667939246: nvidia-settings from the bundle needs nvidia-libXNVCtrl
  # of the same build, which the repo (newest driver only) does not carry.
  _make_bundle
  export DNF_LOG="$BATS_TEST_TMPDIR/dnf.log"
  _bundle_transaction
  [ "$status" -eq 0 ]
  grep -qx 'nvidia-libXNVCtrl-615.78.08-1.el10.x86_64.rpm' "$DNF_LOG"
  grep -qx 'nvidia-settings-615.78.08-1.el10.x86_64.rpm' "$DNF_LOG"
  grep -qx 'nvidia-kmod-common-615.78.08-1.el10.noarch.rpm' "$DNF_LOG"
  grep -qx 'kmod-nvidia-6.12.0-273.el10.x86_64-615.78.08-1.el10.x86_64.rpm' "$DNF_LOG"
  ! grep -q 'devel' "$DNF_LOG"
  ! grep -q 'i686' "$DNF_LOG"
  ! grep -q 'nvidia-xconfig' "$DNF_LOG"
}

# The X11 driver and nvidia-xconfig (which requires it) need
# xorg-x11-server-Xorg, at the kmod's version.
_add_x11_companions() {
  local pkg
  for pkg in xorg-x11-nvidia nvidia-xconfig; do
    touch "$BATS_TEST_TMPDIR/bundle/nvidia/${pkg}-615.78.08-1.fc44.x86_64.rpm"
  done
}

@test "20-nvidia.sh skips the Xorg companions of a Fedora bundle on an EL base (tunaOS#2518)" {
  # Run 52755686118: "nothing provides xorg-x11-server-Xorg(x86-64) needed by
  # xorg-x11-nvidia-3:620.85.02-1.fc44.x86_64" on albacore:gnome-nvidia-hwe.
  _make_bundle
  _add_x11_companions
  export DNF_LOG="$BATS_TEST_TMPDIR/dnf.log" NVIDIA_REPO_ID=fedora-nvidia BUNDLE_BASE_ID=almalinux
  _bundle_transaction
  [ "$status" -eq 0 ]
  [[ "$output" == *"skipping xorg-x11-nvidia"* ]]
  run grep -E '^(xorg-x11-nvidia|nvidia-xconfig)-' "$DNF_LOG"
  [ "$status" -eq 1 ]
  grep -qx 'nvidia-libXNVCtrl-615.78.08-1.el10.x86_64.rpm' "$DNF_LOG"
}

@test "20-nvidia.sh keeps the Xorg companions on a Fedora base and for an EL bundle" {
  _make_bundle
  _add_x11_companions
  export DNF_LOG="$BATS_TEST_TMPDIR/dnf.log"
  local case_
  for case_ in fedora-nvidia:fedora epel-nvidia:almalinux; do
    export NVIDIA_REPO_ID="${case_%:*}" BUNDLE_BASE_ID="${case_#*:}"
    _bundle_transaction
    [ "$status" -eq 0 ]
    grep -q '^xorg-x11-nvidia-' "$DNF_LOG"
    grep -q '^nvidia-xconfig-' "$DNF_LOG"
  done
}

@test "20-nvidia.sh leaves the userspace to the repo when the bundle lacks a required package" {
  _make_bundle
  rm "$BATS_TEST_TMPDIR/bundle/nvidia/nvidia-persistenced-615.78.08-1.el10.x86_64.rpm"
  export DNF_LOG="$BATS_TEST_TMPDIR/dnf.log"
  _bundle_transaction
  [ "$status" -eq 0 ]
  [[ "$output" == *"installing userspace from epel-nvidia"* ]]
  grep -q '^kmod-nvidia-' "$DNF_LOG"
  ! grep -q '^nvidia-' "$DNF_LOG"
  ! grep -q '^libnvidia-' "$DNF_LOG"
}
