# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Desktop, dock and appearance settings plug of Switchboard for guppy:pantheon (tuna-os/tunaos#5436).
# Held on the 8 series with gala 8.6.2 and switchboard 8.0.3; 9.0.0 is not used yet.
# The wallpaper view shows only thumbnails, which tumbler makes over D-Bus. Its
# gdk-pixbuf plugin covers JPEG with the desktop profile's USE=jpeg.

EAPI=8
inherit meson vala

DESCRIPTION="Desktop, dock and appearance settings of the Pantheon desktop"
HOMEPAGE="https://github.com/elementary/settings-desktop"
SRC_URI="https://github.com/elementary/settings-desktop/archive/${PV}.tar.gz -> ${P}.tar.gz"
S="${WORKDIR}/settings-desktop-${PV}"

LICENSE="GPL-3+"
SLOT="0"
KEYWORDS="~amd64"

DEPEND="
	dev-libs/glib:2
	>=dev-libs/granite-7.7.0:7
	dev-libs/libgee:0.8
	>=gui-libs/gtk-4.10:4
	gui-libs/libadwaita:1[vala]
	media-libs/gexiv2:0[vala]
	x11-misc/switchboard
"
RDEPEND="
	${DEPEND}
	gnome-base/gsettings-desktop-schemas
	pantheon-base/settings-daemon
	pantheon-base/dock
	x11-misc/wingpanel
	x11-wm/gala
	xfce-base/tumbler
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
