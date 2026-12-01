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
  remora = pkgs.callPackage ../pkgs/remora.nix { };
  uupd = pkgs.callPackage ../pkgs/uupd.nix { };

  imageInfo = builtins.toJSON {
    image-name = "icefish";
    image-flavor = cfg.flavor;
    image-vendor = "tuna-os";
    image-ref = "ostree-image-signed:docker://ghcr.io/tuna-os/icefish";
    image-tag = cfg.flavor;
    base-image-name = "nixos";
  };
in
{
  options.icefish.flavor = lib.mkOption {
    type = lib.types.str;
    default = "base";
    description = "Icefish flavor this system is built as (base, gnome, kde, ...).";
  };

  config = {
    # ── bootc: sealed composefs image, updated only by bootc/uupd ────────────
    boot.bootc.enable = true;
    system.image.id = "icefish";
    system.image.version = "0.1.0";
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
    boot.initrd.systemd.services.icefish-state-layout = {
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

        id="$r/var/lib/icefish/machine-id"
        if [ ! -s "$id" ]; then
          mkdir -p "''${id%/*}"
          tr -d '-' < /proc/sys/kernel/random/uuid > "$id.tmp"
          mv "$id.tmp" "$id"
        fi
      '';
    };
    environment.etc.machine-id = lib.mkForce {
      source = "/var/lib/icefish/machine-id";
      mode = "symlink";
    };

    # ── Branding (90-image-info.sh equivalent) ───────────────────────────────
    # ID stays "nixos", as other tunaOS bases keep their upstream ID; the fish
    # name goes in NAME and VARIANT_ID.
    system.nixos = {
      distroName = "Icefish";
      vendorId = "tuna-os";
      vendorName = "TunaOS";
      variant_id = "icefish";
      variantName = cfg.flavor;
    };
    environment.etc."ublue-os/image-info.json".text = imageInfo;
    # Other bases ship this under /usr/share. The image's /usr is nearly
    # empty on NixOS, so expose it there from /etc on the transient root.
    systemd.tmpfiles.rules = [
      "d /usr/share 0755 root root -"
      "L+ /usr/share/ublue-os - - - - /etc/ublue-os"
    ];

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
    };
    # Flathub as a static remote, the way tunaOS ships its own remote
    # (/etc/flatpak/remotes.d). No first-boot download, so it works offline.
    environment.etc."flatpak/remotes.d/flathub.flatpakrepo".source = pkgs.fetchurl {
      url = "https://dl.flathub.org/repo/flathub.flatpakrepo";
      sha256 = "3371dd250e61d9e1633630073fefda153cd4426f72f4afa0c3373ae2e8fea03a";
    };

    virtualisation.podman.enable = true;
    # Homebrew's bottles expect an FHS dynamic loader.
    programs.nix-ld.enable = true;

    environment.systemPackages = with pkgs; [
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
    environment.etc."tunaos/experience-contracts/remora".text = ''
      version=${remora.version}
      validated_at_build=true
    '';

    # The shared tunaOS runtime contract, shipped unchanged so each desktop's
    # test measures how much of it holds on a non-FHS base.
    environment.etc."tunaos/verify-desktop-experience".source =
      ../vendor/verify-desktop-experience.sh;

    system.stateVersion = "26.05";
  };
}
