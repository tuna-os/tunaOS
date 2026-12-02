{
  description = "Icefish: TunaOS on NixOS, as sealed bootc (composefs) images";

  # Icefish lives in tunaOS (icefish/): this flake is at the repository root
  # so that it reads tunaos.toml, which is outside icefish/. A flake reads
  # only files inside its own source tree, and for a flake in icefish/ that
  # tree is icefish/ alone. Build from the root: `nix build .#gnome-image`.
  #
  # Nix copies the tracked tree of the repository to the store once for each
  # evaluation of a commit (the git fetcher caches it by revision). The
  # derivations do not depend on that copy: they read the two file sets
  # below, so a change elsewhere in tunaOS rebuilds nothing here.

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

      # The Nix sources of Icefish (modules, packages, tests, patches). Its
      # README, docs and CI scripts are left out, so editing them does not
      # change a derivation.
      ice = lib.fileset.toSource {
        root = ./icefish;
        fileset = lib.fileset.unions [
          ./icefish/modules
          ./icefish/pkgs
          ./icefish/patches
          ./icefish/tests
          ./icefish/vendor
        ];
      };

      # The installer medium sources of this tunaOS tree: the live payload,
      # its frontend install scripts, and gnome-setup's PIN and patches.
      tunaos = lib.fileset.toSource {
        root = ./.;
        fileset = ./installer-medium;
      };

      config = builtins.fromTOML (builtins.readFile ./tunaos.toml);

      # The [[sibling_images]] record of Icefish in tunaos.toml.
      record =
        let
          found = builtins.filter (s: s.id or null == "icefish") (config.sibling_images or [ ]);
        in
        if builtins.length found == 1 then
          builtins.head found
        else
          throw "tunaos.toml: expected one [[sibling_images]] entry with id = \"icefish\", found ${toString (builtins.length found)}";

      # The installer pins are tunaOS's own, read from this tree:
      # [installer_medium] fisherman_ref and the gnome-setup PIN.
      medium = config.installer_medium;
      gnomeSetupPin =
        let
          text = builtins.readFile ./installer-medium/frontends/gnome-setup/PIN;
          field =
            name:
            let
              m = builtins.match ".*${name}=([^[:space:]]+).*" text;
            in
            if m == null then throw "installer-medium/frontends/gnome-setup/PIN: no ${name}" else builtins.head m;
        in
        {
          url = field "GNOME_SETUP_UPSTREAM";
          rev = field "GNOME_SETUP_PIN";
        };
      installerSrc = builtins.fetchGit {
        url = medium.fisherman_repo;
        rev = medium.fisherman_ref;
        allRefs = true;
      };
      gnomeSetupSrc = builtins.fetchGit {
        inherit (gnomeSetupPin) url rev;
        allRefs = true;
      };

      # nixos-bootc's module with patches/ applied: the image root carries
      # /etc/containers/policy.json, so `podman run IMAGE bootc install`
      # (tunaOS installer-medium/build-to-disk.sh, the README) works without
      # host mounts. It is in the sealed tree, so the UKI digest covers it.
      bootcSrc = pkgs.applyPatches {
        name = "nixos-bootc-icefish";
        src = nixos-bootc;
        patches = [ "${ice}/patches/nixos-bootc-image-policy.patch" ];
      };
      bootcModule = "${bootcSrc}/nixos/modules/bootc.nix";
      bootcInput = nixos-bootc // {
        nixosModules = nixos-bootc.nixosModules // {
          default = bootcModule;
          bootc = bootcModule;
        };
      };

      # flavor -> { modules; session } where `session` is the process that
      # proves the desktop session came up for the autologin user. These are
      # the flavors Icefish knows how to build; `flavors` below keeps the ones
      # tunaos.toml declares.
      known = {
        base = {
          modules = [ ];
          session = null;
          # What the published image's screen shows once booted (OCR).
          expect = "(?i)login:";
        };
        gnome = {
          modules = [ "${ice}/modules/desktops/gnome.nix" ];
          session = "gnome-shell";
          # What the published image's screen shows once booted (OCR). GDM's
          # user list has "Not listed?" under the users (run 46825650871).
          expect = "(?i)[0-9]{1,2}:[0-9]{2}|(mon|tues|wednes|thurs|fri|satur|sun)day|password|username|log ?in|not listed";
        };
        kde = {
          modules = [ "${ice}/modules/desktops/kde.nix" ];
          session = "plasmashell";
          # What the published image's screen shows once booted (OCR). SDDM's
          # Breeze greeter: the date and its power buttons (run 46825650871).
          expect = "(?i)[0-9]{1,2}:[0-9]{2}|(mon|tues|wednes|thurs|fri|satur|sun)day|password|username|log ?in|shut ?down";
        };
        cosmic = {
          modules = [ "${ice}/modules/desktops/cosmic.nix" ];
          session = "cosmic-comp";
          # What the published image's screen shows once booted (OCR).
          expect = "(?i)[0-9]{1,2}:[0-9]{2}|(mon|tues|wednes|thurs|fri|satur|sun)day|password|username|log ?in";
        };
        niri = {
          modules = [ "${ice}/modules/desktops/niri.nix" ];
          session = "niri";
          # What the published image's screen shows once booted (OCR).
          expect = "(?i)[0-9]{1,2}:[0-9]{2}|(mon|tues|wednes|thurs|fri|satur|sun)day|password|username|log ?in";
        };
        xfce = {
          modules = [ "${ice}/modules/desktops/xfce.nix" ];
          session = "xfce4-panel";
          # What the published image's screen shows once booted (OCR).
          expect = "(?i)[0-9]{1,2}:[0-9]{2}|(mon|tues|wednes|thurs|fri|satur|sun)day|password|username|log ?in";
        };
      };

      # base, then the desktops of the tunaos.toml record, lowercased. A
      # desktop with no entry in `known` fails evaluation.
      flavors = lib.genAttrs ([ "base" ] ++ map lib.toLower record.desktops) (
        name:
        known.${name}
          or (throw "tunaos.toml lists desktop ${name} for icefish, which icefish/ has no module for")
      );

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
            "${ice}/modules/icefish-base.nix"
            "${ice}/modules/medium-live.nix"
            {
              nixpkgs.hostPlatform = system;
              icefish.flavor = flavor;
              # The installer medium's payload, for desktops whose frontend
              # is packaged so far (icefish#3).
              icefish.medium.payload = self.packages.${system}."medium-payload-${flavor}" or null;
              icefish.medium.tunaos = tunaos;
            }
          ]
          ++ flavors.${flavor}.modules;
        };
    in
    {
      nixosModules = {
        base = "${ice}/modules/icefish-base.nix";
      }
      // lib.mapAttrs (_: f: builtins.head f.modules) (lib.filterAttrs (_: f: f.modules != [ ]) flavors);

      nixosConfigurations = lib.mapAttrs (name: _: mkSystem name) flavors;

      packages.${system} = {
        # The GPU job points QEMU's EGL at this Mesa inside its container.
        inherit (pkgs) mesa;
        remora = pkgs.callPackage "${ice}/pkgs/remora.nix" { };
        fishermand = pkgs.callPackage "${ice}/pkgs/fishermand.nix" {
          src = installerSrc;
          rev = medium.fisherman_ref;
        };
        gnome-setup = pkgs.callPackage "${ice}/pkgs/gnome-setup.nix" {
          src = gnomeSetupSrc;
          inherit (gnomeSetupPin) rev;
          inherit tunaos;
        };
        medium-payload-gnome = pkgs.callPackage "${ice}/pkgs/medium-payload.nix" {
          desktop = "gnome";
          inherit tunaos;
          inherit (self.packages.${system}) fishermand;
          frontend = self.packages.${system}.gnome-setup;
        };
        uupd = pkgs.callPackage "${ice}/pkgs/uupd.nix" { };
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
              import "${ice}/tests/install-boot.nix" {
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
              import "${ice}/tests/published-boot.nix" {
                flavor = name;
                # The exact image CI pushes.
                image = publishedImage name;
                expectText = f.expect;
              }
            )
          )
        ) flavors
        // lib.optionalAttrs (flavors ? niri) {
          # niri needs a render node to draw: CI runs this on tuna-iso-gpu.
          niri-install-boot-gl = pkgs.testers.runNixOSTest (
            import "${ice}/tests/install-boot.nix" {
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
