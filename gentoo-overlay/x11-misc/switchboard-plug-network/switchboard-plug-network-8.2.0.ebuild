# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Network settings plug of Switchboard for guppy:pantheon (tuna-os/tunaos#5436).
# libnm.vapi comes from networkmanager[vala]; the release ships the libnma one.

EAPI=8
inherit meson vala

DESCRIPTION="Network settings of the Pantheon desktop"
HOMEPAGE="https://github.com/elementary/settings-network"
SRC_URI="https://github.com/elementary/settings-network/archive/${PV}.tar.gz -> ${P}.tar.gz"
S="${WORKDIR}/settings-network-${PV}"

LICENSE="LGPL-2.1+"
SLOT="0"
KEYWORDS="~amd64"

DEPEND="
	dev-libs/glib:2
	>=dev-libs/granite-7.4.0:7
	dev-libs/libgee:0.8
	gui-libs/gtk:4
	>=gui-libs/libadwaita-1.4:1[vala]
	net-libs/libnma[introspection]
	net-misc/networkmanager[vala]
	x11-misc/switchboard
"
RDEPEND="
	${DEPEND}
	gnome-base/gsettings-desktop-schemas
	gnome-extra/nm-applet
"
BDEPEND="
	dev-libs/gobject-introspection
	$(vala_depend)
	sys-devel/gettext
	virtual/pkgconfig
"

src_prepare() {
	default
	vala_setup
}
