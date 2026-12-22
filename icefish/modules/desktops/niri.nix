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

  # Trash, removable disks and network shares in the file manager.
  services.gvfs.enable = true;

  environment.systemPackages = with pkgs; [
    # The file manager of the other niri images (manifests/desktops/niri.yaml).
    nautilus
    alacritty
    fuzzel
    waybar
    mako
    swaylock
    xwayland-satellite
  ];
}
