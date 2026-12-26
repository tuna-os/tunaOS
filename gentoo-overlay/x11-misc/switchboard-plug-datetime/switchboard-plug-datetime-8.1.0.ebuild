# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Date and time settings plug of Switchboard for guppy:pantheon (tuna-os/tunaos#5436).
# Held on the 8 series with gala 8.6.2 and switchboard 8.0.3; 9.0.0 is not used yet.

EAPI=8
inherit meson vala

DESCRIPTION="Date and time settings of the Pantheon desktop"
HOMEPAGE="https://github.com/elementary/settings-datetime"
SRC_URI="https://github.com/elementary/settings-datetime/archive/${PV}.tar.gz -> ${P}.tar.gz"
S="${WORKDIR}/settings-datetime-${PV}"

LICENSE="GPL-3+"
SLOT="0"
KEYWORDS="~amd64"

DEPEND="
	dev-libs/glib:2
	dev-libs/granite:7
	dev-libs/libgee:0.8
	dev-libs/libical[vala]
	gui-libs/gtk:4
	>=gui-libs/libadwaita-1.4:1[vala]
	x11-misc/switchboard
"
RDEPEND="
	${DEPEND}
	gnome-base/gsettings-desktop-schemas
	pantheon-base/settings-daemon
	x11-misc/wingpanel-indicator-datetime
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
