# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Pantheon login screen for LightDM on guppy:pantheon (tuna-os/tunaos#5436).
# Release 8.1.2 has its own compositor, which supports mutter 45 to 49, and
# ::gentoo has 48 and 50. The patches are upstream commits made after 8.1.2:
#   hex-colors       8a82cb83, without it the compositor segfaults at start
#   mutter-50        5678e1c8, libmutter-18
#   wayland-session  b7d4eab6, mutter 49 and later cannot run in an X session

EAPI=8
inherit gnome2-utils meson vala xdg

DESCRIPTION="Pantheon login screen for LightDM"
HOMEPAGE="https://github.com/elementary/${PN}"
SRC_URI="https://github.com/elementary/${PN}/archive/${PV}.tar.gz -> ${P}.tar.gz"

LICENSE="GPL-3"
SLOT="0"
KEYWORDS="~amd64"

PATCHES=(
	"${FILESDIR}/hex-colors.patch"
	"${FILESDIR}/mutter-50.patch"
	"${FILESDIR}/wayland-session.patch"
)

DEPEND="
	dev-libs/glib:2
	<dev-libs/granite-7:0
	dev-libs/libgee:0.8[introspection]
	dev-libs/wayland
	gnome-base/gnome-desktop:3=
	>=gui-libs/libhandy-1.1.90:1[vala]
	media-libs/graphene
	media-libs/libglvnd
	x11-libs/cairo
	x11-libs/gdk-pixbuf:2
	x11-libs/gtk+:3[wayland,X]
	x11-libs/libX11
	>=x11-misc/lightdm-1.30.0[vala]
	>=x11-wm/mutter-46:=[introspection]
	<x11-wm/mutter-51
"
# Initial Setup creates the first account; its polkit rule names the lightdm
# user, and ::gentoo runs the greeter as root without USE=non-root.
RDEPEND="
	${DEPEND}
	gnome-base/gnome-settings-daemon
	gnome-base/gsettings-desktop-schemas
	pantheon-base/initial-setup
	pantheon-base/notifications
	pantheon-base/settings-daemon
	x11-misc/lightdm[non-root]
	x11-misc/wingpanel
	x11-wm/gala
"
BDEPEND="
	dev-util/desktop-file-utils
	dev-util/wayland-scanner
	$(vala_depend)
	sys-devel/gettext
	virtual/pkgconfig
"

src_prepare() {
	default
	vala_setup
}

pkg_postinst() {
	xdg_pkg_postinst
	gnome2_schemas_update
}

pkg_postrm() {
	xdg_pkg_postrm
	gnome2_schemas_update
}
