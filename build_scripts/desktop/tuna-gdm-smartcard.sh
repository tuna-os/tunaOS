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
#
# GDM starts this service with no username when a card is inserted, so
# allow_missing_name has pam_sss take the name from the certificate. pam_sss is
# first because pam_nologin.so and pam_faillock.so ask for a name that is not
# set yet; GDM's Arch file has them first. It is requisite so that a refused
# card does not reach them and prompt. For the policy review: an account that
# faillock has locked gets the PIN prompt before it is refused.
#
# The hook also makes the card readable and keeps sssd usable after an upgrade:
# it enables pcscd.socket, which Arch leaves off, and declares /var/lib/sss,
# which bootc fills from the image at first install only.
_tuna_gdm_smartcard_install() {
	local test_root="${TUNAOS_GDM_SMARTCARD_ROOT:-}"
	local policy module gid sssd_id

	policy="$(
		cat <<'PAM'
#%PAM-1.0
# TunaOS (tunaOS#6149): smart-card login through sssd.
auth       requisite                   pam_sss.so           require_cert_auth allow_missing_name
auth       requisite                   pam_nologin.so
auth       requisite                   pam_faillock.so      preauth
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

	# The package's files must belong to the pinned gid (tuna-sssd.sysusers).
	sssd_id="$(awk '$2 == "sssd" { print $3 }' "$(dirname "${BASH_SOURCE[0]}")/tuna-sssd.sysusers")"
	gid="$(awk -F: '$1 == "sssd" { print $3 }' "${test_root}/etc/group")"
	[[ "$gid" == "$sssd_id" ]] || {
		echo "the sssd group has gid '${gid}', not the pinned ${sssd_id}: sssd was installed before its sysusers file" >&2
		return 1
	}

	install -Dm0644 /dev/stdin "${test_root}/etc/pam.d/gdm-smartcard" <<<"$policy"

	# The directories and modes of the sssd package, owned as sssd-perms.conf
	# makes them. That file only adjusts directories that already exist.
	install -Dm0644 /dev/stdin "${test_root}/usr/lib/tmpfiles.d/tunaos-sssd.conf" <<'TMPFILES'
# TunaOS (tunaOS#6149): sssd's state directories, for upgraded systems.
d /var/lib/sss 0775 sssd sssd -
d /var/lib/sss/db 0770 sssd sssd -
d /var/lib/sss/deskprofile 0771 sssd sssd -
d /var/lib/sss/gpo_cache 0770 sssd sssd -
d /var/lib/sss/keytabs 0770 sssd sssd -
d /var/lib/sss/mc 0775 sssd sssd -
d /var/lib/sss/pipes 0775 sssd sssd -
d /var/lib/sss/pipes/private 0770 sssd sssd -
d /var/lib/sss/pubconf 0775 sssd sssd -
d /var/lib/sss/pubconf/krb5.include.d 0775 sssd sssd -
d /var/lib/sss/secrets 0770 sssd sssd -
TMPFILES

	systemctl enable pcscd.socket
}

_tuna_gdm_smartcard_install
