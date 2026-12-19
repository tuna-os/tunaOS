# niri flavor: counterpart of tunaOS manifests/desktops/niri.yaml. tunaOS runs
# niri behind greetd with a graphical greeter in cage; regreet is NixOS's
# packaged equivalent of that setup.
{ pkgs, ... }:
{
  programs.niri.enable = true;
  services.greetd.enable = true;
  services.displayManager.regreet.enable = true;

  # waybar draws its module icons (battery, network, cpu, memory, power,
  # workspaces) as Font Awesome / Nerd Font glyphs. Without a font that has
  # them every icon renders as a box with a hex code (#5373).
  fonts.packages = with pkgs; [
    font-awesome
    nerd-fonts.symbols-only
    noto-fonts
  ];

  environment.systemPackages = with pkgs; [
    alacritty
    fuzzel
    waybar
    mako
    swaylock
    xwayland-satellite
  ];
}
