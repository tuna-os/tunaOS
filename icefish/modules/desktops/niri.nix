# niri flavor: counterpart of tunaOS manifests/desktops/niri.yaml. tunaOS runs
# niri behind greetd with a graphical greeter in cage; regreet is NixOS's
# packaged equivalent of that setup.
{ pkgs, ... }:
{
  programs.niri.enable = true;
  services.greetd.enable = true;
  services.displayManager.regreet.enable = true;

  environment.systemPackages = with pkgs; [
    alacritty
    fuzzel
    waybar
    mako
    swaylock
    xwayland-satellite
  ];
}
