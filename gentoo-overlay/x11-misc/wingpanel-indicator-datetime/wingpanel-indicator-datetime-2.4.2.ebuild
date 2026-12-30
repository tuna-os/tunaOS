# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Pantheon date and time indicator for guppy:pantheon (tuna-os/tunaos#5436).
EAPI=8
inherit gnome2-utils meson vala

DESCRIPTION="Date and time indicator for Wingpanel"
HOMEPAGE="https://github.com/elementary/wingpanel-indicator-datetime"
SRC_URI="https://github.com/elementary/${PN}/archive/${PV}.tar.gz -> ${P}.tar.gz"
S="${WORKDIR}/panel-datetime-${PV}"

LICENSE="GPL-3"
SLOT="0"
KEYWORDS="~amd64"

DEPEND="
	>=dev-libs/glib-2.32:2
	dev-libs/libical[vala]
	<dev-libs/granite-7:0
	gnome-extra/evolution-data-server[vala]
	gui-libs/libhandy:1[vala]
	x11-libs/gtk+:3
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

pkg_postinst() {
	gnome2_schemas_update
}

pkg_postrm() {
	gnome2_schemas_update
}
