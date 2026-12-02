# gnome-setup (GNOME's STF "setup"), the GNOME frontend of the TunaOS image
# installer. Same pin, patches and meson options as tunaOS
# installer-medium/frontends/gnome-setup (vendored in vendor/gnome-setup;
# ci/check-vendor-drift.sh fails when tunaOS moves them).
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
  systemd,
  src,
  rev,
}:
stdenv.mkDerivation {
  pname = "gnome-setup";
  version = "0-unstable-${builtins.substring 0 7 rev}";
  inherit src;

  patches = lib.sort (a: b: toString a < toString b) (
    map (n: ../vendor/gnome-setup/patches + "/${n}") (
      builtins.attrNames (builtins.readDir ../vendor/gnome-setup/patches)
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
  mesonFlags = [
    "-Dlive-marker-path=/run/tunaos/live"
    "-Dpost-wizard-command="
  ];

  meta = {
    description = "GNOME Setup (STF), the GNOME frontend of the TunaOS image installer";
    homepage = "https://gitlab.gnome.org/Teams/STF/setup";
    license = lib.licenses.gpl3Plus;
    platforms = lib.platforms.linux;
  };
}
