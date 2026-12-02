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
    }:
    let
      inherit (nixpkgs) lib;
      system = "x86_64-linux";
      pkgs = nixpkgs.legacyPackages.${system};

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
          # What the published image's screen shows once booted (OCR).
          expect = "(?i)[0-9]{1,2}:[0-9]{2}|password|username|log ?in";
        };
        kde = {
          modules = [ ./modules/desktops/kde.nix ];
          session = "plasmashell";
          # What the published image's screen shows once booted (OCR).
          expect = "(?i)[0-9]{1,2}:[0-9]{2}|password|username|log ?in";
        };
        cosmic = {
          modules = [ ./modules/desktops/cosmic.nix ];
          session = "cosmic-comp";
          # What the published image's screen shows once booted (OCR).
          expect = "(?i)[0-9]{1,2}:[0-9]{2}|password|username|log ?in";
        };
        niri = {
          modules = [ ./modules/desktops/niri.nix ];
          session = "niri";
          # What the published image's screen shows once booted (OCR).
          expect = "(?i)[0-9]{1,2}:[0-9]{2}|password|username|log ?in";
        };
        xfce = {
          modules = [ ./modules/desktops/xfce.nix ];
          session = "xfce4-panel";
          # What the published image's screen shows once booted (OCR).
          expect = "(?i)[0-9]{1,2}:[0-9]{2}|password|username|log ?in";
        };
      };

      mkSystem =
        flavor:
        lib.nixosSystem {
          modules = [
            nixos-bootc.nixosModules.default
            ./modules/icefish-base.nix
            {
              nixpkgs.hostPlatform = system;
              icefish.flavor = flavor;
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
          src = installer;
          rev = installer.rev;
        };
        gnome-setup = pkgs.callPackage ./pkgs/gnome-setup.nix {
          src = gnome-setup;
          rev = gnome-setup.rev;
        };
        uupd = pkgs.callPackage ./pkgs/uupd.nix { };
      }
      // lib.mapAttrs' (
        name: _: lib.nameValuePair "${name}-image" self.nixosConfigurations.${name}.config.system.build.bootcImage
      ) flavors;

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
                inherit nixos-bootc;
                flavor = name;
                flavorModules = f.modules;
                inherit (f) session;
              }
            )
          )
        ) flavors
        // lib.mapAttrs' (
          name: f:
          let
            cfg = self.nixosConfigurations.${name}.config;
          in
          lib.nameValuePair "${name}-published-boot" (
            pkgs.testers.runNixOSTest (
              import ./tests/published-boot.nix {
                flavor = name;
                image = cfg.system.build.bootcImage;
                bootc = cfg.boot.bootc.package;
                expectText = f.expect;
              }
            )
          )
        ) flavors
        // {
          # niri needs a render node to draw: CI runs this on tuna-iso-gpu.
          niri-install-boot-gl = pkgs.testers.runNixOSTest (
            import ./tests/install-boot.nix {
              inherit nixos-bootc;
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
