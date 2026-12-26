# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Power settings plug of Switchboard for guppy:pantheon (tuna-os/tunaos#5436).
# Held on the 8 series with gala 8.6.2 and switchboard 8.0.3; 9.0.0 is not used yet.

EAPI=8
inherit meson vala

DESCRIPTION="Power settings of the Pantheon desktop"
HOMEPAGE="https://github.com/elementary/settings-power"
SRC_URI="https://github.com/elementary/settings-power/archive/${PV}.tar.gz -> ${P}.tar.gz"
S="${WORKDIR}/settings-power-${PV}"

LICENSE="GPL-2+"
SLOT="0"
KEYWORDS="~amd64"

DEPEND="
	>=dev-libs/glib-2.74:2
	>=dev-libs/granite-7.7.0:7
	dev-libs/libgee:0.8
	gui-libs/gtk:4
	gui-libs/libadwaita:1[vala]
	sys-apps/dbus
	sys-auth/polkit
	x11-misc/switchboard
"
RDEPEND="
	${DEPEND}
	gnome-base/gnome-settings-daemon
	gnome-base/gsettings-desktop-schemas
	pantheon-base/settings-daemon
	sys-power/power-profiles-daemon
	sys-power/upower
	x11-misc/wingpanel-indicator-power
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
