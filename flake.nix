{
  description = "Icefish: TunaOS on NixOS, as sealed bootc (composefs) images";

  inputs = {
    nixos-bootc.url = "github:yeetypete/nixos-bootc";
    # Use nixos-bootc's pinned nixpkgs: its bootc package and module are
    # tested against that revision.
    nixpkgs.follows = "nixos-bootc/nixpkgs";
  };

  outputs =
    {
      self,
      nixpkgs,
      nixos-bootc,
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
        };
        gnome = {
          modules = [ ./modules/desktops/gnome.nix ];
          session = "gnome-shell";
        };
        kde = {
          modules = [ ./modules/desktops/kde.nix ];
          session = "plasmashell";
        };
        cosmic = {
          modules = [ ./modules/desktops/cosmic.nix ];
          session = "cosmic-comp";
        };
        niri = {
          modules = [ ./modules/desktops/niri.nix ];
          session = "niri";
        };
        xfce = {
          modules = [ ./modules/desktops/xfce.nix ];
          session = "xfce4-panel";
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
        remora = pkgs.callPackage ./pkgs/remora.nix { };
        uupd = pkgs.callPackage ./pkgs/uupd.nix { };
      }
      // lib.mapAttrs' (
        name: _: lib.nameValuePair "${name}-image" self.nixosConfigurations.${name}.config.system.build.bootcImage
      ) flavors;

      # Install each image with `bootc install to-disk --composefs-backend`,
      # boot the installed disk and check the TunaOS contract on it.
      checks.${system} = lib.mapAttrs' (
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
      ) flavors;

      formatter.${system} = pkgs.nixfmt-tree;
    };
}
