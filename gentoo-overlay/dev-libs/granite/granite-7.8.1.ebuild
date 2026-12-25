# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Pantheon library for guppy:pantheon (tuna-os/tunaos#5436, sub-issue of
# #4731). ::gentoo has no Pantheon packages. Compiles the upstream elementary
# release tarball; its hashes are pinned in the Manifest. The dependency list
# follows the pimvullers/elementary overlay as a reference only; that overlay
# is not a source.

EAPI=8
inherit meson vala

DESCRIPTION="elementary OS library that extends GTK 4"
HOMEPAGE="https://github.com/elementary/granite"
SRC_URI="https://github.com/elementary/${PN}/archive/${PV}.tar.gz -> ${P}.tar.gz"

LICENSE="LGPL-3+"
SLOT="7"
KEYWORDS="~amd64"
IUSE="demo"

DEPEND="
	>=dev-libs/glib-2.50:2
	dev-libs/libgee:0.8[introspection]
	gui-libs/gtk:4[introspection]
	demo? ( media-libs/libshumate:1.0 )
"
RDEPEND="${DEPEND}"
BDEPEND="
	$(vala_depend)
	dev-libs/gobject-introspection
	sys-devel/gettext
	dev-lang/sassc
	virtual/pkgconfig
"

src_prepare() {
	default
	vala_setup
}

src_configure() {
	local emesonargs=(
		-Ddemo=$(usex demo true false)
		-Ddocumentation=false
	)
	meson_src_configure
}
