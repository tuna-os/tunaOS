# KDE Plasma 6 flavor: counterpart of tunaOS manifests/desktops/kde.yaml.
#
# The brand is the look-and-feel package that the other KDE images ship
# (system_files, through brand.assets.plasma): it sets the wallpaper, the
# launcher icon, the panel's apps and the splash of a new user's session.
# SDDM's Breeze theme gets the wallpaper and the logo beside it, as
# build_scripts/desktop/kde-set-look-and-feel.sh does.
{
  config,
  lib,
  pkgs,
  ...
}:
let
  brand = config.icefish.brand;
  assets = brand.assets.plasma;

  # The layout script writes the wallpaper's path into the user's own Plasma
  # config, which outlives this image. Name the system profile, not a store
  # path: the next image has another store path.
  plasmaBranding = pkgs.runCommand "${brand.id}-plasma-branding" { } ''
    mkdir -p $out/share/plasma
    cp -r ${assets}/usr/share/plasma/look-and-feel $out/share/plasma/
    cp -r ${assets}/usr/share/wallpapers $out/share/
    chmod -R u+w $out

    for image in $out/share/wallpapers/*/contents/images/*.jpg; do
      # A link to tunaos-default.jpg in the source tree: replace the link.
      cp --remove-destination ${config.icefish.wallpaper} "$image"
    done
    for script in $out/share/plasma/look-and-feel/*/contents/plasmoidsetupscripts/org.kde.plasma.folder.js; do
      substituteInPlace "$script" \
        --replace-fail /usr/share/wallpapers/ /run/current-system/sw/share/wallpapers/
    done
    # This image's store is Discover, not Bazaar.
    for layout in $out/share/plasma/look-and-feel/*/contents/layouts/*-layout.js; do
      substituteInPlace "$layout" \
        --replace-fail io.github.kolunmi.Bazaar.desktop org.kde.discover.desktop
    done
    for metadata in $out/share/plasma/look-and-feel/*/metadata.json $out/share/wallpapers/*/metadata.json; do
      substituteInPlace "$metadata" \
        --replace-quiet @TUNAOS_PROJECT_NAME@ ${lib.escapeShellArg brand.projectName} \
        --replace-quiet @TUNAOS_HOME_URL@ ${lib.escapeShellArg brand.homeUrl}
    done
  '';

  # The greeter reads this file beside the theme's own theme.conf. The system
  # profile merges the two packages into one theme directory.
  sddmBranding = pkgs.writeTextDir "share/sddm/themes/breeze/theme.conf.user" ''
    [General]
    type=image
    background=${config.icefish.wallpaper}
    showlogo=shown
    logo=${brand.assets.logo}
  '';
in
{
  services.displayManager.sddm = {
    enable = true;
    wayland.enable = true;
  };
  services.desktopManager.plasma6.enable = true;
  services.displayManager.defaultSession = "plasma";

  # Selects the look-and-feel package for every new user.
  environment.etc."xdg/kdeglobals".source =
    "${assets}/usr/share/kde-settings/kde-profile/default/xdg/kdeglobals";

  environment.systemPackages = [
    plasmaBranding
    sddmBranding
  ]
  ++ (with pkgs.kdePackages; [
    discover
    kate
    konsole
    partitionmanager
  ]);
}
