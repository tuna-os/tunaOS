# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Pantheon top panel for guppy:pantheon (tuna-os/tunaos#5436, sub-issue of
# #4731). Compiles the upstream elementary release tarball; its hashes are
# pinned in the Manifest. Dependencies follow wingpanel's meson.build (granite
# 6, GTK 3, mutter). wingpanel-interface in 8.0.4 stops at mutter 48
# (libmutter-16), so configure fails against mutter 50.

EAPI=8
inherit gnome2-utils meson vala

DESCRIPTION="Top panel of the Pantheon desktop"
HOMEPAGE="https://github.com/elementary/wingpanel"
SRC_URI="https://github.com/elementary/${PN}/archive/${PV}.tar.gz -> ${P}.tar.gz"

LICENSE="GPL-3"
SLOT="0"
KEYWORDS="~amd64"

DEPEND="
	>=dev-libs/glib-2.32:2
	dev-libs/libgee:0.8[introspection]
	dev-libs/wayland
	<dev-libs/granite-7:0
	>=x11-wm/mutter-45:=
	>=x11-libs/gtk+-3.10:3[wayland,X]
	x11-libs/libX11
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
	local emesonargs=( -Dexample=false )
	meson_src_configure
}

pkg_postinst() {
	gnome2_schemas_update
}

pkg_postrm() {
	gnome2_schemas_update
}
