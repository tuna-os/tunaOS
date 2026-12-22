# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Pantheon terminal for guppy:pantheon (tuna-os/tunaos#5436).

EAPI=8
inherit gnome2-utils meson vala xdg

DESCRIPTION="Terminal of the Pantheon desktop"
HOMEPAGE="https://github.com/elementary/${PN}"
SRC_URI="https://github.com/elementary/${PN}/archive/${PV}.tar.gz -> ${P}.tar.gz"

LICENSE="LGPL-3"
SLOT="0"
KEYWORDS="~amd64"

DEPEND="
	>=dev-libs/glib-2.50:2
	>=dev-libs/granite-7.7.0:7
	dev-libs/libgee:0.8[introspection]
	>=dev-libs/libpcre2-10.4:=
	>=gui-libs/gtk-4.1:4
	>=gui-libs/libadwaita-1.5:1[vala]
	>=gui-libs/vte-0.76:2.91-gtk4[vala]
	x11-libs/pango
"
RDEPEND="
	${DEPEND}
	gnome-base/gsettings-desktop-schemas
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

pkg_postinst() {
	xdg_pkg_postinst
	gnome2_schemas_update
}

pkg_postrm() {
	xdg_pkg_postrm
	gnome2_schemas_update
}
