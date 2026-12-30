# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Pantheon Wayland integration library for guppy:pantheon (tuna-os/tunaos#5436,
# sub-issue of #4731). Compiles the upstream elementary release tarball; its
# hashes are pinned in the Manifest.

EAPI=8
inherit meson vala

DESCRIPTION="Wayland integration library for the Pantheon desktop"
HOMEPAGE="https://github.com/elementary/pantheon-wayland"
SRC_URI="https://github.com/elementary/${PN}/archive/refs/tags/${PV}.tar.gz -> ${P}.tar.gz"

LICENSE="LGPL-3"
SLOT="0"
KEYWORDS="~amd64"

DEPEND="
	dev-libs/glib:2
	dev-libs/wayland
	gui-libs/gtk:4[wayland]
"
RDEPEND="${DEPEND}"
BDEPEND="
	$(vala_depend)
	dev-libs/gobject-introspection
	dev-util/wayland-scanner
"

src_prepare() {
	default
	vala_setup
}
