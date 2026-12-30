# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Pantheon polkit agent for guppy:pantheon (tuna-os/tunaos#5436).
EAPI=8
inherit meson vala

DESCRIPTION="Polkit agent for the Pantheon desktop"
HOMEPAGE="https://github.com/elementary/pantheon-agent-polkit"
SRC_URI="https://github.com/elementary/${PN}/archive/${PV}.tar.gz -> ${P}.tar.gz"
S="${WORKDIR}/${P}"

LICENSE="LGPL-2.1"
SLOT="0"
KEYWORDS="~amd64"

DEPEND="
	app-crypt/gcr:4[vala]
	>=dev-libs/granite-7.7.0:7
	gui-libs/gtk:4
	gui-libs/libadwaita:1[vala]
	pantheon-base/pantheon-wayland
	sys-apps/systemd
	sys-auth/polkit
"
RDEPEND="${DEPEND}"
BDEPEND="
	dev-util/glib-utils
	$(vala_depend)
	sys-devel/gettext
	virtual/pkgconfig
"

src_prepare() {
	default
	vala_setup
}
