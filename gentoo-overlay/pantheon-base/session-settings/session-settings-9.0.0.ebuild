# Copyright 2026 TunaOS Authors
# Distributed under the terms of the GNU General Public License v2

# Pantheon session files for guppy:pantheon (tuna-os/tunaos#5436). 9.0.0 is the
# only release that fits the rest of the overlay. 8.1.0 reads autostart files
# that gnome-settings-daemon 49 removed. 9.1.0 requires
# io.elementary.gala.service, but gala 8.6.2 installs io.elementary.gala.target.

EAPI=8
inherit meson systemd

DESCRIPTION="Session files of the Pantheon desktop"
HOMEPAGE="https://github.com/elementary/${PN}"
SRC_URI="https://github.com/elementary/${PN}/archive/${PV}.tar.gz -> ${P}.tar.gz"

LICENSE="GPL-2"
SLOT="0"
KEYWORDS="~amd64"
IUSE="systemd"

DEPEND="
	>=gnome-base/gnome-settings-daemon-49
	systemd? ( sys-apps/systemd )
"
RDEPEND="
	${DEPEND}
	gnome-base/gnome-session[systemd?]
	pantheon-base/applications-menu
	pantheon-base/default-settings
	pantheon-base/dock
	pantheon-base/notifications
	pantheon-base/settings-daemon[systemd?]
	pantheon-extra/pantheon-agent-polkit
	x11-misc/wingpanel
	x11-wm/gala[systemd?]
"
BDEPEND="
	sys-devel/gettext
	virtual/pkgconfig
"

src_configure() {
	local emesonargs=(
		-Dsystemd=$(usex systemd true false)
		-Dsystemduserunitdir="$(systemd_get_userunitdir)"
		-Dx11=false
	)
	meson_src_configure
}
