# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Language and region settings plug of Switchboard for guppy:pantheon (tuna-os/tunaos#5436).
# The release installs languages with Ubuntu tools; that part cannot work here.

EAPI=8
inherit gnome2-utils meson vala

DESCRIPTION="Language and region settings of the Pantheon desktop"
HOMEPAGE="https://github.com/elementary/settings-locale"
SRC_URI="https://github.com/elementary/settings-locale/archive/${PV}.tar.gz -> ${P}.tar.gz"
S="${WORKDIR}/settings-locale-${PV}"

LICENSE="LGPL-3+"
SLOT="0"
KEYWORDS="~amd64"

DEPEND="
	app-i18n/ibus[vala]
	>=dev-libs/glib-2.74:2
	dev-libs/granite:7
	dev-libs/libgee:0.8
	gnome-base/gnome-desktop:4
	gui-libs/gtk:4
	>=gui-libs/libadwaita-1.4:1[vala]
	sys-apps/accountsservice
	sys-auth/polkit
	x11-misc/switchboard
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
	gnome2_schemas_update
}

pkg_postrm() {
	gnome2_schemas_update
}
