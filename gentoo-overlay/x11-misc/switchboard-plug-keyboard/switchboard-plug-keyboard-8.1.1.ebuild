# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Keyboard, layout and shortcut settings plug of Switchboard for guppy:pantheon (tuna-os/tunaos#5436).
# Held on the 8 series with gala 8.6.2 and switchboard 8.0.3; 9.1.0 is not used yet.
# The release installs input method engines with Ubuntu tools (aptdaemon), and
# its on-screen keyboard settings button needs onboard; neither can work here.

EAPI=8
inherit gnome2-utils meson vala

DESCRIPTION="Keyboard, layout and shortcut settings of the Pantheon desktop"
HOMEPAGE="https://github.com/elementary/settings-keyboard"
SRC_URI="https://github.com/elementary/settings-keyboard/archive/${PV}.tar.gz -> ${P}.tar.gz"
S="${WORKDIR}/settings-keyboard-${PV}"

LICENSE="GPL-3+"
SLOT="0"
KEYWORDS="~amd64"

DEPEND="
	app-i18n/ibus[vala]
	dev-libs/glib:2
	dev-libs/granite:7
	dev-libs/libgee:0.8
	dev-libs/libxml2
	gui-libs/gtk:4
	gui-libs/libadwaita:1[vala]
	x11-misc/switchboard
	x11-misc/xkeyboard-config
"
RDEPEND="
	${DEPEND}
	gnome-base/gnome-settings-daemon
	gnome-base/libgnomekbd
	gnome-base/gsettings-desktop-schemas
	pantheon-base/settings-daemon
	x11-wm/gala
"
BDEPEND="
	$(vala_depend)
	sys-devel/gettext
	virtual/pkgconfig
"

src_prepare() {
	default
	vala_setup
}

pkg_postinst() {
	gnome2_schemas_update
}

pkg_postrm() {
	gnome2_schemas_update
}
