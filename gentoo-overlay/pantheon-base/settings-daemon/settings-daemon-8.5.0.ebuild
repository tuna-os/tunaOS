# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Pantheon settings daemon for guppy:pantheon (tuna-os/tunaos#5436). Release
# 8.5.0 goes with the elementary OS 8 shell (gala 8.6.2) and has the
# application-shortcuts key that binds Super+T.

EAPI=8
inherit gnome2-utils meson systemd vala

DESCRIPTION="Settings daemon of the Pantheon desktop"
HOMEPAGE="https://github.com/elementary/${PN}"
SRC_URI="https://github.com/elementary/${PN}/archive/${PV}.tar.gz -> ${P}.tar.gz"

LICENSE="GPL-3"
SLOT="0"
KEYWORDS="~amd64"
IUSE="systemd"

# ::gentoo has no PackageKit.
PATCHES=( "${FILESDIR}/drop-packagekit.patch" )

DEPEND="
	app-misc/geoclue:2.0[vala]
	>=dev-libs/glib-2.32:2
	>=dev-libs/granite-5.3.0:0
	media-libs/gexiv2:0[vala]
	sys-apps/accountsservice
	sys-apps/dbus
	sys-apps/fwupd[introspection]
	x11-libs/gdk-pixbuf:2
	x11-libs/gtk+:3
	systemd? ( sys-apps/systemd )
"
RDEPEND="${DEPEND}"
BDEPEND="
	$(vala_depend)
	sys-devel/gettext
	virtual/pkgconfig
"

src_prepare() {
	default
	vala_setup
}

src_configure() {
	local emesonargs=(
		-Dubuntu_drivers=false
		-Dsystemdsystemunitdir=$(usex systemd "$(systemd_get_systemunitdir)" no)
		-Dsystemduserunitdir=$(usex systemd "$(systemd_get_userunitdir)" no)
	)
	meson_src_configure
}

pkg_postinst() {
	gnome2_schemas_update
}

pkg_postrm() {
	gnome2_schemas_update
}
