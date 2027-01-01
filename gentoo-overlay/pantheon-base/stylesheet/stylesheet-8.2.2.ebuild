# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Pantheon GTK 3 and GTK 4 theme for guppy:pantheon (tuna-os/tunaos#5436).

EAPI=8
inherit meson

DESCRIPTION="GTK theme of the Pantheon desktop"
HOMEPAGE="https://github.com/elementary/${PN}"
SRC_URI="https://github.com/elementary/${PN}/archive/${PV}.tar.gz -> ${P}.tar.gz"

LICENSE="GPL-3"
SLOT="0"
KEYWORDS="~amd64"

BDEPEND="
	dev-lang/sassc
	sys-devel/gettext
"
