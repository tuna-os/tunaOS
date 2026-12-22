# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Pantheon GSettings defaults, portal configuration and AccountsService
# extension for guppy:pantheon (tuna-os/tunaos#5436).

EAPI=8
inherit gnome2-utils meson

DESCRIPTION="Default settings of the Pantheon desktop"
HOMEPAGE="https://github.com/elementary/${PN}"
SRC_URI="https://github.com/elementary/${PN}/archive/${PV}.tar.gz -> ${P}.tar.gz"

LICENSE="GPL-3"
SLOT="0"
KEYWORDS="~amd64"

DEPEND="
	sys-apps/accountsservice
	sys-apps/dbus
	sys-auth/polkit
"
RDEPEND="${DEPEND}"
BDEPEND="virtual/pkgconfig"

src_prepare() {
	default
	# Only Ubuntu's gnome-settings-daemon has the media-keys terminal key.
	sed -i '/^terminal=/d' overrides/default-settings.gschema.override.in || die
}

src_configure() {
	local emesonargs=(
		-Dapparmor-profiles=false
		-Dappcenter-flatpak=false
		-Dgeoclue=false
	)
	meson_src_configure
}

src_install() {
	meson_src_install
	# elementary OS host policy (sudoers, netplan, NetworkManager, skel, GTK for
	# every desktop), a dialog for a missing program, and a CUPS test page.
	rm -r "${ED}"/etc "${ED}"/usr/share/{applications,cups} || die
}

pkg_postinst() {
	gnome2_schemas_update
}

pkg_postrm() {
	gnome2_schemas_update
}
