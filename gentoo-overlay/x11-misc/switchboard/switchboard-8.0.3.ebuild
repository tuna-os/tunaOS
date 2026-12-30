# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Pantheon settings host for guppy:pantheon (tuna-os/tunaos#5436, sub-issue of
# #4731). Compiles the upstream elementary release tarball; its hashes are
# pinned in the Manifest. Dependencies follow switchboard's meson.build
# (granite 7, GTK 4, libadwaita 1.4). Plugs are separate packages.

EAPI=8
inherit gnome2-utils meson vala xdg

DESCRIPTION="Settings host of the Pantheon desktop"
HOMEPAGE="https://github.com/elementary/settings"
# Upstream renamed elementary/switchboard to elementary/settings; the archive
# (checked with `tar tzf`) unpacks to settings-${PV}/.
SRC_URI="https://github.com/elementary/settings/archive/${PV}.tar.gz -> ${P}.tar.gz"
S="${WORKDIR}/settings-${PV}"

LICENSE="LGPL-2.1"
SLOT="0"
KEYWORDS="~amd64"

DEPEND="
	>=dev-libs/glib-2.32:2
	dev-libs/libgee:0.8[introspection]
	>=dev-libs/granite-7.0.0:7
	>=gui-libs/gtk-4.0:4
	>=gui-libs/libadwaita-1.4:1[vala]
"
RDEPEND="${DEPEND}"
BDEPEND="
	dev-lang/sassc
	$(vala_depend)
	sys-devel/gettext
	virtual/pkgconfig
"

src_prepare() {
	default
	vala_setup
}

src_configure() {
	local emesonargs=( -Dexample=false )
	meson_src_configure
}

pkg_postinst() {
	xdg_pkg_postinst
	gnome2_schemas_update
}

pkg_postrm() {
	xdg_pkg_postrm
	gnome2_schemas_update
}
