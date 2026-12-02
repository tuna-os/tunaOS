#!/usr/bin/env bash
# Install the installed-system TAP checks (checks/e2e-runtime-checks.sh) and
# tunaos-e2e-runtime-checks.service, the unit that runs them at boot.
#
# The checks are CI output. They print TAP lines, "# AGENT:" hints for a CI
# reader and TUNAOS_INSTALL_CHECKS_RESULT on the serial console, where
# scripts/iso-e2e.sh and scripts/corral-boot-gate.sh read them. A person who
# boots the image must not see them (tunaOS#5193: a live stick written by the
# Media Writer printed the whole block on its console). So the unit runs only
# when the E2E harness asks for it, by either of:
#
#   the system credential tunaos.e2e   scripts/iso-e2e.sh sets it with
#                                      -smbios type=11 on every QEMU boot
#   the kernel argument tunaos.e2e     scripts/corral-boot-gate.sh adds it
#                                      with --karg
#
# The `|` prefix makes the two conditions alternatives: one is enough. Only a
# hypervisor sets SMBIOS credentials, and no boot entry we ship has the
# argument, so a user's boot skips the unit and prints nothing.
#
# The checks used to be a second ExecStart of tunaos-desktop-contract.service.
# That unit stays on every boot: its TUNAOS_DESKTOP_CONTRACT_* marker is the
# boot gate's pass signal on paths that do not set either condition.
#
# Called from both desktop install paths (install-desktop.sh and
# configure-desktop-runtime.sh). Idempotent.
#
# USAGE
#   install-e2e-runtime-checks.sh <desktop>
#
# ENVIRONMENT
#   TUNAOS_BUILD_CONTEXT     build context root (default: /run/context)
#   TUNAOS_E2E_CHECKS_DEST   install under this root instead of / (tests)

set -euo pipefail

desktop="${1:?usage: install-e2e-runtime-checks.sh <desktop>}"
ctx="${TUNAOS_BUILD_CONTEXT:-/run/context}"
dest="${TUNAOS_E2E_CHECKS_DEST:-}"
unit=tunaos-e2e-runtime-checks.service

install -Dm0755 "${ctx}/build_scripts/checks/e2e-runtime-checks.sh" \
	"${dest}/usr/libexec/tunaos/e2e-runtime-checks"

install -d "${dest}/usr/lib/systemd/system"
cat >"${dest}/usr/lib/systemd/system/${unit}" <<EOF
[Unit]
Description=TunaOS installed-system checks for the E2E harness (${desktop})
# CI output only: runs when the E2E harness sets the credential or the kernel
# argument tunaos.e2e (build_scripts/install-e2e-runtime-checks.sh).
ConditionCredential=|tunaos.e2e
ConditionKernelCommandLine=|tunaos.e2e
# Judge the settled desktop, after the desktop contract has reported. Ordering
# only: the checks still report when the contract fails.
After=display-manager.service dconf-update.service tunaos-desktop-contract.service

[Service]
Type=oneshot
ExecStart=-/usr/libexec/tunaos/e2e-runtime-checks ${desktop}
StandardOutput=journal+console
StandardError=journal+console
TimeoutStartSec=90

[Install]
WantedBy=graphical.target
EOF

# The preset (system_files/.../50-tunaos.preset) keeps it enabled through the
# first-boot preset pass; the symlink enables it in the image itself.
if [[ -z "$dest" ]] && command -v systemctl >/dev/null 2>&1; then
	systemctl enable tunaos-e2e-runtime-checks.service
else
	install -d "${dest}/etc/systemd/system/graphical.target.wants"
	ln -sfn "/usr/lib/systemd/system/${unit}" \
		"${dest}/etc/systemd/system/graphical.target.wants/${unit}"
fi
echo "e2e runtime checks installed: ${unit} (desktop=${desktop}, runs only with tunaos.e2e)"
