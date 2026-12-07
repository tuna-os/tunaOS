# GNOME flavor: the NixOS counterpart of tunaOS manifests/desktops/gnome.yaml.
{ pkgs, ... }:
{
  services.displayManager.gdm.enable = true;
  services.desktopManager.gnome.enable = true;
  services.gnome.gnome-keyring.enable = true;
  xdg.portal.enable = true;

  environment.systemPackages = with pkgs; [
    gnome-disk-utility
    gnome-system-monitor
    nautilus
  ];
}
