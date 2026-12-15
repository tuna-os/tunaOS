# Use rpak as the default interactive Flatpak CLI while leaving
# /usr/bin/flatpak intact for GUI stores, systemd units, and rpak itself.
if status is-interactive; and command -sq rpak
    alias flatpak rpak
end
