# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Pantheon top panel for guppy:pantheon (tuna-os/tunaos#5436, sub-issue of
# #4731). Compiles the upstream elementary release tarball; its hashes are
# pinned in the Manifest. Dependencies follow wingpanel's meson.build (granite
# 6, GTK 3, mutter 45-48 for wingpanel-interface in the release).
# guppy has mutter 50, so files/mutter-50.patch adds 49 and 50, and vapi/ comes
# from the upstream commit that added 50.

EAPI=8
inherit gnome2-utils meson vala

DESCRIPTION="Top panel of the Pantheon desktop"
HOMEPAGE="https://github.com/elementary/wingpanel"
VAPI_COMMIT="8bc5eeb8f97c436494f744211046992d83a5e0b4"
SRC_URI="https://github.com/elementary/${PN}/archive/${PV}.tar.gz -> ${P}.tar.gz"
SRC_URI+=" https://github.com/elementary/${PN}/archive/${VAPI_COMMIT}.tar.gz -> ${PN}-vapi-8bc5eeb8.tar.gz"

LICENSE="GPL-3"
SLOT="0"
KEYWORDS="~amd64"

DEPEND="
	>=dev-libs/glib-2.32:2
	dev-libs/libgee:0.8[introspection]
	dev-libs/wayland
	<dev-libs/granite-7:0
	>=x11-wm/mutter-45:=
	<x11-wm/mutter-51
	>=x11-libs/gtk+-3.10:3[wayland,X]
	x11-libs/libX11
	>=x11-wm/gala-8.3.0
"
RDEPEND="${DEPEND}"
BDEPEND="
	$(vala_depend)
	dev-util/wayland-scanner
	sys-devel/gettext
	virtual/pkgconfig
"

PATCHES=(
	"${FILESDIR}/mutter-50.patch"
)

src_prepare() {
	default
	rm -r "${S}/vapi" || die
	cp -a "${WORKDIR}/wingpanel-${VAPI_COMMIT}/vapi" "${S}/vapi" || die
	vala_setup
}

src_configure() {
	local emesonargs=( -Dexample=false )
	meson_src_configure
}

pkg_postinst() {
	gnome2_schemas_update
}

pkg_postrm() {
	gnome2_schemas_update
}
