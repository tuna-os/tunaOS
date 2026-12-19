# XFCE flavor: counterpart of tunaOS manifests/desktops/xfce.yaml. TunaOS ships
# XFCE as a Wayland session, so that is the default session here too.
{ pkgs, ... }:
{
  services.xserver.enable = true;
  services.xserver.desktopManager.xfce = {
    enable = true;
    enableWaylandSession = true;
  };
  services.displayManager.defaultSession = "xfce-wayland";
  services.xserver.displayManager.lightdm.enable = true;

  environment.systemPackages = with pkgs; [ xfce4-terminal ];
}
