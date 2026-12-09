# KDE Plasma 6 flavor: counterpart of tunaOS manifests/desktops/kde.yaml.
{ pkgs, ... }:
{
  services.displayManager.sddm = {
    enable = true;
    wayland.enable = true;
  };
  services.desktopManager.plasma6.enable = true;
  services.displayManager.defaultSession = "plasma";

  environment.systemPackages = with pkgs.kdePackages; [
    discover
    kate
    konsole
    partitionmanager
  ];
}
