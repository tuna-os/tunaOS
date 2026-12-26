# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Sound settings plug of Switchboard for guppy:pantheon (tuna-os/tunaos#5436).

EAPI=8
inherit gnome2-utils meson vala

DESCRIPTION="Sound settings of the Pantheon desktop"
HOMEPAGE="https://github.com/elementary/settings-sound"
SRC_URI="https://github.com/elementary/settings-sound/archive/${PV}.tar.gz -> ${P}.tar.gz"
S="${WORKDIR}/settings-sound-${PV}"

LICENSE="LGPL-3+"
SLOT="0"
KEYWORDS="~amd64"

DEPEND="
	dev-libs/glib:2
	dev-libs/granite:7
	dev-libs/libgee:0.8
	gui-libs/gtk:4[X]
	gui-libs/libadwaita:1[vala]
	media-libs/libcanberra
	media-libs/libpulse[glib]
	x11-misc/switchboard
"
RDEPEND="
	${DEPEND}
	gnome-base/gnome-settings-daemon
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
