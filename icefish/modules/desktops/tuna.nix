# Tuna flavor: counterpart of tunaOS [desktops.tuna] in tunaos.toml, the Tuna
# Desktop session (pkgs/tuna-desktop.nix) behind GDM.
#
# As on the other bases, Tuna runs on the GNOME platform: GDM (its greeter is
# GNOME Shell), gnome-session's and gnome-settings-daemon's user units, which
# tuna-session.target pulls in, the GNOME portals, keyring, IBus and Orca.
# gnome.nix brings that set; this module adds Tuna and makes it the only
# session, as tuna-hide-other-sessions and tuna-gdm-default-session do on the
# other bases.
#
# The wallpaper and the accent come from tunaos.toml through icefish-base.nix
# (GNOME's GSettings overrides, which the Tuna shell reads as GNOME Shell
# does).
{
  lib,
  options,
  pkgs,
  ...
}:
let
  tuna-desktop = pkgs.callPackage ../../pkgs/tuna-desktop.nix { };
in
{
  imports = [ ./gnome.nix ];

  # The one session: GNOME's entries are not offered.
  services.displayManager.sessionPackages = lib.mkForce [ tuna-desktop ];
  services.displayManager.defaultSession = "tuna";

  # NixOS's GNOME module brings the rest of [desktops.tuna] (GDM, GNOME Shell
  # for the greeter, IBus, Orca, the portals, the keyring).
  environment.systemPackages = with pkgs; [
    tuna-desktop
    ptyxis
  ];
  # tuna-session.target (user unit).
  systemd.packages = [ tuna-desktop ];

  # The lock screen authenticates with the user's password through the
  # tuna-lock service (upstream share/pam.d/tuna-lock includes login).
  security.pam.services.tuna-lock = { };

  # The shell's Lockdown portal backend, and the session's portal preferences
  # (tuna-portals.conf: GNOME's portals, Lockdown from Tuna). The GNOME module
  # sets configPackages with mkDefault, which this definition would drop, so
  # gnome-session (gnome-portals.conf) is named again.
  xdg.portal.extraPortals = [ tuna-desktop ];
  xdg.portal.configPackages = [
    tuna-desktop
    pkgs.gnome-session
  ];

  # The shell is the location agent of the session (upstream
  # tuna-geoclue-agent-policy adds it to GeoClue's agent list). A definition
  # replaces the option's default list, so keep that list.
  services.geoclue2.whitelistedAgents = options.services.geoclue2.whitelistedAgents.default ++ [
    "tuna-shell"
  ];
}
