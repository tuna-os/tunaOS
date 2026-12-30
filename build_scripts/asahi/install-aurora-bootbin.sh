#!/usr/bin/env bash
# Make Aurora's update-aura work on a bootc image, and run it at boot.
#
# Run this after the update-aura package is installed. It works on the Fedora,
# Debian, Ubuntu and Arch packages (ADR 0020, "boot.bin on bootc"). DESTDIR is for
# tests.
set -euo pipefail

DEST="${DESTDIR:-}"
SOURCE="$(cd "$(dirname "$0")" && pwd)/aurora-bootbin"
LIB=/usr/libexec/tunaos/aurora-bootbin
UNITS=/usr/lib/systemd/system
FRONT="${DEST}/usr/bin/update-aura"

die() {
	echo "ERROR: $*" >&2
	exit 1
}

[ -f "$FRONT" ] || die "update-aura is not installed"
[ -f "${DEST}${UNITS}/aurora-stage2-commit.service" ] || die "update-aura ships no aurora-stage2-commit.service"

install -D -m 0755 "${SOURCE}/aurora_bootbin.py" "${DEST}${LIB}/aurora_bootbin.py"
install -D -m 0755 "${SOURCE}/refresh" "${DEST}${LIB}/refresh"

# Each package has its own way in. Fail the build if a new package changes it,
# because update-aura would then refuse every run on bootc.
# shellcheck disable=SC2016 # the dollar signs are text of update-aura
if grep -qF 'python3 "$AURORA_BOOTCHAIN"' "$FRONT"; then
	# Debian, Ubuntu and Arch: the package reads the updater's path from its config.
	grep -qF '/etc/default/update-aura' "$FRONT" || die "update-aura no longer reads /etc/default/update-aura"
	CONFIG="${DEST}/etc/default/update-aura"
	LINE="AURORA_BOOTCHAIN=${LIB}/aurora_bootbin.py"
else
	# Fedora: the package runs python3 on a fixed path, after its config.
	grep -qF 'python3 /usr/libexec/aurora/bootchain.py' "$FRONT" || die "update-aura no longer runs bootchain.py"
	grep -qF 'source /etc/sysconfig/update-aura' "$FRONT" || die "update-aura no longer reads /etc/sysconfig/update-aura"
	install -D -m 0755 "${SOURCE}/python3" "${DEST}${LIB}/python3"
	CONFIG="${DEST}/etc/sysconfig/update-aura"
	LINE="PATH=${LIB}:\$PATH"
fi
install -d "$(dirname "$CONFIG")"
grep -qxF "$LINE" "$CONFIG" 2>/dev/null ||
	printf '\n# TunaOS: read bootc deployments (ADR 0020).\n%s\n' "$LINE" >>"$CONFIG"

# aurora-stage2-commit stays the one boot.bin owner: it commits a trial, then
# composes Stage 2 from the deployment that booted.
install -d "${DEST}${UNITS}/aurora-stage2-commit.service.d"
cat >"${DEST}${UNITS}/aurora-stage2-commit.service.d/50-tunaos-bootbin.conf" <<-UNIT
	[Service]
	ExecStartPost=${LIB}/refresh
UNIT

# The package's repair unit runs kernel-install for kernels without a BLS entry
# named after them. No bootc entry is, so keep it off both bootc backends.
if [ -f "${DEST}${UNITS}/aurora-kernel-install-repair.service" ]; then
	install -d "${DEST}${UNITS}/aurora-kernel-install-repair.service.d"
	cat >"${DEST}${UNITS}/aurora-kernel-install-repair.service.d/50-tunaos-bootbin.conf" <<-UNIT
		[Unit]
		ConditionPathExists=!/run/ostree-booted
		ConditionKernelCommandLine=!composefs
		ConditionKernelCommandLine=!composefs.digest
	UNIT
fi
