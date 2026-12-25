# Pantheon flavor: counterpart of tunaOS marlin:pantheon
# ([desktops.pantheon-arch] in tunaos.toml, docs/PANTHEON-BASES.md).
#
# The same experience as marlin: the pantheon-wayland session (gala), LightDM
# with io.elementary.greeter, and the image's wallpaper in the session and on
# the greeter. NixOS's module already gives marlin's package list (the
# indicators, switchboard plugs, settings daemon, polkit agent, portals,
# gnome-session and gnome-settings-daemon units, at-spi2-core, orca).
#
# The brand comes from tunaos.toml through icefish-base.nix: the wallpaper
# (icefish.wallpaper) and the accent (branding.gnome_accent of the icefish
# record), as pantheon-set-branding.sh applies them on marlin.
{
  config,
  lib,
  pkgs,
  ...
}:
let
  brand = config.icefish.brand;
  wallpaper = config.icefish.wallpaper;

  # elementary's accent is its stylesheet variant (elementary/stylesheet
  # src/gtk-3.0/meson.build lists them). The record names a GNOME accent;
  # each GNOME accent has the elementary variant of the same hue.
  elementaryAccent = {
    blue = "blueberry";
    teal = "mint";
    green = "lime";
    yellow = "banana";
    orange = "orange";
    red = "strawberry";
    pink = "bubblegum";
    purple = "grape";
    slate = "slate";
  };
  stylesheet =
    if brand.gnomeAccent == null then null else elementaryAccent.${brand.gnomeAccent} or null;

  # io.elementary.greeter draws a fixed fallback picture when the account has
  # no synced wallpaper yet (the first boot). nixpkgs patches that path to its
  # own artwork (elementary-greeter hardcode-fallback-background.patch); build
  # the greeter with the brand's wallpaper there instead. On marlin,
  # pantheon-set-branding.sh links /usr/share/backgrounds/elementaryos-default
  # to the wallpaper for the same reason.
  #
  # Around the account's card, the greeter's compositor showed only its plain
  # #2e3436 system background (tunaOS CI run 51032076295). Give that background
  # the wallpaper; the colour stays for the time before the picture is loaded.
  greeter =
    (pkgs.pantheon.elementary-greeter.override {
      nixos-artwork.wallpapers.simple-dark-gray.gnomeFilePath = wallpaper;
    }).overrideAttrs
      (old: {
        postPatch = (old.postPatch or "") + ''
          substituteInPlace compositor/Background/SystemBackground.vala \
            --replace-fail \
              'system_background.set_color ({ 0x2e, 0x34, 0x36, 0xff });' \
              'system_background.set_color ({ 0x2e, 0x34, 0x36, 0xff });
              system_background.set_file (File.new_for_path ("${wallpaper}"), GDesktop.BackgroundStyle.ZOOM);'
        '';
      });
  greeterXgreeters = pkgs.linkFarm "${brand.id}-pantheon-greeter-xgreeters" [
    {
      name = "io.elementary.greeter.desktop";
      path = "${greeter}/share/xgreeters/io.elementary.greeter.desktop";
    }
  ];
in
{
  services.xserver.enable = true;
  services.xserver.displayManager.lightdm.enable = true;
  services.desktopManager.pantheon.enable = true;
  # Wayland only, as on marlin: gnome-session 50 and later have no X11
  # session. The module's default, stated here because the tests log in to it.
  services.displayManager.defaultSession = "pantheon-wayland";

  services.xserver.displayManager.lightdm.greeter = {
    package = greeterXgreeters;
    name = "io.elementary.greeter";
  };

  # AppCenter adds its own `appcenter` flatpak remote; tunaOS configures only
  # Flathub and FlatPark (marlin leaves pantheon-appcenter out for the same
  # reason, Build Gurnard 46146029995).
  environment.pantheon.excludePackages = [ pkgs.pantheon.appcenter ];

  # Super+T opens the terminal, as on elementary OS and on marlin
  # (build_scripts/desktop/pantheon-terminal-shortcut.sh has the measured
  # reason). elementary binds it with gnome-settings-daemon's `terminal` key,
  # which only Ubuntu's gnome-settings-daemon has; nixpkgs builds Pantheon on
  # gnome-settings-daemon 48 without it. io.elementary.settings-daemon's
  # application-shortcuts key does the same job. Its schema has to be among the
  # packages the overrides compile against, or glib-compile-schemas drops the
  # override.
  services.desktopManager.pantheon.extraGSettingsOverridePackages = [
    pkgs.pantheon.elementary-settings-daemon
  ];

  # elementary-default-settings sets these in [*:Pantheon] sections, and a
  # section for the current desktop beats a plain one, so the brand repeats
  # them there (system_files/.../zzzz-tunaos.gschema.override does the same
  # on the other bases). nixos-defaults.gschema.override sorts after
  # elementary's default-settings.gschema.override, so these win.
  services.desktopManager.pantheon.extraGSettingsOverrides = ''
    [org.gnome.desktop.background]
    picture-uri='file://${wallpaper}'
    picture-uri-dark='file://${wallpaper}'
    picture-options='zoom'

    [org.gnome.desktop.background:Pantheon]
    picture-uri='file://${wallpaper}'
    picture-uri-dark='file://${wallpaper}'
    picture-options='zoom'

    [org.gnome.desktop.screensaver]
    picture-uri='file://${wallpaper}'
    picture-options='zoom'

    [io.elementary.settings-daemon.applications]
    application-shortcuts=[(1, 'io.elementary.terminal', @a{sv} {}, ['<Super>t'])]
    ${lib.optionalString (stylesheet != null) ''

      [org.gnome.desktop.interface:Pantheon]
      gtk-theme='io.elementary.stylesheet.${stylesheet}'
    ''}
  '';
}
