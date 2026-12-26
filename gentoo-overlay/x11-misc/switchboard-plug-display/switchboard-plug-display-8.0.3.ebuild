# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Display settings plug of Switchboard for guppy:pantheon (tuna-os/tunaos#5436).
# Held on the 8 series with gala 8.6.2 and switchboard 8.0.3; 9.0.0 is not used yet.
# Rotation Lock stays hidden: it needs iio-sensor-proxy, not found in ::gentoo.

EAPI=8
inherit meson vala

DESCRIPTION="Display settings of the Pantheon desktop"
HOMEPAGE="https://github.com/elementary/settings-display"
SRC_URI="https://github.com/elementary/settings-display/archive/${PV}.tar.gz -> ${P}.tar.gz"
S="${WORKDIR}/settings-display-${PV}"

LICENSE="GPL-2+"
SLOT="0"
KEYWORDS="~amd64"

DEPEND="
	dev-libs/glib:2
	>=dev-libs/granite-7.7.0:7
	dev-libs/libgee:0.8
	gui-libs/gtk:4
	gui-libs/libadwaita:1[vala]
	x11-misc/switchboard
"
RDEPEND="
	${DEPEND}
	gnome-base/gnome-settings-daemon
	x11-wm/gala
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
