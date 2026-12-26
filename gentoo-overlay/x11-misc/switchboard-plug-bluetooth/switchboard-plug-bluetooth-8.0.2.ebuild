# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Bluetooth settings plug of Switchboard for guppy:pantheon (tuna-os/tunaos#5436).

EAPI=8
inherit meson vala

DESCRIPTION="Bluetooth settings of the Pantheon desktop"
HOMEPAGE="https://github.com/elementary/settings-bluetooth"
SRC_URI="https://github.com/elementary/settings-bluetooth/archive/${PV}.tar.gz -> ${P}.tar.gz"
S="${WORKDIR}/settings-bluetooth-${PV}"

LICENSE="GPL-3+"
SLOT="0"
KEYWORDS="~amd64"

DEPEND="
	dev-libs/glib:2
	>=dev-libs/granite-7.4.0:7
	dev-libs/libgee:0.8
	gui-libs/gtk:4
	>=gui-libs/libadwaita-1.4:1[vala]
	x11-misc/switchboard
"
RDEPEND="
	${DEPEND}
	net-wireless/bluez
	x11-misc/wingpanel-indicator-bluetooth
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
