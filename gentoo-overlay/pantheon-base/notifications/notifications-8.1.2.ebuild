# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Pantheon notification server for guppy:pantheon (tuna-os/tunaos#5436).
# Release 8.1.2 goes with the elementary OS 8 shell (gala 8.6.2).

EAPI=8
inherit gnome2-utils meson vala xdg

DESCRIPTION="Notification server of the Pantheon desktop"
HOMEPAGE="https://github.com/elementary/${PN}"
SRC_URI="https://github.com/elementary/${PN}/archive/${PV}.tar.gz -> ${P}.tar.gz"

LICENSE="GPL-3"
SLOT="0"
KEYWORDS="~amd64"

DEPEND="
	dev-libs/glib:2
	>=dev-libs/granite-7.7.0:7
	dev-libs/libgee:0.8[introspection]
	dev-libs/wayland
	gui-libs/gtk:4[wayland,X]
	gui-libs/libadwaita:1[vala]
	media-libs/libcanberra
"
RDEPEND="${DEPEND}"
BDEPEND="
	dev-util/wayland-scanner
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
