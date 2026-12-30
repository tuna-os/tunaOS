# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Quick settings indicator for guppy:pantheon (tuna-os/tunaos#5436).
EAPI=8
inherit gnome2-utils meson vala

DESCRIPTION="Quick settings indicator for Wingpanel"
HOMEPAGE="https://github.com/elementary/quick-settings"
SRC_URI="https://github.com/elementary/quick-settings/archive/${PV}.tar.gz -> ${P}.tar.gz"
S="${WORKDIR}/quick-settings-${PV}"

LICENSE="GPL-3"
SLOT="0"
KEYWORDS="~amd64"

DEPEND="
	<dev-libs/granite-7:0
	dev-libs/libportal[vala]
	dev-libs/wayland
	gui-libs/libhandy:1[vala]
	sys-apps/accountsservice[vala]
	x11-libs/gtk+:3[wayland]
	x11-misc/wingpanel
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
	eapply "${FILESDIR}/drop-packagekit-dependency.patch"
	vala_setup
}

pkg_postinst() {
	gnome2_schemas_update
}

pkg_postrm() {
	gnome2_schemas_update
}
