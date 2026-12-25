# shellcheck shell=sh
# Route interactive `flatpak install|update|upgrade` through rpak (tunaOS#4115).
# Everything else stays stock flatpak: rpak's uninstall adds --delete-data on a
# terminal (rpak v0.5.2, internal/app/uninstall.go), and app-data deletion must
# stay opt-in. /usr/bin/flatpak is untouched, so GUI stores and systemd units
# never see this. rpak finds flatpak on PATH, not through this function.
case $- in
*i*)
	if command -v rpak >/dev/null 2>&1; then
		flatpak() {
			case "${1:-}" in
			install | update | upgrade) rpak "$@" ;;
			*) command flatpak "$@" ;;
			esac
		}
	fi
	;;
esac
