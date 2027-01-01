# gnome-setup (GNOME's STF "setup"), the GNOME frontend of the TunaOS image
# installer. Same pin, patches and meson options as tunaOS
# installer-medium/frontends/gnome-setup, read from the pinned tunaOS source
# (the flake asserts that the PIN there is this source's commit).
{
  lib,
  stdenv,
  meson,
  ninja,
  pkg-config,
  rustPlatform,
  cargo,
  rustc,
  gettext,
  glib,
  gtk4,
  libadwaita,
  appstream,
  gnome-desktop,
  desktop-file-utils,
  wrapGAppsHook4,
  blueprint-compiler,
  systemd,
  src,
  rev,
  tunaos,
}:
stdenv.mkDerivation {
  pname = "gnome-setup";
  version = "0-unstable-${builtins.substring 0 7 rev}";
  inherit src;

  patches =
    let
      dir = "${tunaos}/installer-medium/frontends/gnome-setup/patches";
    in
    map (n: "${dir}/${n}") (
      lib.sort lib.lessThan (
        lib.filter (lib.hasSuffix ".patch") (builtins.attrNames (builtins.readDir dir))
      )
    );

  cargoDeps = rustPlatform.importCargoLock {
    lockFile = "${src}/Cargo.lock";
    # gtk-rs-core and gnome-desktop-rs come from git at commits Cargo.lock names.
    allowBuiltinFetchGit = true;
  };

  nativeBuildInputs = [
    meson
    ninja
    pkg-config
    rustPlatform.cargoSetupHook
    cargo
    rustc
    gettext
    glib
    desktop-file-utils
    wrapGAppsHook4
    blueprint-compiler
  ];

  buildInputs = [
    glib
    gtk4
    libadwaita
    appstream
    gnome-desktop
    systemd
  ];

  # As tunaOS builds it for the medium: the live marker the medium writes, and
  # no post-wizard command.
  mesonBuildType = "release";
  mesonFlags = [
    "-Dlive-marker-path=/run/tunaos/live"
    "-Dpost-wizard-command="
  ];

  # The page list with the user page: NixOS's GDM never runs GNOME Initial Setup
  # (modules/icefish-base.nix), so the installer makes the first account.
  # Without it the installed system asks for one on a text console.
  # The medium installs tunaOS's page list at gnome-setup's libdir, which is
  # this package's own on NixOS (install-gnome-setup.sh: /usr/lib/gnome-setup).
  postInstall = ''
    install -Dm0644 ${tunaos}/installer-medium/frontends/gnome/pages-snapper.conf $out/lib/gnome-setup/pages.conf
  '';

  meta = {
    description = "GNOME Setup (STF), the GNOME frontend of the TunaOS image installer";
    homepage = "https://gitlab.gnome.org/Teams/STF/setup";
    license = lib.licenses.gpl3Plus;
    platforms = lib.platforms.linux;
  };
}
