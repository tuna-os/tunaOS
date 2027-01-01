# COSMIC flavor: counterpart of tunaOS manifests/desktops/cosmic.yaml.
{
  config,
  lib,
  pkgs,
  ...
}:
let
  brand = config.icefish.brand;

  # cosmic-bg copies this path into the user's state, which outlives the
  # image. Name the system profile, not a store path: the next image has
  # another store path.
  wallpaper = "/run/current-system/sw/share/backgrounds/${brand.projectId}/${brand.id}.jpg";

  # The system default of cosmic-bg. The three ids are the ones
  # build_scripts/desktop/cosmic-set-branding.sh writes, for the same reason:
  # later cosmic-bg releases have one background for each theme mode.
  # hiPrio: cosmic-bg ships the first file itself.
  background = lib.hiPrio (
    pkgs.symlinkJoin {
      name = "${brand.id}-cosmic-background";
      paths =
        map
          (
            id:
            pkgs.writeTextDir "share/cosmic/${id}/v1/all" ''
              (
                  output: "all",
                  source: Path("${wallpaper}"),
                  filter_by_theme: false,
                  rotation_frequency: 300,
                  filter_method: Lanczos,
                  scaling_mode: Zoom,
                  sampling_method: Alphanumeric,
              )
            ''
          )
          [
            "com.system76.CosmicBackground"
            "com.system76.CosmicBackground.Dark"
            "com.system76.CosmicBackground.Light"
          ];
    }
  );
in
{
  services.displayManager.cosmic-greeter = {
    enable = true;
    # Until a user has logged in once, the greeter draws a picture compiled
    # into it (src/common.rs, fallback_background). No file on the system can
    # replace that, so build it with the brand's wallpaper.
    package = pkgs.cosmic-greeter.overrideAttrs (old: {
      postPatch = (old.postPatch or "") + ''
        test -f res/background.jpg
        cp ${config.icefish.wallpaper} res/background.jpg
      '';
    });
  };
  services.desktopManager.cosmic.enable = true;

  environment.systemPackages = [ background ];
}
