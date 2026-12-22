# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Pantheon file manager and file chooser portal for guppy:pantheon
# (tuna-os/tunaos#5436).

EAPI=8
inherit gnome2-utils meson systemd vala xdg

DESCRIPTION="File manager of the Pantheon desktop"
HOMEPAGE="https://github.com/elementary/${PN}"
SRC_URI="https://github.com/elementary/${PN}/archive/${PV}.tar.gz -> ${P}.tar.gz"

LICENSE="GPL-3"
SLOT="0"
KEYWORDS="~amd64"
IUSE="systemd"

DEPEND="
	app-text/poppler:=[cairo]
	dev-db/sqlite:3
	>=dev-libs/glib-2.64.6:2
	<dev-libs/granite-7:0
	dev-libs/libgee:0.8[introspection]
	dev-libs/libgit2-glib
	dev-libs/libportal:=[gtk,vala,wayland,X]
	>=gui-libs/libhandy-0.83.0:1[vala]
	>=media-libs/libcanberra-0.30
	>=net-libs/libcloudproviders-0.3.0[vala]
	sys-auth/polkit
	x11-libs/cairo
	x11-libs/gdk-pixbuf:2
	>=x11-libs/gtk+-3.22.25:3[wayland,X]
	>=x11-libs/pango-1.1.2
	systemd? ( sys-apps/systemd )
"
RDEPEND="
	${DEPEND}
	gnome-base/gsettings-desktop-schemas
	gnome-base/gvfs
	sys-apps/xdg-desktop-portal
"
BDEPEND="
	dev-libs/libxml2
	$(vala_depend)
	sys-devel/gettext
	virtual/pkgconfig
"

src_prepare() {
	default
	vala_setup
}

src_configure() {
	# ::gentoo has no zeitgeist.
	local emesonargs=(
		-Dwith-zeitgeist=disabled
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
