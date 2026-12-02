{
  description = "Icefish: TunaOS on NixOS, as sealed bootc (composefs) images";

  inputs = {
    nixos-bootc.url = "github:yeetypete/nixos-bootc";
    # Use nixos-bootc's pinned nixpkgs: its bootc package and module are
    # tested against that revision.
    nixpkgs.follows = "nixos-bootc/nixpkgs";
    # The TunaOS installer at tunaOS's [installer_medium] fisherman_ref.
    # Move this pin together with that one.
    installer = {
      url = "github:tuna-os/installer/b15c0ec82c5a71d82891b868be255ceb0a7bce07";
      flake = false;
    };
    # tunaOS at a pinned commit: the installer medium's live payload, its
    # frontend install scripts, gnome-setup's PIN and patches, and
    # [installer_medium] fisherman_ref. The two inputs below must match it;
    # `pins` asserts that at evaluation. Move all three together.
    tunaos = {
      url = "github:tuna-os/tunaOS/dbd8796b0629566abfbd6e6ca99b3e1ce034bc66";
      flake = false;
    };
    # gnome-setup at tunaOS's installer-medium/frontends/gnome-setup/PIN.
    gnome-setup = {
      url = "git+https://gitlab.gnome.org/Teams/STF/setup.git?rev=31edecb463b72de27f590049fb8eb730e22e29e1";
      flake = false;
    };
  };

  outputs =
    {
      self,
      nixpkgs,
      nixos-bootc,
      installer,
      gnome-setup,
      tunaos,
    }:
    let
      inherit (nixpkgs) lib;
      system = "x86_64-linux";
      pkgs = nixpkgs.legacyPackages.${system};

      # nixos-bootc's module with patches/ applied: the image root carries
      # /etc/containers/policy.json, so `podman run IMAGE bootc install`
      # (tunaOS installer-medium/build-to-disk.sh, the README) works without
      # host mounts. It is in the sealed tree, so the UKI digest covers it.
      bootcSrc = pkgs.applyPatches {
        name = "nixos-bootc-icefish";
        src = nixos-bootc;
        patches = [ ./patches/nixos-bootc-image-policy.patch ];
      };
      bootcModule = "${bootcSrc}/nixos/modules/bootc.nix";
      bootcInput = nixos-bootc // {
        nixosModules = nixos-bootc.nixosModules // {
          default = bootcModule;
          bootc = bootcModule;
        };
      };

      # The installer pins Icefish copies must be the ones of the pinned
      # tunaOS commit: fail evaluation, not a medium, when they drift.
      pins =
        let
          medium = (builtins.fromTOML (builtins.readFile "${tunaos}/tunaos.toml")).installer_medium;
          pin = builtins.match ".*GNOME_SETUP_PIN=([0-9a-f]{40}).*" (
            builtins.readFile "${tunaos}/installer-medium/frontends/gnome-setup/PIN"
          );
        in
        assert lib.assertMsg (medium.fisherman_ref == installer.rev)
          "flake input installer (${installer.rev}) != tunaOS fisherman_ref (${medium.fisherman_ref})";
        assert lib.assertMsg (pin != null && builtins.head pin == gnome-setup.rev)
          "flake input gnome-setup (${gnome-setup.rev}) != tunaOS gnome-setup PIN";
        {
          inherit tunaos installer gnome-setup;
        };

      # flavor -> { modules; session } where `session` is the process that
      # proves the desktop session came up for the autologin user.
      flavors = {
        base = {
          modules = [ ];
          session = null;
          # What the published image's screen shows once booted (OCR).
          expect = "(?i)login:";
        };
        gnome = {
          modules = [ ./modules/desktops/gnome.nix ];
          session = "gnome-shell";
          # What the published image's screen shows once booted (OCR). GDM's
          # user list has "Not listed?" under the users (run 46825650871).
          expect = "(?i)[0-9]{1,2}:[0-9]{2}|(mon|tues|wednes|thurs|fri|satur|sun)day|password|username|log ?in|not listed";
        };
        kde = {
          modules = [ ./modules/desktops/kde.nix ];
          session = "plasmashell";
          # What the published image's screen shows once booted (OCR). SDDM's
          # Breeze greeter: the date and its power buttons (run 46825650871).
          expect = "(?i)[0-9]{1,2}:[0-9]{2}|(mon|tues|wednes|thurs|fri|satur|sun)day|password|username|log ?in|shut ?down";
        };
        cosmic = {
          modules = [ ./modules/desktops/cosmic.nix ];
          session = "cosmic-comp";
          # What the published image's screen shows once booted (OCR).
          expect = "(?i)[0-9]{1,2}:[0-9]{2}|(mon|tues|wednes|thurs|fri|satur|sun)day|password|username|log ?in";
        };
        niri = {
          modules = [ ./modules/desktops/niri.nix ];
          session = "niri";
          # What the published image's screen shows once booted (OCR).
          expect = "(?i)[0-9]{1,2}:[0-9]{2}|(mon|tues|wednes|thurs|fri|satur|sun)day|password|username|log ?in";
        };
        xfce = {
          modules = [ ./modules/desktops/xfce.nix ];
          session = "xfce4-panel";
          # What the published image's screen shows once booted (OCR).
          expect = "(?i)[0-9]{1,2}:[0-9]{2}|(mon|tues|wednes|thurs|fri|satur|sun)day|password|username|log ?in";
        };
      };

      # The image CI pushes: nixos-bootc's sealed image with PATH and HOME in
      # its OCI config. The image has no /usr/bin and no /etc/passwd, so
      # without them `podman run IMAGE bootc install ...` (tunaOS
      # installer-medium/build-to-disk.sh, and the usual bootc recipe) finds no
      # bootc and no home directory. The host directories come after the
      # image's profile because bootc re-executes parts of the install in the
      # host's mount namespace, where /nix/store does not exist. The config
      # is not part of the file system tree, so the composefs digest sealed
      # into the UKI does not change.
      publishedImage =
        flavor:
        let
          cfg = self.nixosConfigurations.${flavor}.config;
          top = cfg.system.build.toplevel;
        in
        pkgs.runCommand "icefish-${flavor}-oci" { nativeBuildInputs = [ pkgs.umoci ]; } ''
          cp -r --no-preserve=mode ${cfg.system.build.bootcImage} $out
          umoci config --image $out:latest \
            --config.env "PATH=${top}/sw/bin:${top}/sw/sbin:/usr/local/bin:/usr/bin:/usr/sbin:/bin:/sbin" \
            --config.env HOME=/root
          umoci gc --layout $out
        '';

      mkSystem =
        flavor:
        lib.nixosSystem {
          modules = [
            bootcModule
            ./modules/icefish-base.nix
            ./modules/medium-live.nix
            {
              nixpkgs.hostPlatform = system;
              icefish.flavor = flavor;
              # The installer medium's payload, for desktops whose frontend
              # is packaged so far (icefish#3).
              icefish.medium.payload = self.packages.${system}."medium-payload-${flavor}" or null;
              icefish.medium.tunaos = pins.tunaos;
            }
          ]
          ++ flavors.${flavor}.modules;
        };
    in
    {
      nixosModules = {
        base = ./modules/icefish-base.nix;
        gnome = ./modules/desktops/gnome.nix;
        kde = ./modules/desktops/kde.nix;
        cosmic = ./modules/desktops/cosmic.nix;
        niri = ./modules/desktops/niri.nix;
        xfce = ./modules/desktops/xfce.nix;
      };

      nixosConfigurations = lib.mapAttrs (name: _: mkSystem name) flavors;

      packages.${system} = {
        # The GPU job points QEMU's EGL at this Mesa inside its container.
        inherit (pkgs) mesa;
        remora = pkgs.callPackage ./pkgs/remora.nix { };
        fishermand = pkgs.callPackage ./pkgs/fishermand.nix {
          src = pins.installer;
          rev = installer.rev;
        };
        gnome-setup = pkgs.callPackage ./pkgs/gnome-setup.nix {
          src = pins.gnome-setup;
          rev = gnome-setup.rev;
          inherit (pins) tunaos;
        };
        medium-payload-gnome = pkgs.callPackage ./pkgs/medium-payload.nix {
          desktop = "gnome";
          inherit (pins) tunaos;
          inherit (self.packages.${system}) fishermand;
          frontend = self.packages.${system}.gnome-setup;
        };
        uupd = pkgs.callPackage ./pkgs/uupd.nix { };
      }
      // lib.mapAttrs' (name: _: lib.nameValuePair "${name}-image" (publishedImage name)) flavors;

      # Two checks per flavor, both installing with
      # `bootc install to-disk --composefs-backend`:
      #   <flavor>-install-boot    a test build of the flavor plus the NixOS
      #                            test instrumentation; deep checks (session,
      #                            persistence, contract) over the backdoor.
      #   <flavor>-published-boot  the exact image CI pushes, booted in plain
      #                            QEMU with no instrumentation; screen OCR.
      checks.${system} =
        lib.mapAttrs' (
          name: f:
          lib.nameValuePair "${name}-install-boot" (
            pkgs.testers.runNixOSTest (
              import ./tests/install-boot.nix {
                nixos-bootc = bootcInput;
                flavor = name;
                flavorModules = f.modules;
                inherit (f) session;
              }
            )
          )
        ) flavors
        // lib.mapAttrs' (
          name: f:
          lib.nameValuePair "${name}-published-boot" (
            pkgs.testers.runNixOSTest (
              import ./tests/published-boot.nix {
                flavor = name;
                # The exact image CI pushes.
                image = publishedImage name;
                expectText = f.expect;
              }
            )
          )
        ) flavors
        // {
          # niri needs a render node to draw: CI runs this on tuna-iso-gpu.
          niri-install-boot-gl = pkgs.testers.runNixOSTest (
            import ./tests/install-boot.nix {
              nixos-bootc = bootcInput;
              flavor = "niri";
              flavorModules = flavors.niri.modules;
              inherit (flavors.niri) session;
              gl = true;
            }
          );
        };

      formatter.${system} = pkgs.nixfmt-tree;
    };
}
