# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Pantheon Ayatana compatibility indicator for guppy:pantheon (tuna-os/tunaos#5436).
# Known not to build (not fixed here): release 2.0.3 is written for the
# Wingpanel 2.0 API (wingpanel-2.0.pc) and Canonical's libindicator, which
# ::gentoo lacks. Upstream archived the project, so this needs a port.
EAPI=8
inherit cmake vala

DESCRIPTION="Ayatana compatibility indicator for Wingpanel"
HOMEPAGE="https://github.com/elementary/wingpanel-indicator-ayatana"
SRC_URI="https://github.com/elementary/${PN}/archive/${PV}.tar.gz -> ${P}.tar.gz"
S="${WORKDIR}/${P}"

LICENSE="LGPL-2.1"
SLOT="0"
KEYWORDS="~amd64"

DEPEND="
	<dev-libs/granite-7:0
	dev-libs/libayatana-indicator:3
	x11-libs/gtk+:3
	x11-misc/wingpanel
"
RDEPEND="${DEPEND}"
BDEPEND="
	$(vala_depend)
	virtual/pkgconfig
"

src_prepare() {
	default
	vala_setup
}
