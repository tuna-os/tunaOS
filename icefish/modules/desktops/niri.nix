# niri flavor: counterpart of tunaos.toml [desktops.niri]. tunaOS runs niri
# behind greetd with a graphical greeter in cage; regreet is NixOS's packaged
# equivalent of that setup. (dux-greeter, which nixpkgs has, needs niri itself on
# the login screen, and niri draws nothing without a 3D GPU.)
#
# The shell is Dux Modular Shell (DMS, formerly DankMaterialShell), as on every
# other niri image: bar, launcher, notifications, lock screen and wallpaper.
{
  config,
  lib,
  pkgs,
  ...
}:
let
  brand = config.icefish.brand;
  assets = brand.assets.niri;
  dms = config.programs.dux-shell.package;
  # DMS saves this path in the user's state, which outlives the image. Name the
  # system profile, not a store path: the next image has another store path.
  wallpaper = "/run/current-system/sw/share/backgrounds/${brand.projectId}/${brand.id}.jpg";
  # /etc/niri/config.kdl of the other niri images, made by their own hook. The
  # hook looks for the programs that it configures under TUNAOS_SYSROOT.
  niriConfig = pkgs.runCommand "tunaos-niri-config" { } ''
    root=$PWD/root
    mkdir -p "$root"/usr/{bin,share,lib/systemd/user}
    cp -r ${assets}/system_files/usr/share/niri "$root"/usr/share/niri
    for program in dms ghostty foot xdg-terminal-exec; do
      printf '#!/bin/sh\n' >"$root/usr/bin/$program"
      chmod +x "$root/usr/bin/$program"
    done
    touch "$root"/usr/lib/systemd/user/dms.service
    mkdir hooks
    cp ${assets}/build_scripts/desktop/niri-system-config.sh hooks/niri-system-config.sh
    cp ${assets}/build_scripts/desktop/dms-release-line.sh hooks/dms-release-line.sh
    chmod +x hooks/*.sh
    patchShebangs hooks
    export HOME=$PWD
    TUNAOS_SYSROOT="$root" bash -euc 'source hooks/niri-system-config.sh'
    cp "$root"/etc/niri/config.kdl $out
    ${lib.getExe pkgs.niri} validate -c $out
  '';
in
{
  programs.niri.enable = true;
  programs.dux-shell.enable = true;
  environment.etc."niri/config.kdl".source = niriConfig;

  services.greetd.enable = true;
  services.displayManager.regreet = {
    enable = true;
    settings.background = {
      path = config.icefish.wallpaper;
      fit = "Cover";
    };
  };

  # NixOS links share/backgrounds into the system profile only when a module
  # asks for it, and the niri module does not: `wallpaper` above did not exist
  # and the unit below left the desktop without one (PR 6217, job 159930758774).
  environment.pathsToLink = [ "/share/backgrounds" ];

  # The brand's wallpaper at a user's first login, through DMS: the unit and the
  # script of the other niri images (system_files, tunaos-dms-wallpaper.service).
  systemd.user.services.tunaos-dms-wallpaper = {
    description = "Set the variant wallpaper in DMS on first login";
    unitConfig.DefaultDependencies = false;
    after = [
      "basic.target"
      "dms.service"
    ];
    conflicts = [ "shutdown.target" ];
    before = [ "shutdown.target" ];
    partOf = [ "graphical-session.target" ];
    wantedBy = [ "graphical-session.target" ];
    path = [
      dms
      config.programs.dux-shell.quickshell.package
    ];
    environment.TUNAOS_WALLPAPER = wallpaper;
    serviceConfig = {
      Type = "oneshot";
      ExecStart = "${lib.getExe pkgs.bash} ${assets}/system_files/usr/libexec/tunaos/dms-wallpaper";
    };
  };

  # No "Welcome" or "What's New" window of DMS over a new user's desktop (the
  # /etc/skel markers of niri-system-config.sh; NixOS has no /etc/skel).
  systemd.user.tmpfiles.rules = [
    "d %h/.config/dms - - - -"
    "f %h/.config/dms/.firstlaunch - - - -"
    "f %h/.config/dms/.changelog-${lib.versions.majorMinor dms.version} - - - -"
  ];

  fonts.packages = with pkgs; [
    maple-mono.NF
    nerd-fonts.symbols-only
    noto-fonts
    noto-fonts-color-emoji
  ];

  # Trash, removable disks and network shares in the file manager.
  services.gvfs.enable = true;
  services.hardware.bolt.enable = true;
  services.fprintd.enable = true;
  services.input-remapper.enable = true;

  xdg.terminal-exec = {
    enable = true;
    # The order of niri-system-config.sh. Ghostty needs OpenGL 4.3; foot does not.
    settings.default = [
      "com.mitchellh.ghostty.desktop"
      "foot.desktop"
    ];
  };

  environment.systemPackages = with pkgs; [
    # The file manager of the other niri images ([desktops.niri]).
    nautilus
    xwayland-satellite
    # The clipboard history line of /etc/niri/config.kdl.
    cliphist
    wl-clipboard
    # Zirconium's tools (_upstream-snapshots/zirconium), all in nixpkgs but
    # xdg-native-messaging-proxy.
    btop
    chezmoi
    cups-pk-helper
    ddcutil
    distrobox
    dux-gop
    dux-search
    fastfetch
    foot
    fzf
    ghostty
    git
    gnome-disk-utility
    gst-thumbnailers
    gum
    hyfetch
    iio-niri
    just
    kanshi
    khal
    lshw
    nano
    nautilus-python
    networkmanagerapplet
    pam_u2f
    satty
    tesseract
    udiskie
    valent
    webp-pixbuf-loader
    wev
    wl-mirror
    wtype
    yubikey-manager
  ];
}
