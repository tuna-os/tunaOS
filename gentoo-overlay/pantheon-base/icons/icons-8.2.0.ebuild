# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Pantheon icon and cursor theme for guppy:pantheon (tuna-os/tunaos#5436).

EAPI=8
inherit meson xdg

DESCRIPTION="Icon and cursor theme of the Pantheon desktop"
HOMEPAGE="https://github.com/elementary/${PN}"
SRC_URI="https://github.com/elementary/${PN}/archive/${PV}.tar.gz -> ${P}.tar.gz"

LICENSE="GPL-3"
SLOT="0"
KEYWORDS="~amd64"

RDEPEND="x11-themes/adwaita-icon-theme"
BDEPEND="
	gnome-base/librsvg
	sys-devel/gettext
	x11-apps/xcursorgen
"

src_configure() {
	# The volume icons go into the root directory; the palettes are for GIMP 2
	# and Inkscape.
	local emesonargs=(
		-Dpalettes=false
		-Dvolume_icons=false
	)
	meson_src_configure
}
