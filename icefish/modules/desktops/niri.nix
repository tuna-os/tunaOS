# niri flavor: counterpart of tunaOS manifests/desktops/niri.yaml. tunaOS runs
# niri behind greetd with a graphical greeter in cage; regreet is NixOS's
# packaged equivalent of that setup.
#
# The shell differs from the other niri images: they run DankMaterialShell,
# this one runs waybar, fuzzel and mako.
{ config, pkgs, ... }:
{
  programs.niri.enable = true;
  services.greetd.enable = true;
  services.displayManager.regreet = {
    enable = true;
    settings.background = {
      path = config.icefish.wallpaper;
      fit = "Cover";
    };
  };

  # niri draws no wallpaper itself. A user unit, not a line in a niri config:
  # a system config would replace niri's default one as a whole, with its keys
  # and its bar. Bound to niri.service, so that no other session starts it.
  systemd.user.services.swaybg = {
    description = "Desktop wallpaper";
    partOf = [ "graphical-session.target" ];
    after = [ "graphical-session.target" ];
    requisite = [ "graphical-session.target" ];
    wantedBy = [ "niri.service" ];
    serviceConfig = {
      ExecStart = "${pkgs.swaybg}/bin/swaybg --mode fill --image ${config.icefish.wallpaper}";
      Restart = "on-failure";
    };
  };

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
