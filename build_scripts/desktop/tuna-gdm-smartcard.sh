#!/usr/bin/env bash

# GDM's smart-card service for Arch-based Tuna images (tunaOS#6149). This is
# login policy: the owner reviews every change to the PAM rules below.
#
# Arch GDM's gdm-smartcard runs pam_pkcs11.so, which only the AUR has, so no
# card can log in or unlock. This file in /etc replaces the vendor service in
# /usr/lib/pam.d. It follows GDM's data/pam-arch/gdm-smartcard.pam with
# pam_sss.so in place of pam_pkcs11.so, as tuna-desktop's
# share/pam.d/tuna-lock-smartcard does. The pam_oo7.so rules are left out
# because the image has no oo7, so the pam_gdm.so jump is 1, not 2.
#
# require_cert_auth makes the card the only way through: when sssd is absent,
# stopped or not set up for smart cards, pam_sss returns PAM_AUTHINFO_UNAVAIL
# and the service is refused. The password and fingerprint services are GDM's.
_tuna_gdm_smartcard_install() {
	local test_root="${TUNAOS_GDM_SMARTCARD_ROOT:-}"
	local policy module

	policy="$(
		cat <<'PAM'
#%PAM-1.0
# TunaOS (tunaOS#6149): smart-card login through sssd.
auth       requisite                   pam_nologin.so
auth       requisite                   pam_faillock.so      preauth
auth       required                    pam_sss.so           require_cert_auth
auth       required                    pam_shells.so
auth       optional                    pam_permit.so
auth       required                    pam_env.so
auth       [success=ok default=1]      pam_gdm.so
-auth      optional                    pam_gnome_keyring.so

account    include                     system-local-login

password   required                    pam_deny.so

session    include                     system-local-login
-session   optional                    pam_gnome_keyring.so auto_start
PAM
	)"

	# Every module the service names must be in the image.
	while read -r module; do
		[[ -f "${test_root}/usr/lib/security/${module}" ]] || {
			echo "gdm-smartcard names a PAM module the image does not have: ${module}" >&2
			return 1
		}
	done < <(grep -v '^#' <<<"$policy" | grep -o 'pam_[a-z0-9_]*\.so' | sort -u)

	install -Dm0644 /dev/stdin "${test_root}/etc/pam.d/gdm-smartcard" <<<"$policy"
}

_tuna_gdm_smartcard_install
