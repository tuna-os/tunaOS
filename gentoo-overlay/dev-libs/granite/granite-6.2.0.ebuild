# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# GTK 3 Pantheon library for guppy:pantheon (tuna-os/tunaos#5436, sub-issue of
# #4731). gala's GTK 3 daemon and wingpanel link granite 6 (pkg-config name
# "granite"); granite 7 (GTK 4) is SLOT 7. Compiles the upstream elementary
# release tarball; its hashes are pinned in the Manifest.

EAPI=8
inherit meson vala

DESCRIPTION="elementary OS library that extends GTK 3"
HOMEPAGE="https://github.com/elementary/granite"
SRC_URI="https://github.com/elementary/${PN}/archive/${PV}.tar.gz -> ${P}.tar.gz"

LICENSE="LGPL-3+"
SLOT="0"
KEYWORDS="~amd64"

DEPEND="
	>=dev-libs/glib-2.50:2
	dev-libs/libgee:0.8[introspection]
	>=x11-libs/gtk+-3.22:3[introspection]
"
RDEPEND="${DEPEND}"
BDEPEND="
	$(vala_depend)
	dev-libs/gobject-introspection
	sys-devel/gettext
	virtual/pkgconfig
"

src_prepare() {
	default
	vala_setup
}

src_configure() {
	local emesonargs=(
		-Ddocumentation=false
		-Dintrospection=true
	)
	meson_src_configure
}
