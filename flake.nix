{
  description = "Icefish: TunaOS on NixOS, as sealed bootc (composefs) images";

  # Icefish lives in tunaOS (icefish/): this flake is at the repository root
  # so that it reads tunaos.toml, which is outside icefish/. A flake reads
  # only files inside its own source tree, and for a flake in icefish/ that
  # tree is icefish/ alone. Build from the root: `nix build .#gnome-image`.
  #
  # Nix copies the tracked tree of the repository to the store once for each
  # evaluation of a commit (the git fetcher caches it by revision). The
  # packages do not depend on that copy: they read the two file sets below, so
  # a change elsewhere in tunaOS does not rebuild them. The images do change
  # with every commit, because each one carries its commit (`build` below).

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

      # Which commit this is, for `bootc status` and bug reports (#5981). From
      # the source, never from the clock: the same commit gives the same image.
      # nixpkgs' image builder leaves the date at 1970 without it.
      build =
        let
          # YYYYMMDDHHMMSS in UTC: the commit's date, also in a shallow
          # checkout. In a tree with local changes, the date of HEAD.
          d = self.lastModifiedDate;
          part = builtins.substring;
        in
        {
          version = "${part 0 8 d}.${self.shortRev or self.dirtyShortRev or "unknown"}";
          created = "${part 0 4 d}-${part 4 2 d}-${part 6 2 d}T${part 8 2 d}:${part 10 2 d}:${part 12 2 d}Z";
          revision = self.rev or self.dirtyRev or "unknown";
        };

      # The Nix sources of Icefish (modules, packages, tests, patches). Its
      # README, docs and CI scripts are left out, so editing them does not
      # change a derivation. A module reads only files of this set: a `../`
      # path to anything else fails pure evaluation. So the set is rooted at
      # the repository and also holds the committed Flathub descriptor (#5496).
      iceSource = lib.fileset.toSource {
        root = ./.;
        fileset = lib.fileset.unions [
          ./icefish/modules
          ./icefish/pkgs
          ./icefish/patches
          ./icefish/tests
          ./build_scripts/lib/flathub.flatpakrepo
        ];
      };
      ice = "${iceSource}/icefish";

      # The installer medium sources of this tunaOS tree: the live payload,
      # its frontend install scripts, and gnome-setup's PIN and patches.
      tunaos = lib.fileset.toSource {
        root = ./.;
        fileset = ./installer-medium;
      };

      # verify-branding.sh resolves verify-branding-runtime.sh and
      # verify-branding-<desktop>.sh next to `readlink -f "$BASH_SOURCE"`.
      brandingChecks = lib.fileset.toSource {
        root = ./.;
        fileset = lib.fileset.unions [
          ./build_scripts/checks/verify-branding.sh
          ./build_scripts/checks/verify-branding-runtime.sh
          ./build_scripts/checks/verify-branding-gnome.sh
          ./build_scripts/checks/verify-branding-kde.sh
          ./build_scripts/checks/verify-branding-niri.sh
          ./build_scripts/checks/verify-branding-cosmic.sh
          ./build_scripts/checks/verify-branding-xfce.sh
          ./build_scripts/checks/verify-branding-pantheon.sh
        ];
      };
      brandingContract = "${brandingChecks}/build_scripts/checks/verify-branding.sh";

      config = builtins.fromTOML (builtins.readFile ./tunaos.toml);

      # The [[sibling_images]] record this flake builds: the in-tree sibling
      # whose `path` is icefish/. Its id, image and branding are the brand,
      # so a fork may rename it.
      recordOf =
        cfg:
        let
          found = builtins.filter (s: s.path or null == "icefish") (cfg.sibling_images or [ ]);
        in
        if builtins.length found == 1 then
          builtins.head found
        else
          throw "tunaos.toml: expected one [[sibling_images]] entry with path = \"icefish\", found ${toString (builtins.length found)}";
      record = recordOf config;

      # The brand, from tunaos.toml only: [project], [defaults.branding] and
      # the record's id, image and `branding` row. Assets are files of this
      # tree that the names select (system_files, as the other bases ship
      # them). A fork rebrands by editing tunaos.toml and its assets.
      brandOf =
        cfg:
        let
          r = recordOf cfg;
          p = cfg.project;
          d = cfg.defaults.branding;
          b = r.branding or { };
          plymouth = b.plymouth or d.plymouth;
          # The fork-supplied artwork, at the paths the other bases read
          # (scripts/lib/tunaos_config.py check_drawn_artwork): <id>.jpg, else
          # the generic wallpaper; the mark in pixmaps.
          backgrounds = ./system_files/usr/share/backgrounds/tunaos;
          wallpaper =
            if builtins.pathExists (backgrounds + "/${r.id}.jpg") then
              backgrounds + "/${r.id}.jpg"
            else
              backgrounds + "/tunaos-default.jpg";
          file =
            path:
            lib.fileset.toSource {
              root = builtins.dirOf path;
              fileset = path;
            }
            + "/${builtins.baseNameOf path}";
        in
        {
          inherit (r) id image;
          # The display name of the image: its id with a capital letter.
          name = lib.toUpper (builtins.substring 0 1 r.id) + builtins.substring 1 (-1) r.id;
          # The image's owner, as image-info.json names the vendor.
          vendor = builtins.elemAt (lib.splitString "/" r.image) 1;
          projectName = p.name;
          projectId = p.id;
          cpeVendor = p.cpe_vendor;
          website = p.website;
          docsUrl = p.docs_url;
          countmeEndpoint = p.countme_endpoint or "";
          homeUrl = d.homepage;
          documentationUrl = d.documentation;
          supportUrl = d.support;
          bugReportUrl = d.bug_report;
          # The public key that installed machines require on the brand's
          # image (#5491): icefish/keys/<owner of the image>.pub. A fork has
          # no file for its owner, so it asks for no signature until it adds
          # one with its own COSIGN_PRIVATE_KEY secret.
          updatePublicKey =
            let
              path = ./icefish/keys + "/${builtins.elemAt (lib.splitString "/" r.image) 1}.pub";
            in
            if builtins.pathExists path then file path else null;
          inherit plymouth;
          accent = b.accent or null;
          gnomeAccent = b.gnome_accent or null;
          assets = {
            plymouthTheme = lib.fileset.toSource {
              root = ./system_files/usr/share/plymouth/themes + "/${plymouth}";
              fileset = ./system_files/usr/share/plymouth/themes + "/${plymouth}";
            };
            wallpaper = file wallpaper;
            logo = file ./system_files/usr/share/pixmaps/tunaos.svg;
            # The Plasma look-and-feel packages, their wallpaper package and
            # the kdeglobals that selects them, at their paths under usr/share.
            plasma =
              lib.fileset.toSource {
                root = ./.;
                fileset = lib.fileset.unions [
                  ./system_files/usr/share/plasma/look-and-feel
                  ./system_files/usr/share/wallpapers
                  ./system_files/usr/share/kde-settings/kde-profile/default/xdg/kdeglobals
                ];
              }
              + "/system_files";
            # The niri config with the keys of DMS, the hook that makes
            # /etc/niri/config.kdl of them, and the first-login wallpaper
            # script, at their paths in this tree.
            niri = lib.fileset.toSource {
              root = ./.;
              fileset = lib.fileset.unions [
                ./system_files/usr/share/niri
                ./system_files/usr/libexec/tunaos/dms-wallpaper
                ./build_scripts/desktop/niri-system-config.sh
                ./build_scripts/desktop/dms-release-line.sh
              ];
            };
            # Generated from tunaos.toml (`just check` holds it to the file).
            identityEnv = file ./build_scripts/lib/identity.env;
          };
        };
      brand = brandOf config;

      # The FlatPark remote of a flavor, from tunaos.toml
      # [flatpak_remotes.flatpark]. Null without the table, and for `base`,
      # which gets no apps from it.
      flatparkOf = flavor: if flavor == "base" then null else config.flatpak_remotes.flatpark or null;

      # The default Flatpak apps of a flavor, from the list that every image
      # reads (tunaos.toml [flatpak_preinstall], docs/FLATPAK-DECLARATIONS.md):
      # `common`, then the additions of the flavor's desktop. Apps from a
      # remote that Icefish does not register are left out. `base` has no
      # desktop and gets none, as on the other bases.
      flatpaksOf =
        flavor:
        let
          policy = config.flatpak_preinstall;
          apps = policy.common ++ policy.desktop_additions.${flavor} or [ ];
          remotes = [ "flathub" ] ++ lib.optional (flatparkOf flavor != null) "flatpark";
        in
        lib.optionals (flavor != "base") (
          map (app: { inherit (app) id branch; }) (
            builtins.filter (app: builtins.elem (app.remote or "flathub") remotes) apps
          )
        );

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
            if m == null then
              throw "installer-medium/frontends/gnome-setup/PIN: no ${name}"
            else
              builtins.head m;
        in
        {
          # The mirror, not gitlab.gnome.org: fetchGit cannot fall back,
          # and the pinned rev makes the tree the same from either.
          url = field "GNOME_SETUP_MIRROR";
          rev = field "GNOME_SETUP_PIN";
        };
      fishermandSrc = builtins.fetchGit {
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
          # What the published image's screen shows once booted (OCR). regreet:
          # on the wallpaper, OCR can miss the clock and the "Login" button and
          # read only the card (run 51101727570). "Session:" must start a line:
          # a console log line can contain "gnome-session:".
          expect = "(?im)welcome back|^session:|[0-9]{1,2}:[0-9]{2}|(mon|tues|wednes|thurs|fri|satur|sun)day|password|username|log ?in";
        };
        xfce = {
          modules = [ "${ice}/modules/desktops/xfce.nix" ];
          session = "xfce4-panel";
          # What the published image's screen shows once booted (OCR).
          expect = "(?i)[0-9]{1,2}:[0-9]{2}|(mon|tues|wednes|thurs|fri|satur|sun)day|password|username|log ?in";
        };
        pantheon = {
          modules = [ "${ice}/modules/desktops/pantheon.nix" ];
          # gala is Pantheon's compositor in the pantheon-wayland session.
          session = "gala";
          # What the published image's screen shows once booted (OCR).
          # io.elementary.greeter: the clock, the account's card. On the
          # wallpaper, OCR misses the clock (run 51101727570). The card has the
          # name of the account that the test made, alone on its line.
          expect = "(?im)^tester$|[0-9]{1,2}:[0-9]{2}|(mon|tues|wednes|thurs|fri|satur|sun)day|password|username|log ?in";
        };
        tuna = {
          modules = [ "${ice}/modules/desktops/tuna.nix" ];
          # tuna-session starts the compositor, which holds the session.
          session = "tuna-compositor";
          # What the published image's screen shows once booted (OCR). GDM,
          # as for gnome.
          expect = "(?i)[0-9]{1,2}:[0-9]{2}|(mon|tues|wednes|thurs|fri|satur|sun)day|password|username|log ?in|not listed";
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
      # into the UKI does not change. `created` is the date `bootc status`
      # shows; without --history.created, umoci takes a date of its own.
      publishedImage = flavor: imageOf flavor self.nixosConfigurations.${flavor};
      imageOf =
        name: system:
        let
          cfg = system.config;
          top = cfg.system.build.toplevel;
        in
        pkgs.runCommand "${brand.id}-${name}-oci" { nativeBuildInputs = [ pkgs.umoci ]; } ''
          cp -r --no-preserve=mode ${cfg.system.build.bootcImage} $out
          umoci config --image $out:latest \
            --config.env "PATH=${top}/sw/bin:${top}/sw/sbin:/usr/local/bin:/usr/bin:/usr/sbin:/bin:/sbin" \
            --config.env HOME=/root \
            --created ${build.created} \
            --history.created ${build.created} \
            --config.label org.opencontainers.image.created=${build.created} \
            --config.label org.opencontainers.image.revision=${build.revision} \
            --config.label ${lib.escapeShellArg "org.opencontainers.image.title=${brand.name}"} \
            --config.label ${lib.escapeShellArg "org.opencontainers.image.vendor=${brand.projectName}"} \
            --config.label ${lib.escapeShellArg "org.opencontainers.image.url=${brand.website}"} \
            --config.label ${lib.escapeShellArg "org.opencontainers.image.documentation=${brand.docsUrl}"} \
            --config.label ${lib.escapeShellArg "org.opencontainers.image.description=${record.description}"}
          umoci gc --layout $out
        '';

      # The boot-loop arms (#5488): the base image, changed by a module, and
      # booted many times by tests/boot-loop.nix. Not published.
      #   plain      the base image as CI publishes it.
      #   unpatched  plain with nixpkgs' plymouth, without
      #              patches/plymouth-nonblocking-input-read.patch.
      #   debug      plain with sysrq and every kernel message on the
      #              console, for task dumps of a stall.
      bootLoopArms = {
        plain = { };
        unpatched =
          { config, lib, ... }:
          {
            boot.plymouth.package = lib.mkForce (
              pkgs.plymouth.override { systemd = config.boot.initrd.systemd.package; }
            );
          };
        debug = {
          boot.kernelParams = [
            "sysrq_always_enabled"
            # NixOS adds its own loglevel=4 (boot.consoleLogLevel), which can
            # win over a loglevel= here and hid the sysrq dumps (run
            # 47509716712).
            "ignore_loglevel"
            "printk.devkmsg=on"
          ];
        };
      };
      bootLoopImage =
        arm:
        imageOf "base-loop-${arm}" ((mkSystem "base").extendModules { modules = [ bootLoopArms.${arm} ]; });

      mkSystem = mkSystemWith brand;
      mkSystemWith =
        brand: flavor:
        lib.nixosSystem {
          modules = [
            bootcModule
            "${ice}/modules/icefish-base.nix"
            "${ice}/modules/medium-live.nix"
            {
              nixpkgs.hostPlatform = system;
              icefish.flavor = flavor;
              icefish.version = build.version;
              icefish.brand = brand;
              icefish.updatePolicy.publicKeyFile = lib.mkDefault brand.updatePublicKey;
              icefish.flatpaks = flatpaksOf flavor;
              icefish.flatparkRemote = flatparkOf flavor;
              icefish.flatpakrepoPin = ./build_scripts/lib/flatpakrepo-pin.sh;
              # The installer medium's payload, for desktops whose frontend
              # is packaged so far (icefish#3).
              icefish.medium.payload = self.packages.${system}."medium-payload-${flavor}" or null;
              icefish.medium.source = tunaos;
              # The shared runtime contract checkers, from this tree.
              icefish.desktopContract = ./build_scripts/checks/verify-desktop-experience.sh;
              icefish.brandingContract = brandingContract;
              icefish.baseContract = ./build_scripts/checks/verify-base-contract.sh;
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
        # The GPU job points QEMU's EGL at this Mesa inside its container, and
        # pushes and signs with this skopeo and cosign, and makes its SBOM with
        # this syft and jq: all from the locked nixpkgs, not from the channel
        # of the day (tunaOS#5489).
        inherit (pkgs)
          mesa
          skopeo
          cosign
          syft
          jq
          ;
        remora = pkgs.callPackage "${ice}/pkgs/remora.nix" { };
        fishermand = pkgs.callPackage "${ice}/pkgs/fishermand.nix" {
          src = fishermandSrc;
          rev = medium.fisherman_ref;
          patches = lib.optionals (builtins.pathExists ./installer-medium/daemon/patches) (
            lib.filesystem.listFilesRecursive ./installer-medium/daemon/patches
          );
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
          inherit (brand) projectName;
          frontend = self.packages.${system}.gnome-setup;
        };
        uupd = pkgs.callPackage "${ice}/pkgs/uupd.nix" { };
        tuna-desktop = pkgs.callPackage "${ice}/pkgs/tuna-desktop.nix" { };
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
                flatpaks = flatpaksOf name;
                flatparkRemote = flatparkOf name;
                flatpakrepoPin = ./build_scripts/lib/flatpakrepo-pin.sh;
                inherit (f) session;
                inherit (build) version;
                inherit brand brandingContract;
                desktopContract = ./build_scripts/checks/verify-desktop-experience.sh;
                baseContract = ./build_scripts/checks/verify-base-contract.sh;

                # Same payload and source as mkSystemWith, so the AppArmor
                # gate in install-boot.nix runs (tunaOS#5487).
                payload = self.packages.${system}."medium-payload-${name}" or null;
                mediumSource = tunaos;
                atspiDump = ./scripts/installer-e2e/atspi_dump_guest.py;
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
                inherit brand build;
              }
            )
          )
        ) flavors
        # boot-loop-<arm>: the base image of that arm, installed once and
        # booted many times; counts the switch-root stalls of #5488.
        // lib.mapAttrs' (
          arm: _:
          lib.nameValuePair "boot-loop-${arm}" (
            pkgs.testers.runNixOSTest (
              import "${ice}/tests/boot-loop.nix" {
                inherit arm brand;
                image = bootLoopImage arm;
              }
            )
          )
        ) bootLoopArms
        // {
          # A fork rebrands by editing tunaos.toml only: evaluate the base
          # system with another project and image name, and check that
          # os-release, the hostname, image-info.json and the first-boot
          # greeting follow. Evaluation only; nothing is built.
          brand-follows-config =
            let
              acmeConfig = lib.recursiveUpdate config {
                project = {
                  name = "Acme OS";
                  id = "acmeos";
                  website = "https://acme.example";
                  docs_url = "https://acme.example/docs";
                };
                defaults.branding.homepage = "https://acme.example/home";
              };
              acmeRecord = record // {
                id = "frostfish";
                image = "registry.example/acme/frostfish";
              };
              acmeBrand = brandOf (
                acmeConfig
                // {
                  sibling_images = map (
                    s: if s.path or null == "icefish" then acmeRecord else s
                  ) config.sibling_images;
                }
              );
              sys = (mkSystemWith acmeBrand "base").config;
              osRelease = sys.environment.etc."os-release".text;
              imageInfo = builtins.fromJSON sys.environment.etc."ublue-os/image-info.json".text;
              has = needle: lib.hasInfix needle osRelease;
              checks = {
                "NAME" = has "NAME=\"Frostfish\"" || has "NAME=Frostfish";
                "VENDOR_NAME" = has "Acme OS";
                "identity file" = sys.environment.etc ? "acmeos/identity-config.env";
                "VARIANT_ID" = has "VARIANT_ID=frostfish" || has "VARIANT_ID=\"frostfish\"";
                "HOME_URL" = has "https://acme.example/home";
                "hostname" = sys.networking.hostName == "frostfish";
                "image-ref" = imageInfo.image-ref == "ostree-image-signed:docker://registry.example/acme/frostfish";
                "image-vendor" = imageInfo.image-vendor == "acme";
                "no update key of ours" = sys.icefish.updatePolicy.publicKeyFile == null;
                "first-boot greeting" = lib.hasInfix "Frostfish" sys.systemd.services."frostfish-firstboot".script;
              };
              failed = lib.attrNames (lib.filterAttrs (_: ok: !ok) checks);
            in
            assert lib.assertMsg (failed == [ ])
              "brand-follows-config: ${lib.concatStringsSep ", " failed} did not follow tunaos.toml:\n${osRelease}";
            pkgs.runCommand "brand-follows-config" { }
              "echo ${lib.escapeShellArg (lib.concatStringsSep " " (lib.attrNames checks))} > $out";
          # The update signature policy (#5491), against a registry on
          # loopback and a throwaway key: what the option renders accepts an
          # image that the key signed, and refuses an unsigned one and one
          # that another key signed. An image whose owner has no key file
          # gets no signature rule.
          update-signature-policy =
            let
              image = "localhost:5000/${brand.id}";
              testKeys = pkgs.runCommand "update-signature-test-keys" { nativeBuildInputs = [ pkgs.cosign ]; } ''
                export HOME=$TMPDIR COSIGN_PASSWORD=
                mkdir $out
                cd $out
                cosign generate-key-pair --output-key-prefix signer
                cosign generate-key-pair --output-key-prefix stranger
              '';
              sys =
                ((mkSystemWith (brand // { inherit image; }) "base").extendModules {
                  modules = [ { icefish.updatePolicy.publicKeyFile = "${testKeys}/signer.pub"; } ];
                }).config;
              # The same brand under an owner with no icefish/keys file.
              keyless =
                (mkSystemWith (brandOf (
                  config
                  // {
                    sibling_images = map (
                      s: if s.path or null == "icefish" then s // { image = "localhost/nokey/${s.id}"; } else s
                    ) config.sibling_images;
                  }
                )) "base").config;
              keyFile = "pki/containers/${brand.id}.pub";
              registriesFile = "containers/registries.d/${brand.id}.yaml";
            in
            assert lib.assertMsg (
              !lib.hasInfix "sigstoreSigned" (builtins.toJSON keyless.virtualisation.containers.policy)
              && !(keyless.environment.etc ? ${keyFile})
              && !(keyless.environment.etc ? ${registriesFile})
            ) "update-signature-policy: the policy is on without a public key";
            pkgs.runCommand "update-signature-policy"
              {
                nativeBuildInputs = with pkgs; [
                  cosign
                  curl
                  distribution
                  jq
                  skopeo
                  umoci
                ];
              }
              ''
                export HOME=$TMPDIR COSIGN_PASSWORD= OTEL_TRACES_EXPORTER=none
                cd $TMPDIR
                fail() { echo "update-signature-policy: $*" >&2; exit 1; }

                if grep -q sigstoreSigned ${keyless.environment.etc."containers/policy.json".source}; then
                  fail "the policy.json without a key has a signature rule"
                fi

                # The policy and registries.d of the system, as rendered. The
                # sandbox has no /etc, so keyPath alone moves to the store.
                rendered=${sys.environment.etc."containers/policy.json".source}
                cmp ${sys.environment.etc.${keyFile}.source} ${testKeys}/signer.pub
                jq -e --arg scope ${image} --arg key /etc/${keyFile} \
                  '.transports.docker[$scope][0].keyPath == $key' $rendered >/dev/null \
                  || fail "policy.json does not name /etc/${keyFile} for ${image}"
                jq --arg key ${testKeys}/signer.pub \
                  '.transports.docker |= map_values(map(.keyPath = $key))' $rendered > policy.json
                install -D ${sys.environment.etc.${registriesFile}.source} registries.d/${brand.id}.yaml

                printf '%s\n' 'version: 0.1' 'storage:' '  filesystem:' "    rootdirectory: $TMPDIR/registry" \
                  'http:' '  addr: localhost:5000' > registry.yml
                registry serve registry.yml > registry.log 2>&1 &
                curl --silent --fail --retry 30 --retry-delay 1 --retry-connrefused \
                  http://localhost:5000/v2/ >/dev/null || { cat registry.log; fail "no registry"; }

                # One image per case, told apart by a label: a signature
                # belongs to a digest.
                umoci init --layout images
                push() {
                  umoci new --image images:"$1"
                  umoci config --image images:"$1" --config.label case="$1"
                  skopeo --insecure-policy --tmpdir $TMPDIR copy --dest-tls-verify=false \
                    --digestfile "$1.digest" oci:images:"$1" docker://"$2:$1"
                }
                # The attached .sig signature, which containers/image reads,
                # without a transparency log or a signing service.
                sign() {
                  cosign sign --yes --key ${testKeys}/"$1".key \
                    --new-bundle-format=false --use-signing-config=false --tlog-upload=false \
                    --allow-http-registry "${image}@$(cat "$2.digest")"
                }
                pull() {
                  skopeo --policy policy.json --registries.d "$PWD/registries.d" --tmpdir $TMPDIR \
                    copy --src-tls-verify=false docker://"$1" dir:"$(mktemp -d)" > pull.log 2>&1
                }
                accepts() {
                  pull "$1" || { cat pull.log; fail "refused $1"; }
                }
                # $2: what the refusal must say, so that a network or registry
                # error does not pass for one.
                refuses() {
                  if pull "$1"; then fail "accepted $1"; fi
                  cat pull.log
                  grep -q "Source image rejected: .*$2" pull.log || fail "$1 failed for another reason"
                }

                push signed ${image}
                push unsigned ${image}
                push stranger ${image}
                push other localhost:5000/other
                sign signer signed
                sign stranger stranger

                accepts ${image}:signed
                refuses ${image}:unsigned "no signature exists"
                refuses ${image}:stranger "cryptographic signature verification failed"
                accepts localhost:5000/other:other

                touch $out
              '';
          # The same policy on an installed machine: under it, `bootc upgrade`
          # accepts a signed image and refuses an unsigned one
          # (tests/update-signature.nix).
          base-update-signature = pkgs.testers.runNixOSTest (
            import "${ice}/tests/update-signature.nix" {
              nixos-bootc = bootcInput;
              brand = brand // {
                image = "registry:5000/${brand.id}";
              };
              inherit (build) version;
            }
          );
          # A LUKS2 root unlocks from a TPM2 token in the systemd initrd, with
          # no passphrase (tests/tpm2-unlock.nix, #5486). The machine takes
          # its initrd settings from the published gnome flavor.
          icefish-tpm2-unlock = pkgs.testers.runNixOSTest (
            import "${ice}/tests/tpm2-unlock.nix" { icefish = self.nixosConfigurations.gnome.config; }
          );
        }
        // lib.optionalAttrs (flavors ? niri) {
          # niri needs a render node to draw: CI runs this on tuna-iso-gpu.
          niri-install-boot-gl = pkgs.testers.runNixOSTest (
            import "${ice}/tests/install-boot.nix" {
              nixos-bootc = bootcInput;
              flavor = "niri";
              flavorModules = flavors.niri.modules;
              flatpaks = flatpaksOf "niri";
              flatparkRemote = flatparkOf "niri";
              flatpakrepoPin = ./build_scripts/lib/flatpakrepo-pin.sh;
              inherit (flavors.niri) session;
              inherit (build) version;
              inherit brand brandingContract;
              desktopContract = ./build_scripts/checks/verify-desktop-experience.sh;
              baseContract = ./build_scripts/checks/verify-base-contract.sh;
              gl = true;
            }
          );
        };

      formatter.${system} = pkgs.nixfmt-tree;
    };
}
