# GNOME flavor: the NixOS counterpart of tunaOS manifests/desktops/gnome.yaml.
{
  config,
  lib,
  pkgs,
  ...
}:
{
  services.displayManager.gdm.enable = true;
  services.desktopManager.gnome.enable = true;
  services.gnome.gnome-keyring.enable = true;
  xdg.portal.enable = true;

  # nixpkgs' gdm puts the NixOS snowflake on the login screen with a schema
  # override. A database of the gdm profile beats it (#6053).
  programs.dconf.profiles.gdm.databases = lib.mkBefore [
    { settings."org/gnome/login-screen".logo = "${config.icefish.brand.assets.logo}"; }
  ];

  environment.systemPackages = with pkgs; [
    gnome-disk-utility
    gnome-system-monitor
    nautilus
  ];
}
