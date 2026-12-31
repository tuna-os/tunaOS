# Tuna Desktop: the session of the Icefish tuna flavor (Smithay compositor,
# GTK shell, session supervisor).
#
# Packaged from tuna-os/tunaos-packages packages/tuna-desktop/package.yaml at
# commit 1eabe10309980e3014a1583be95aa3b1570616fb (version 1.0.0~beta.3, the
# release tunaos.toml [desktops.tuna] pins on the RPM, DEB and Gentoo bases;
# the Arch pin is newer), which mirrors
# upstream's packaging/arch/PKGBUILD at tag v1.0.0-beta.3. Kept from it:
#   - the release tarball and the vendored crates.io closure (the recipe's
#     release asset), both by the recipe's sha256; Cargo.lock has no git
#     dependencies, so the vendor directory is the whole closure,
#   - the cargo config and `cargo build --release --locked --offline` of the
#     four workspace packages, TUNA_VERSION and the fat-LTO CFLAGS,
#   - the six binaries, the session entry, tuna-session.target, the portal
#     backend and portal preferences and the cursor fallback,
#   - the recipe's smoke: every binary reports the upstream tag.
# Changed for NixOS, and why:
#   - $out, not /usr. The session entry's Exec and TryExec name
#     $out/bin/tuna-session: GDM on NixOS starts sessions by absolute path.
#   - The compositor's cursor fallback (/usr/share/tuna-desktop/icons) and
#     Orca (/usr/bin/orca) are hard-coded paths; patched to $out and to
#     /run/current-system/sw/bin/orca, where NixOS has them.
#   - libpam, libwacom, libglycin-2 and libglib are dlopen()ed by name. NixOS
#     has no global library path, so they go on the binaries' RUNPATH. libEGL
#     and libwayland-client are linked for the same reason, as nixpkgs' niri
#     links them (Smithay loads them at run time).
#   - Not installed: the PAM files (NixOS writes /etc/pam.d from
#     security.pam.services, set in modules/desktops/tuna.nix), the GeoClue
#     agent helper (the module adds tuna-shell to
#     services.geoclue2.whitelistedAgents instead), and the roost
#     compatibility entries (no Icefish system ever had the roost name).
#   - Binaries are wrapped (wrapGAppsHook4) for GSettings schemas and the
#     pixbuf loaders, as nixpkgs does for GTK programs.
#   - No check phase: upstream's tests start /bin/true and /usr/bin/python3,
#     which the build sandbox does not have.
{
  lib,
  stdenv,
  fetchurl,
  cargo,
  rustc,
  rustPlatform,
  pkg-config,
  glib,
  wrapGAppsHook4,
  dbus,
  gdk-pixbuf,
  gtk4,
  gtk4-layer-shell,
  libadwaita,
  libdrm,
  libGL,
  libgbm,
  libglycin,
  libinput,
  librsvg,
  libsecret,
  libwacom,
  libxkbcommon,
  linux-pam,
  pipewire,
  seatd,
  systemdLibs,
  wayland,
}:
let
  tag = "v1.0.0-beta.3";
  # The vendored crates.io closure of the tag (`cargo vendor --locked
  # --versioned-dirs`), as tunaos-packages publishes it.
  vendor = fetchurl {
    url = "https://github.com/tuna-os/tunaos-packages/releases/download/tuna-desktop-vendor-${tag}/tuna-desktop-vendor.tar.gz";
    sha256 = "f93d006f00d76bfe3fb50496fac9b2bf8ac2fc30b2e6869c94c1721b2315cc9e";
  };
  # Loaded with dlopen() by name (crates/compositor/src/pam.rs, pam_helper.rs,
  # drm/libwacom.rs, sandbox_identity.rs, crates/wallpaper-svg/src/modern.rs).
  dlopened = [
    linux-pam
    libwacom
    libglycin
    glib
  ];
  binaries = [
    "tuna-compositor"
    "tuna-session"
    "tuna-shell-host"
    "tuna-shell-gtk"
    "tuna-ibus-bridge"
    "tuna-wallpaper-svg"
  ];
in
stdenv.mkDerivation {
  pname = "tuna-desktop";
  version = lib.removePrefix "v" tag;

  src = fetchurl {
    url = "https://github.com/tuna-os/tuna-desktop/archive/refs/tags/${tag}.tar.gz";
    sha256 = "5861959ead54ca434f0e60513a3999f4e1c6464bc14d3454a0eba14b6ee6f9bf";
  };

  postUnpack = ''
    tar -xzf ${vendor} -C "$sourceRoot"
  '';

  postPatch = ''
    substituteInPlace crates/compositor/src/cursor.rs \
      --replace-fail '"/usr/share/tuna-desktop/icons"' "\"$out/share/tuna-desktop/icons\""
    substituteInPlace crates/compositor/src/orca.rs \
      --replace-fail 'Command::new("/usr/bin/orca")' 'Command::new("/run/current-system/sw/bin/orca")'
  '';

  nativeBuildInputs = [
    cargo
    rustc
    rustPlatform.bindgenHook
    pkg-config
    # glib-compile-resources, for crates/shell-gtk/build.rs.
    glib
    wrapGAppsHook4
  ];

  buildInputs = [
    dbus
    gdk-pixbuf
    glib
    gtk4
    gtk4-layer-shell
    libadwaita
    libdrm
    libGL
    libgbm
    libinput
    librsvg
    libsecret
    libxkbcommon
    pipewire
    seatd
    systemdLibs
    wayland
  ]
  ++ dlopened;

  env = {
    TUNA_VERSION = tag;
    # The pipewire crate compiles C through cc (libspa-sys); the recipe keeps
    # fat LTO objects so that code survives the Rust link.
    NIX_CFLAGS_COMPILE = "-ffat-lto-objects";
    RUSTFLAGS = toString (
      map (arg: "-C link-arg=" + arg) [
        "-Wl,--push-state,--no-as-needed"
        "-lEGL"
        "-lwayland-client"
        "-Wl,--pop-state"
      ]
    );
  };

  configurePhase = ''
    runHook preConfigure
    export CARGO_HOME="$PWD/.cargo-home"
    mkdir -p .cargo
    cat > .cargo/config.toml <<'EOF'
    [source.crates-io]
    replace-with = "vendored-sources"

    [source.vendored-sources]
    directory = "vendor"

    [net]
    offline = true
    EOF
    runHook postConfigure
  '';

  buildPhase = ''
    runHook preBuild
    cargo build --release --locked --offline -j "$NIX_BUILD_CORES" \
      -p tuna-compositor -p tuna-wallpaper-svg -p tuna-shell-host -p tuna-shell-gtk
    runHook postBuild
  '';

  installPhase = ''
    runHook preInstall
    for b in ${lib.concatStringsSep " " binaries}; do
      install -Dm0755 "target/release/$b" "$out/bin/$b"
    done
    install -Dm0644 share/wayland-sessions/tuna.desktop $out/share/wayland-sessions/tuna.desktop
    # One pattern for Exec= and TryExec=: 'Exec=tuna-session' also matches
    # inside 'TryExec=tuna-session', so a second replacement found nothing
    # (run 48211640174).
    substituteInPlace $out/share/wayland-sessions/tuna.desktop \
      --replace-fail 'Exec=tuna-session' "Exec=$out/bin/tuna-session"
    grep -qx "TryExec=$out/bin/tuna-session" $out/share/wayland-sessions/tuna.desktop
    install -Dm0644 share/systemd/user/tuna-session.target $out/lib/systemd/user/tuna-session.target
    install -Dm0644 share/xdg-desktop-portal/portals/tuna.portal $out/share/xdg-desktop-portal/portals/tuna.portal
    install -Dm0644 packaging/marlin/tuna-portals.conf $out/share/xdg-desktop-portal/tuna-portals.conf
    install -d $out/share/tuna-desktop/icons
    cp -a share/tuna-desktop/icons/. $out/share/tuna-desktop/icons/
    install -Dm0644 LICENSE $out/share/licenses/tuna-desktop/LICENSE
    install -Dm0644 docs/nested-session.md $out/share/doc/tuna-desktop/nested-session.md
    runHook postInstall
  '';

  postFixup = ''
    for b in ${lib.concatStringsSep " " binaries}; do
      f="$out/bin/.$b-wrapped"
      [ -e "$f" ] || f="$out/bin/$b"
      patchelf --add-rpath ${lib.makeLibraryPath dlopened} "$f"
    done
  '';

  # The recipe's smoke: each binary reports the upstream tag minus its v.
  doInstallCheck = true;
  installCheckPhase = ''
    runHook preInstallCheck
    want=${lib.removePrefix "v" tag}
    for b in ${lib.concatStringsSep " " binaries}; do
      v="$("$out/bin/$b" --version)"
      v="''${v##* }"
      if [ "$v" != "$want" ]; then
        echo "$b --version reports '$v', expected $want" >&2
        exit 1
      fi
    done
    grep -qx "Exec=$out/bin/tuna-session" $out/share/wayland-sessions/tuna.desktop
    grep -qx 'DesktopNames=Tuna;GNOME;' $out/share/wayland-sessions/tuna.desktop
    runHook postInstallCheck
  '';

  passthru.providedSessions = [ "tuna" ];

  meta = {
    description = "Tuna Desktop: GNOME-style Wayland desktop session in Rust";
    homepage = "https://github.com/tuna-os/tuna-desktop";
    license = lib.licenses.gpl3Plus;
    platforms = [ "x86_64-linux" ];
    mainProgram = "tuna-session";
  };
}
