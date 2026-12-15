# shellcheck shell=sh
# Use rpak as the default interactive Flatpak CLI while leaving
# /usr/bin/flatpak intact for GUI stores, systemd units, and rpak itself.
# rpak resolves flatpak on PATH via exec.LookPath, so aliasing flatpak=rpak
# does not recurse.
case $- in
*i*)
	if command -v rpak >/dev/null 2>&1; then
		alias flatpak='rpak'
	fi
	;;
esac
