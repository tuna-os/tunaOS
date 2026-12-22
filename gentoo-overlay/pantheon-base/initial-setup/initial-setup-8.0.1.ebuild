# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Pantheon first-boot account creation for guppy:pantheon (tuna-os/tunaos#5436).
# The greeter starts it when the disk has no account.

EAPI=8
inherit meson vala xdg

DESCRIPTION="Creates the first user of the Pantheon desktop"
HOMEPAGE="https://github.com/elementary/${PN}"
SRC_URI="https://github.com/elementary/${PN}/archive/${PV}.tar.gz -> ${P}.tar.gz"

LICENSE="GPL-3"
SLOT="0"
KEYWORDS="~amd64"

DEPEND="
	app-text/iso-codes
	>=dev-libs/glib-2.74:2
	>=dev-libs/granite-7.4.0:7
	dev-libs/json-glib
	dev-libs/libgee:0.8[introspection]
	dev-libs/libpwquality
	>=gui-libs/gtk-4.14:4[wayland,X]
	>=gui-libs/libadwaita-1.4.0:1[vala]
	pantheon-base/pantheon-wayland
	sys-apps/accountsservice
	sys-auth/polkit
	x11-libs/libX11
	x11-libs/libxkbcommon
"
RDEPEND="
	${DEPEND}
	gnome-base/gnome-settings-daemon
	gnome-base/gsettings-desktop-schemas
"
BDEPEND="
	dev-util/desktop-file-utils
	$(vala_depend)
	sys-devel/gettext
	virtual/pkgconfig
"

src_prepare() {
	default
	vala_setup
}
