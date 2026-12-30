# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Pantheon wallpapers for guppy:pantheon (tuna-os/tunaos#5436). Licenses per
# picture: debian/copyright on the upstream deb-packaging branch.

EAPI=8
inherit meson

DESCRIPTION="Wallpapers of the Pantheon desktop"
HOMEPAGE="https://github.com/elementary/${PN}"
SRC_URI="https://github.com/elementary/${PN}/archive/${PV}.tar.gz -> ${P}.tar.gz"

LICENSE="CC-BY-SA-4.0 CC0-1.0 Unsplash"
SLOT="0"
KEYWORDS="~amd64"

BDEPEND="sys-devel/gettext"

src_prepare() {
	default
	# The only picture under the Pexels license, which ::gentoo does not have.
	rm "backgrounds/Snow-Capped Mountain.jpg" || die
}
