# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Pantheon Ayatana compatibility indicator for guppy:pantheon (tuna-os/tunaos#5436).
# Upstream archived the project, so files/wingpanel-8.patch ports release 2.0.3
# to Wingpanel 8 and libayatana-indicator. At run time it only shows indicators
# when ayatana-indicator-application's libapplication.so is installed, and
# ::gentoo does not have that package.
EAPI=8
inherit meson vala

DESCRIPTION="Ayatana compatibility indicator for Wingpanel"
HOMEPAGE="https://github.com/elementary/wingpanel-indicator-ayatana"
SRC_URI="https://github.com/elementary/${PN}/archive/${PV}.tar.gz -> ${P}.tar.gz"
S="${WORKDIR}/${P}"

LICENSE="LGPL-2.1"
SLOT="0"
KEYWORDS="~amd64"

DEPEND="
	dev-libs/glib:2
	dev-libs/libayatana-indicator:3
	dev-libs/libgee:0.8[introspection]
	x11-libs/gtk+:3
	x11-misc/wingpanel
"
RDEPEND="${DEPEND}"
BDEPEND="
	$(vala_depend)
	virtual/pkgconfig
"

PATCHES=(
	"${FILESDIR}/wingpanel-8.patch"
)

src_prepare() {
	default
	vala_setup
}
