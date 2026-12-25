# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Pantheon window manager for guppy:pantheon (tuna-os/tunaos#5436, sub-issue of
# #4731). Compiles the upstream elementary release tarball; its hashes are
# pinned in the Manifest. Dependencies follow gala's meson.build (granite 6 for
# daemon-gtk3, granite 7 for daemon, mutter 46-50 via libmutter-14..18).

EAPI=8
inherit gnome2-utils meson vala

DESCRIPTION="Window manager of the Pantheon desktop"
HOMEPAGE="https://github.com/elementary/gala"
SRC_URI="https://github.com/elementary/${PN}/archive/${PV}.tar.gz -> ${P}.tar.gz"

LICENSE="GPL-3"
SLOT="0"
KEYWORDS="~amd64"
IUSE="systemd"

DEPEND="
	>=dev-libs/glib-2.78:2
	dev-libs/libgee:0.8[introspection]
	<dev-libs/granite-7:0
	>=dev-libs/granite-7.7.0:7
	dev-libs/json-glib
	dev-libs/wayland
	dev-db/sqlite:3
	app-accessibility/at-spi2-core:2
	app-i18n/ibus[vala]
	gnome-base/gnome-desktop:4
	>=x11-wm/mutter-46:=
	gui-libs/gtk:4[introspection]
	gui-libs/libhandy:1[vala]
	media-libs/mesa
	x11-libs/gdk-pixbuf:2
	x11-libs/gtk+:3
	x11-libs/libXext
	systemd? ( sys-apps/systemd )
"
RDEPEND="${DEPEND}"
BDEPEND="
	$(vala_depend)
	dev-util/wayland-scanner
	sys-devel/gettext
	virtual/pkgconfig
"

src_prepare() {
	default
	vala_setup
}

src_configure() {
	local emesonargs=(
		-Ddocumentation=false
		-Dtests=false
		-Dsystemd=$(usex systemd true false)
	)
	meson_src_configure
}

pkg_postinst() {
	gnome2_schemas_update
}

pkg_postrm() {
	gnome2_schemas_update
}
