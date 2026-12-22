# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Pantheon applications menu, a Wingpanel indicator, for guppy:pantheon
# (tuna-os/tunaos#5436).

EAPI=8
inherit gnome2-utils meson vala

DESCRIPTION="Applications menu of the Pantheon desktop"
HOMEPAGE="https://github.com/elementary/${PN}"
SRC_URI="https://github.com/elementary/${PN}/archive/${PV}.tar.gz -> ${P}.tar.gz"

LICENSE="GPL-3"
SLOT="0"
KEYWORDS="~amd64"

DEPEND="
	dev-libs/glib:2
	>=dev-libs/granite-6.1.0:0
	dev-libs/json-glib
	dev-libs/libgee:0.8[introspection]
	gui-libs/libhandy:1[vala]
	x11-libs/gtk+:3
	x11-misc/switchboard
	x11-misc/wingpanel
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
	# ::gentoo has no zeitgeist.
	local emesonargs=( -Dwith-zeitgeist=false )
	meson_src_configure
}

pkg_postinst() {
	gnome2_schemas_update
}

pkg_postrm() {
	gnome2_schemas_update
}
