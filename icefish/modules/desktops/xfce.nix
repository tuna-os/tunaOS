# XFCE flavor: counterpart of tunaOS manifests/desktops/xfce.yaml. TunaOS ships
# XFCE as a Wayland session, so that is the default session here too.
{ config, pkgs, ... }:
let
  # xfdesktop keys the wallpaper on the monitor's connector name, so no config
  # file can set it for every monitor. A monitor with no key draws the default
  # that is compiled in: build it with the brand's wallpaper (#6053).
  xfdesktop = pkgs.xfdesktop.overrideAttrs (old: {
    configureFlags = (old.configureFlags or [ ]) ++ [
      "--with-default-backdrop-filename=${config.icefish.wallpaper}"
    ];
  });
in
{
  services.xserver.enable = true;
  services.xserver.desktopManager.xfce = {
    enable = true;
    enableWaylandSession = true;
  };
  services.displayManager.defaultSession = "xfce-wayland";
  services.xserver.displayManager.lightdm.enable = true;
  # NixOS's default background has the NixOS logo in it.
  services.xserver.displayManager.lightdm.background = config.icefish.wallpaper;

  environment.xfce.excludePackages = [ pkgs.xfdesktop ];
  environment.systemPackages = [
    pkgs.xfce4-terminal
    xfdesktop
  ];
}
