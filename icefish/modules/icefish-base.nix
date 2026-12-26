# The TunaOS base contract, expressed as a NixOS module.
#
# This is the NixOS counterpart of what Containerfile.<distro> and the
# numbered build_scripts do on the other tunaOS bases: bootc wiring,
# branding, the shared userland (flatpak, podman, distrobox, brew), remora
# and uupd.
{
  config,
  lib,
  pkgs,
  ...
}:

let
  cfg = config.icefish;
  # Every name, URL and asset of the brand. flake.nix fills it from
  # tunaos.toml ([project], [defaults.branding] and the sibling record), so a
  # fork rebrands by editing that file only.
  brand = cfg.brand;
  remora = pkgs.callPackage ../pkgs/remora.nix { };
  uupd = pkgs.callPackage ../pkgs/uupd.nix { };

  # The .flatpakrepo files of the remotes the image registers.
  flathubRepo = pkgs.fetchurl {
    url = "https://dl.flathub.org/repo/flathub.flatpakrepo";
    sha256 = "3371dd250e61d9e1633630073fefda153cd4426f72f4afa0c3373ae2e8fea03a";
  };
  # The build fails unless the FlatPark descriptor embeds the pinned key, and
  # drops any other key from it, as on the other bases. Read it only when
  # cfg.flatparkRemote is set.
  flatparkRepo =
    let
      descriptor = pkgs.fetchurl {
        url = cfg.flatparkRemote.url;
        sha256 = "dd4120b471e1cb8d6136fa9ce6134b9fed64c02c2276400489afe832e22b24ba";
      };
    in
    pkgs.runCommand "flatpark.flatpakrepo" { nativeBuildInputs = [ pkgs.gnupg ]; } ''
      cp ${descriptor} repo
      chmod u+w repo
      bash ${cfg.flatpakrepoPin} repo ${cfg.flatparkRemote.gpg_fingerprint}
      cp repo $out
    '';

  imageInfo = builtins.toJSON {
    image-name = brand.id;
    image-flavor = cfg.flavor;
    image-vendor = brand.vendor;
    image-ref = "ostree-image-signed:docker://${brand.image}";
    image-tag = cfg.flavor;
    base-image-name = "nixos";
  };

  # The boot splash of the brand: a theme directory of tunaOS system_files.
  # Its .plymouth file names /usr/share/plymouth/themes; NixOS keeps themes
  # in /etc/plymouth/themes, on the root and in the initrd.
  plymouthTheme = pkgs.runCommand "plymouth-theme-${brand.plymouth}" { } ''
    mkdir -p $out/share/plymouth/themes
    cp -r ${brand.assets.plymouthTheme} $out/share/plymouth/themes/${brand.plymouth}
    chmod -R u+w $out
    sed -i 's,/usr/share/plymouth/themes,/etc/plymouth/themes,g' \
      $out/share/plymouth/themes/${brand.plymouth}/*.plymouth \
      $out/share/plymouth/themes/${brand.plymouth}/*.script
  '';

  # The wallpaper and the logo, at the paths the other bases use.
  brandAssets = pkgs.runCommand "${brand.projectId}-brand-assets" { } ''
    install -Dm0644 ${brand.assets.wallpaper} $out/share/backgrounds/${brand.projectId}/${brand.id}.jpg
    install -Dm0644 ${brand.assets.logo} $out/share/pixmaps/${brand.projectId}.svg
    install -Dm0644 ${brand.assets.logo} $out/share/icons/hicolor/scalable/apps/${brand.projectId}.svg
  '';
  wallpaperUri = "file://${cfg.wallpaper}";

  # The update signature policy (#5491), when a public key is set. The scope is
  # the brand's own image, not its whole namespace: other images there have
  # only keyless signatures, and podman would refuse them.
  updateKey = cfg.updatePolicy.publicKeyFile;
  updateKeyPath = "pki/containers/${brand.id}.pub";
in
{
  options.icefish.flavor = lib.mkOption {
    type = lib.types.str;
    default = "base";
    description = "Flavor this system is built as (base, gnome, kde, ...).";
  };

  options.icefish.version = lib.mkOption {
    type = lib.types.strMatching "[a-z0-9._-]+";
    description = ''
      Version of this build: IMAGE_VERSION in os-release and the version that
      `bootc status` shows. flake.nix sets it from the commit's date and hash.
      No default, so that a build without one fails instead of shipping a
      version that never changes (#5981).
    '';
  };

  # The installed wallpaper, for the desktop modules that set it themselves
  # (GNOME takes it from the overrides below).
  options.icefish.wallpaper = lib.mkOption {
    type = lib.types.str;
    readOnly = true;
    default = "${brandAssets}/share/backgrounds/${brand.projectId}/${brand.id}.jpg";
    description = "Store path of the brand's wallpaper (tunaos.toml, flake.nix brandOf).";
  };

  options.icefish.brand = lib.mkOption {
    type = lib.types.attrs;
    description = ''
      The brand, from tunaos.toml (flake.nix `brandOf`): name and id of the
      image, project name, id, URLs and usage-report endpoint, the image
      reference, accent colours, the plymouth theme, and the asset paths
      (plymouthTheme, wallpaper, logo, plasma, niri, identityEnv).
    '';
  };

  options.icefish.updatePolicy.publicKeyFile = lib.mkOption {
    type = lib.types.nullOr lib.types.path;
    default = null;
    description = ''
      Public cosign key that the brand's image must be signed with: policy.json
      then refuses an update, or a pull, of that image without such a
      signature. flake.nix sets it from icefish/keys/<owner of the image>.pub.
      Do not add or change a key before the published images carry a matching
      key-based signature (a keyless one does not count): that stops updates on
      every machine. Null leaves policy.json as NixOS ships it, which asks for
      no signature.
    '';
  };

  options.icefish.desktopContract = lib.mkOption {
    type = lib.types.nullOr lib.types.path;
    default = null;
    description = ''
      The shared runtime contract checker
      (build_scripts/checks/verify-desktop-experience.sh), installed as
      /etc/<projectId>/verify-desktop-experience. flake.nix sets it from the
      source tree, so this image runs the same checker as every other base.
      Null installs none.
    '';
  };

  options.icefish.brandingContract = lib.mkOption {
    type = lib.types.nullOr lib.types.path;
    default = null;
    description = ''
      The shared branding checker (build_scripts/checks/verify-branding.sh)
      with its runtime helpers in the same directory, installed as
      /etc/<projectId>/verify-branding. Null installs none.
    '';
  };

  options.icefish.baseContract = lib.mkOption {
    type = lib.types.nullOr lib.types.path;
    default = null;
    description = ''
      The shared base contract checker
      (build_scripts/checks/verify-base-contract.sh), installed as
      /etc/<projectId>/verify-base-contract. Null installs none.
    '';
  };

  options.icefish.flatpaks = lib.mkOption {
    type = lib.types.listOf (
      lib.types.submodule {
        options = {
          id = lib.mkOption { type = lib.types.str; };
          branch = lib.mkOption { type = lib.types.str; };
        };
      }
    );
    default = [ ];
    description = ''
      Flatpak apps that the first boot with a network installs.
      flake.nix sets them from tunaos.toml [flatpak_preinstall].
    '';
  };

  options.icefish.flatparkRemote = lib.mkOption {
    type = lib.types.nullOr (
      lib.types.submodule {
        options = {
          url = lib.mkOption { type = lib.types.str; };
          gpg_fingerprint = lib.mkOption { type = lib.types.str; };
        };
      }
    );
    default = null;
    description = ''
      The FlatPark remote: its .flatpakrepo URL and the fingerprint of the one
      key to trust. flake.nix sets it from tunaos.toml
      [flatpak_remotes.flatpark]. Null registers none.
    '';
  };

  options.icefish.flatpakrepoPin = lib.mkOption {
    type = lib.types.nullOr lib.types.path;
    default = null;
    description = ''
      The shared key pin (build_scripts/lib/flatpakrepo-pin.sh), needed with
      flatparkRemote.
    '';
  };

  config = {
    # ── bootc: sealed composefs image, updated only by bootc/uupd ────────────
    boot.bootc.enable = true;
    system.image.id = brand.id;
    system.image.version = cfg.version;
    nix.enable = false;
    system.switch.enable = false;

    # Persistent /etc, as on every other tunaOS base: bootc bind-mounts it
    # from the deployment's state directory and carries local changes to the
    # next image with its etc-merge on upgrade. nixos-bootc's default is a
    # transient /etc with userborn's password files in /var/lib/nixos, but
    # then /etc/passwd is a symlink and shadow opens it with O_NOFOLLOW
    # (shadow lib/commonio.c), so useradd, and every user-creation path
    # built on it (accountsservice, GNOME Initial Setup), fails with
    # "useradd: cannot open /etc/passwd".
    boot.bootc.setupRoot.settings.etc.mount = "bind";
    services.userborn.enable = true;
    services.openssh.hostKeys = [
      {
        path = "/var/lib/ssh/ssh_host_ed25519_key";
        type = "ed25519";
      }
    ];

    # The root is a transient overlay of the image: only /var survives a
    # reboot. Lay out the same aliases tunaOS's ostree-layout.sh gives every
    # other base (home -> var/home, root -> var/roothome, ...), so user data
    # is not wiped on reboot. bootc-root-setup has bind-mounted /sysroot/var
    # by the time this runs, before switch-root.
    #
    # The machine ID lives in /var for the same reason: nixos-bootc's default
    # is an empty /etc/machine-id, which gives a new ID on every boot.
    boot.initrd.systemd.services."${brand.id}-state-layout" = {
      description = "Link persistent paths of the transient root into /var";
      after = [ "bootc-root-setup.service" ];
      requires = [ "bootc-root-setup.service" ];
      before = [
        "initrd-root-fs.target"
        "initrd-find-nixos-closure.service"
        "initrd-find-etc.service"
      ];
      requiredBy = [ "initrd-root-fs.target" ];
      unitConfig.DefaultDependencies = false;
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
      };
      script = ''
        set -eu
        r=/sysroot
        link() {
          # $1: path in the root, $2: target relative to the root's /
          mkdir -p "$r/$2"
          if [ -L "$r/$1" ]; then return 0; fi
          if [ -d "$r/$1" ]; then rmdir "$r/$1"; fi
          ln -s "$3" "$r/$1"
        }
        link home var/home var/home
        link root var/roothome var/roothome
        link opt var/opt var/opt
        link srv var/srv var/srv
        link mnt var/mnt var/mnt
        chmod 0700 "$r/var/roothome"

        id="$r/var/lib/${brand.id}/machine-id"
        if [ ! -s "$id" ]; then
          mkdir -p "''${id%/*}"
          tr -d '-' < /proc/sys/kernel/random/uuid > "$id.tmp"
          mv "$id.tmp" "$id"
        fi
      '';
    };
    environment.etc.machine-id = lib.mkForce {
      source = "/var/lib/${brand.id}/machine-id";
      mode = "symlink";
    };

    # ── First account ────────────────────────────────────────────────────────
    # A published image declares no users, and none of the greeters can make
    # one: NixOS's gdm.nix stamps /run/gdm/gdm.ran-initial-setup so GNOME
    # Initial Setup never runs in GDM, and SDDM, cosmic-greeter, LightDM and
    # regreet only log in. Without this, a fresh install had no way in.
    # On the first boot with no regular user, ask on tty1 for an account
    # (in wheel, so it can use sudo) before the display manager starts.
    # Below mkDefault: the NixOS test framework sets the node name with
    # mkDefault, and anyone's own flake should win too.
    networking.hostName = lib.mkOverride 1100 brand.id;
    systemd.services."${brand.id}-firstboot" = {
      description = "Create the first user account";
      wantedBy = [ "multi-user.target" ];
      before = [
        "display-manager.service"
        "getty@tty1.service"
      ];
      after = [
        "systemd-user-sessions.service"
        "userborn.service"
      ];
      unitConfig.ConditionPathExists = "!/var/lib/${brand.id}/firstboot-done";
      path = with pkgs; [
        shadow
        coreutils
        gawk
        kbd
      ];
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
        StandardInput = "tty";
        StandardOutput = "tty";
        # read -p writes its prompt to stderr: it must reach the tty too.
        StandardError = "tty";
        TTYPath = "/dev/tty1";
        TTYReset = true;
        TTYVHangup = true;
        TTYVTDisallocate = true;
        # Plymouth holds tty1 until something tells it to quit.
        ExecStartPre = "-${config.boot.plymouth.package}/bin/plymouth quit";
      };
      script = ''
        done=/var/lib/${brand.id}/firstboot-done
        mkdir -p /var/lib/${brand.id}
        if awk -F: '$3 >= 1000 && $3 < 60000 { found = 1 } END { exit !found }' /etc/passwd; then
          touch "$done"
          exit 0
        fi
        chvt 1 || true
        # Clear the screen. (clear(1) is ncurses, not on this unit's path:
        # under set -e the missing command ended the unit before the prompt.)
        printf '\033[H\033[2J'
        printf '\n  Welcome to %s.\n\n  Create your account. It can use sudo.\n\n' ${lib.escapeShellArg brand.name}
        while :; do
          read -r -p "  Username: " user
          case "$user" in
            "" | *[!a-z0-9_-]* | [0-9-]*) echo "  Use lowercase letters, digits, - and _; start with a letter." ; continue ;;
          esac
          if id -u "$user" >/dev/null 2>&1; then echo "  $user exists."; continue; fi
          [ "''${#user}" -le 32 ] || { echo "  At most 32 characters."; continue; }
          break
        done
        while :; do
          read -r -s -p "  Password: " pw1; echo
          read -r -s -p "  Password again: " pw2; echo
          [ -n "$pw1" ] || { echo "  The password is empty."; continue; }
          [ "$pw1" = "$pw2" ] || { echo "  The passwords differ."; continue; }
          break
        done
        useradd -m -G wheel,networkmanager,video,audio -s /run/current-system/sw/bin/bash "$user"
        printf '%s:%s\n' "$user" "$pw1" | chpasswd
        touch "$done"
        printf '\n  Account %s created. Starting the desktop.\n' "$user"
        sleep 2
      '';
    };

    # ── Branding (90-image-info.sh equivalent) ───────────────────────────────
    # ID stays "nixos", as other bases keep their upstream ID; the image's
    # name goes in NAME and VARIANT_ID, and the project's in the vendor and
    # URL fields, as 90-image-info.sh writes them.
    system.nixos = {
      distroName = brand.name;
      vendorId = brand.projectId;
      vendorName = brand.projectName;
      variant_id = brand.id;
      variantName = cfg.flavor;
      extraOSReleaseArgs = {
        HOME_URL = brand.homeUrl;
        DOCUMENTATION_URL = brand.documentationUrl;
        SUPPORT_URL = brand.supportUrl;
        BUG_REPORT_URL = brand.bugReportUrl;
        LOGO = brand.projectId;
        CPE_NAME = "cpe:/o:${brand.cpeVendor}:${brand.id}-${brand.projectId}";
      };
    };
    environment.etc."ublue-os/image-info.json".text = imageInfo;
    # The identity adapter of the other bases (build_scripts/lib/identity.env,
    # generated from tunaos.toml): project name and id, URLs, and the
    # usage-report endpoint, at the same path.
    environment.etc."${brand.projectId}/identity-config.env".source = brand.assets.identityEnv;
    # Other bases ship these under /usr/share. The image's /usr is nearly
    # empty on NixOS, so expose them there from /etc on the transient root.
    systemd.tmpfiles.rules = [
      "d /usr/share 0755 root root -"
      "L+ /usr/share/ublue-os - - - - /etc/ublue-os"
      "L+ /usr/share/${brand.projectId} - - - - /etc/${brand.projectId}"
    ];

    # plymouthd reads tty input with a blocking read() after a poll. systemd
    # reads or flushes the same tty when it queries the console size after
    # switch-root, so the read could wait for a key press. While it waited,
    # plymouthd stopped draining /dev/console (it holds it with TIOCCONS),
    # PID 1 blocked in redirected_tty_write and the boot stopped, about one
    # boot in 40 in CI (tunaOS#5488; sysrq-t in run 47514549526). The patch
    # makes that read non-blocking. The default package, patched.
    boot.plymouth.package =
      (pkgs.plymouth.override { systemd = config.boot.initrd.systemd.package; }).overrideAttrs
        (old: {
          patches = (old.patches or [ ]) ++ [ ../patches/plymouth-nonblocking-input-read.patch ];
        });
    boot.plymouth.themePackages = [ plymouthTheme ];
    boot.plymouth.theme = brand.plymouth;

    # GNOME reads these where it runs; other desktops ignore them.
    services.desktopManager.gnome.extraGSettingsOverrides = ''
      [org.gnome.desktop.background]
      picture-uri='${wallpaperUri}'
      picture-uri-dark='${wallpaperUri}'

      [org.gnome.desktop.screensaver]
      picture-uri='${wallpaperUri}'
      ${lib.optionalString (brand.gnomeAccent != null) ''

        [org.gnome.desktop.interface]
        accent-color='${brand.gnomeAccent}'
      ''}
    '';

    # A distribution image boots on hardware nobody listed: carry the broad
    # initrd driver set NixOS uses for its own installer images. Without it
    # the initrd had ahci/nvme/xhci but no virtio_blk/virtio_pci, so every
    # VM with a virtio disk (GNOME Boxes, virt-manager, Proxmox) stopped at
    # "Timed out waiting for device /dev/gpt-auto-root" in emergency mode.
    # The instrumented NixOS VM test hid it: qemu-vm.nix adds virtio itself.
    hardware.enableAllHardware = true;

    # ── Shared userland (Containerfile.arch base package list equivalent) ────
    boot.plymouth.enable = true;
    hardware.enableRedistributableFirmware = true;
    hardware.bluetooth.enable = true;
    networking.networkmanager.enable = true;
    i18n.defaultLocale = "en_US.UTF-8";
    time.timeZone = lib.mkDefault "UTC";

    services.pipewire = {
      enable = true;
      alsa.enable = true;
      pulse.enable = true;
      wireplumber.enable = true;
    };
    services.fwupd.enable = true;
    services.power-profiles-daemon.enable = true;
    services.tailscale.enable = true;

    services.flatpak.enable = true;
    # Flatpak requires portals; desktop modules add their own backend.
    xdg.portal = {
      enable = true;
      extraPortals = lib.mkDefault [ pkgs.xdg-desktop-portal-gtk ];
      config.common.default = lib.mkDefault "*";
    };
    # Flathub as a static remote, the way tunaOS ships its own remote
    # (/etc/flatpak/remotes.d). No first-boot download, so it works offline.
    environment.etc."flatpak/remotes.d/flathub.flatpakrepo".source = flathubRepo;

    # FlatPark, where the project's own apps are (tunaOS#4115).
    environment.etc."flatpak/remotes.d/flatpark.flatpakrepo" = lib.mkIf (cfg.flatparkRemote != null) {
      source = flatparkRepo;
    };

    # The remotes above, for the shared branding check (flatpak.remotes), at
    # the path the other bases use: /usr/share/<projectId> links here.
    environment.etc."${brand.projectId}/flatpak-remotes.expected".source =
      pkgs.runCommand "flatpak-remotes.expected" { }
        ''
          bash ${./flatpak-remotes-expected.sh} flathub=${flathubRepo} \
            ${lib.optionalString (cfg.flatparkRemote != null) "flatpark=${flatparkRepo}"} >$out
        '';

    # The default apps, a browser and an app store among them (#5980). The
    # declarations have the form that build_scripts/desktop/flatpak-preinstall.sh
    # writes. An app that the user removes is not installed again.
    environment.etc."flatpak/preinstall.d/${brand.projectId}-${cfg.flavor}.preinstall" =
      lib.mkIf (cfg.flatpaks != [ ])
        {
          text = lib.concatMapStringsSep "\n" (app: ''
            [Flatpak Preinstall ${app.id}]
            Branch=${app.branch}
            IsRuntime=false
          '') cfg.flatpaks;
        };
    # nixpkgs' flatpak has the command and no unit that runs it. This is the
    # unit that the other bases take from projectbluefin/common, except for the
    # retry. Without a connection `flatpak preinstall` prints "Nothing to do."
    # and exits 0 (measured with 1.18.4), so that unit's Restart=on-failure
    # does not start it again. Here an unreachable Flathub is a failure, and
    # the unit tries until there is a connection: often the user joins a Wi-Fi
    # network only after the first login.
    systemd.services.flatpak-preinstall = lib.mkIf (cfg.flatpaks != [ ]) {
      description = "Preinstall Flatpaks";
      documentation = [ "man:flatpak-preinstall(1)" ];
      wantedBy = [ "multi-user.target" ];
      # Without default dependencies the target does not wait for the download.
      unitConfig = {
        DefaultDependencies = false;
        StartLimitIntervalSec = 0;
      };
      requires = [ "sysinit.target" ];
      wants = [ "network-online.target" ];
      after = [
        "sysinit.target"
        "basic.target"
        "network-online.target"
      ];
      conflicts = [ "shutdown.target" ];
      before = [ "shutdown.target" ];
      serviceConfig = {
        Type = "oneshot";
        ExecStartPre =
          map
            (
              url:
              "${pkgs.curl}/bin/curl --fail --silent --show-error --location --max-time 20 --output /dev/null ${url}"
            )
            (
              [ "https://dl.flathub.org/repo/flathub.flatpakrepo" ]
              ++ lib.optional (cfg.flatparkRemote != null) cfg.flatparkRemote.url
            );
        ExecStart = "${config.services.flatpak.package}/bin/flatpak preinstall -y";
        RemainAfterExit = true;
        Restart = "on-failure";
        # 30 s at first, then longer, up to 5 minutes.
        RestartSec = 30;
        RestartSteps = 5;
        RestartMaxDelaySec = 300;
        Nice = 10;
        IOSchedulingClass = "idle";
      };
    };

    virtualisation.podman.enable = true;

    # ── Update signatures (off unless a key is set) ──────────────────────────
    virtualisation.containers.policy = lib.mkIf (updateKey != null) {
      default = [ { type = "insecureAcceptAnything"; } ];
      transports = {
        docker.${brand.image} = [
          {
            type = "sigstoreSigned";
            keyPath = "/etc/${updateKeyPath}";
            signedIdentity.type = "matchRepository";
          }
        ];
        docker-daemon."" = [ { type = "insecureAcceptAnything"; } ];
      };
    };
    environment.etc.${updateKeyPath} = lib.mkIf (updateKey != null) { source = updateKey; };
    # Without this the container stack does not look for the signature.
    environment.etc."containers/registries.d/${brand.id}.yaml" = lib.mkIf (updateKey != null) {
      text = builtins.toJSON { docker.${brand.image}.use-sigstore-attachments = true; };
    };
    # Homebrew's bottles expect an FHS dynamic loader.
    programs.nix-ld.enable = true;

    environment.systemPackages = with pkgs; [
      brandAssets
      remora
      uupd
      distrobox
      skopeo
      buildah
      fastfetch
      just
      git
      curl
      jq
      unzip
      less
      usbutils
      wl-clipboard
      yq-go
      glow
      gum
      fzf
    ];

    # ── uupd (install-uupd.sh equivalent) ────────────────────────────────────
    systemd.packages = [ uupd ];
    systemd.timers.uupd.wantedBy = [ "timers.target" ];

    # remora's build-time stamp, as install-remora.sh writes it.
    environment.etc."${brand.projectId}/experience-contracts/remora".text = ''
      version=${remora.version}
      validated_at_build=true
    '';

    # The shared tunaOS runtime contract, shipped unchanged so each desktop's
    # test measures how much of it holds on a non-FHS base. It is the file in
    # build_scripts/checks, not a copy: a copy kept the checker from before
    # its non-FHS path resolution (tunaOS#5242).
    environment.etc."${brand.projectId}/verify-desktop-experience" = lib.mkIf (
      cfg.desktopContract != null
    ) { source = cfg.desktopContract; };
    environment.etc."${brand.projectId}/verify-branding" = lib.mkIf (cfg.brandingContract != null) {
      source = cfg.brandingContract;
    };
    environment.etc."${brand.projectId}/verify-base-contract" = lib.mkIf (cfg.baseContract != null) {
      source = cfg.baseContract;
    };

    system.stateVersion = "26.05";
  };
}
