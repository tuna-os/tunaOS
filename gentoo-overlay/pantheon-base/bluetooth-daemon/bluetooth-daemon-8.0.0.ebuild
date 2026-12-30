# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Pantheon Bluetooth daemon for guppy:pantheon (tuna-os/tunaos#5436). It ships
# the io.elementary.desktop.bluetooth schema.

EAPI=8
inherit gnome2-utils meson systemd vala xdg

DESCRIPTION="Bluetooth daemon of the Pantheon desktop"
HOMEPAGE="https://github.com/elementary/${PN}"
SRC_URI="https://github.com/elementary/${PN}/archive/${PV}.tar.gz -> ${P}.tar.gz"

LICENSE="GPL-3"
SLOT="0"
KEYWORDS="~amd64"
IUSE="systemd"

DEPEND="
	dev-libs/glib:2
	>=dev-libs/granite-7.7.0:7
	dev-libs/libgee:0.8[introspection]
	gui-libs/gtk:4
	systemd? ( sys-apps/systemd )
"
RDEPEND="
	${DEPEND}
	net-wireless/bluez[obex]
"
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
		-Dsystemduserunitdir=$(usex systemd "$(systemd_get_userunitdir)" no)
	)
	meson_src_configure
}

pkg_postinst() {
	xdg_pkg_postinst
	gnome2_schemas_update
}

pkg_postrm() {
	xdg_pkg_postrm
	gnome2_schemas_update
}
