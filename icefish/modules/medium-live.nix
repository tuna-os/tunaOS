# The TunaOS installer medium's live payload, dormant in the image.
#
# tunaOS's medium boots the installed disk image itself as a live system: a
# live boot entry adds `tunaos.live` to the kernel command line, and every
# unit of the payload has ConditionKernelCommandLine=tunaos.live. Without the
# karg (an installed system) none of it runs. This module is the NixOS form of
# installer-medium/Containerfile.live; the files come from the pinned tunaOS
# source (pkgs/medium-payload.nix). tunaOS#5291, icefish#3.
{
  config,
  lib,
  pkgs,
  ...
}:

let
  cfg = config.icefish.medium;
  root = "${cfg.payload}/root";
  initrdSystemd = config.boot.initrd.systemd.package;
  # tunaOS's 90medium-sr0 dracut module, ported to the NixOS initrd below.
  sr0Dir = "${cfg.source}/installer-medium/live/usr/lib/dracut/modules.d/90medium-sr0";
  sr0Script = pkgs.writeShellScript "medium-sr0" (builtins.readFile "${sr0Dir}/medium-sr0.sh");
  # The medium's own identifiers, read from installer-medium rather than
  # written here: the kernel argument of a live boot (the condition of its
  # units) and the frontend's autostart entry (frontends/lib.sh FE_AUTOSTART).
  liveArg = builtins.head (
    builtins.match ".*ConditionKernelCommandLine=([^[:space:]]+).*" (
      builtins.readFile "${sr0Dir}/medium-sr0@.service"
    )
  );
  autostart = builtins.head (
    builtins.match ".*FE_AUTOSTART=\"/etc/(xdg/autostart/[^[:space:]\"]+\\.desktop)\".*" (
      builtins.readFile "${cfg.source}/installer-medium/frontends/lib.sh"
    )
  );
  brandName = config.icefish.brand.name;
in
{
  options.icefish.medium.payload = lib.mkOption {
    type = lib.types.nullOr lib.types.package;
    default = null;
    description = "The medium payload of this flavor's desktop (pkgs/medium-payload.nix), or null for none.";
  };

  options.icefish.medium.source = lib.mkOption {
    type = lib.types.nullOr lib.types.path;
    default = null;
    description = "The installer-medium source the payload comes from (for the initrd's medium-sr0 module and the medium's identifiers).";
  };

  config = lib.mkIf (cfg.payload != null) {
    # Data files (applications, icons, gnome-shell extension, polkit) and units.
    environment.systemPackages = [
      # To open, check or re-key an encrypted root from the installed system.
      pkgs.cryptsetup
      cfg.payload
    ];
    systemd.packages = [ cfg.payload ];

    # The daemon is copied into the payload; the GNOME wrapper executes the
    # original frontend package's wrapped binary.
    security.apparmor.enable = true;
    security.apparmor.policies = {
      fishermand = {
        state = "enforce";
        profile = ''
          # Named: without `profile <name>` the kernel names a profile by its
          # attachment path, and `aa-exec -p fishermand` finds nothing.
          # attach_disconnected: mount(8) stats a new filesystem before it is
          # attached to the tree. Without the flag that is DENIED with name=""
          # "Failed name lookup - disconnected path", and no file rule can allow
          # it (Build Icefish run 50992678711, gnome).
          profile fishermand ${root}/usr/libexec/fishermand flags=(attach_disconnected) {
            # What the installer daemon does: partition, format, mount and copy
            # to the target, and serve varlink sockets. Checked against its
            # source at tunaos.toml's fisherman_ref: it opens unix sockets only
            # (no inet) and mounts the target below /run/fishermand.
            capability sys_admin, capability mknod, capability dac_override,
            capability dac_read_search, capability chown, capability fowner,
            capability fsetid, capability sys_rawio, capability setuid,
            capability setgid, capability sys_chroot, capability net_admin,
            capability sys_ptrace, capability kill, capability sys_resource,
            # cryptsetup locks its keys in memory, raises its priority and
            # opens keyslots through AF_ALG.
            capability ipc_lock, capability sys_nice,
            network unix, network netlink, network alg,
            # pkcheck asks polkit, systemctl asks logind.
            dbus,
            # The kernel matches resolved paths: /home, /root and /mnt are links
            # into /var here (icefish-base.nix), so rules name the /var path.
            # `/dir/**` does not match `/dir/` itself; listing needs its rule.
            / r,
            /nix/store/ r,
            /nix/store/** mrix,
            # medium-fishermand mounts the medium's pinned systemd-repart and
            # systemd-cryptenroll here and puts them on PATH.
            /run/medium-sysinstall-ext/** mrix,
            /usr/ r,
            /usr/** r,
            /proc/ r,
            /proc/** r,
            /sys/ r,
            /sys/** r,
            # The daemon looks for the ostree and bootc stores here.
            /sysroot/ r,
            /sysroot/** r,
            # efibootmgr writes the boot entry; efivarfs files are immutable.
            /sys/firmware/efi/efivars/** rw,
            capability linux_immutable,
            # k: systemd-repart locks the target disk.
            /dev/ r,
            /dev/** rwk,
            /run/ r,
            /run/** rwkl,
            /etc/ r,
            /etc/** r,
            /tmp/ r,
            /tmp/** rwk,
            # l: container storage and a target below /var/mnt hold hard links.
            /var/ r,
            /var/** rwkl,
            /boot/ r,
            /boot/** rwk,
            mount, umount, pivot_root,
            signal,
            ptrace,
          }
        '';
      };
    }
    // lib.optionalAttrs (cfg.payload.frontend.pname == "gnome-setup") {
      gnome-setup = {
        state = "enforce";
        profile = ''
          ${cfg.payload.frontend}/bin/.gnome-setup-wrapped {
            # First pass: the user's home and runtime dir, Wayland and D-Bus
            # sockets, fonts, icons and dri. As above, rules name resolved
            # paths, and a directory needs its own rule to be listed.
            network unix,
            network netlink,
            / r,
            /nix/store/ r,
            /nix/store/** mrix,
            /proc/ r,
            /proc/** r,
            /sys/ r,
            /sys/** r,
            /etc/ r,
            /etc/** r,
            /usr/ r,
            /usr/** r,
            /run/ r,
            /run/** rw,
            /run/user/*/** rwk,
            # GTK 4 lists /dev/dri at startup and opens udmabuf read-write.
            /dev/dri/ r,
            /dev/dri/** rw,
            /dev/udmabuf rw,
            /dev/null rw,
            /dev/urandom r,
            /dev/shm/ r,
            /dev/shm/** rwk,
            /tmp/ r,
            /tmp/** rwk,
            /var/ r,
            /var/** r,
            # The live user's home (medium-live-setup). l: fontconfig locks its
            # cache with a hard link.
            /var/home/*/** rwkl,
            signal,
            ptrace,
            dbus,
          }
        '';
      };
    };

    # Containerfile.live's `systemctl enable` list.
    systemd.services.medium-live-setup = {
      wantedBy = [ "graphical.target" ];
      # medium-live-setup runs an inline python3 and useradd/passwd.
      # getent picks the administrator group. Without it the script chose
      # `sudo`, useradd stopped with "group 'sudo' does not exist", and the
      # live session had no account (tunaOS run 46979279691).
      path = with pkgs; [
        python3
        shadow
        gnused
        gnugrep
        getent
        coreutils
        systemd
        # live-setup.d/40-gnome-live-settings: dconf, gsettings and runuser.
        dconf
        glib
        util-linux
      ];
    };
    # The payload's unit sets PATH to /usr/bin and the like, which a NixOS root
    # does not have. medium-fishermand runs mkdir and mount before the daemon,
    # and the daemon runs the disk tools, pkcheck and efibootmgr.
    systemd.services.fishermand.path = with pkgs; [
      bash
      btrfs-progs
      coreutils
      cryptsetup
      dosfstools
      e2fsprogs
      efibootmgr
      gawk
      gnugrep
      gnused
      gnutar
      kmod
      lvm2
      mdadm
      parted
      config.security.polkit.package
      psmisc
      shadow
      config.systemd.package
      udisks
      util-linux
      xfsprogs
      "/run/current-system/sw"
    ];
    systemd.services."medium-install-post@".path = with pkgs; [
      coreutils
      gnugrep
      util-linux
    ];
    # The medium's pinned systemd-repart and systemd-cryptenroll
    # (installer-medium/sysext) are built on Fedora: nix-ld is their loader, and
    # they dlopen() everything but libc. These are the libraries nix-ld does
    # not already offer.
    programs.nix-ld.libraries = with pkgs; [
      cryptsetup
      libcap
      libseccomp
      tpm2-tss
    ];
    systemd.services.medium-live-session-focus.wantedBy = [ "graphical.target" ];
    systemd.services.medium-e2e-ssh = {
      wantedBy = [ "multi-user.target" ];
      # The payload's unit names /usr/bin/systemctl, which a NixOS root does
      # not have: "Unable to locate executable '/usr/bin/systemctl'" (tunaOS
      # run 46979279691). sshd.service is the NixOS name.
      serviceConfig.ExecStart = [
        ""
        "-${config.systemd.package}/bin/systemctl --no-block start sshd.service"
      ];
    };

    # The installer e2e harness reaches the live and the installed system
    # over SSH (tunaOS scripts/installer-e2e/run_e2e.py ssh_access_args). It
    # passes its key as SMBIOS credentials: tmpfiles.extra writes
    # /etc/ssh/installer-e2e_authorized_keys, and medium-e2e-ssh (or the
    # systemd.unit-dropin credential) starts sshd. Without the credentials
    # sshd does not start and that file does not exist, as on the other
    # tunaOS images, which ship sshd disabled. The image had no sshd at all:
    # "guest sshd never answered" (tunaOS run 46972615598).
    services.openssh = {
      enable = true;
      authorizedKeysFiles = [ "/etc/ssh/installer-e2e_authorized_keys" ];
    };
    systemd.services.sshd.wantedBy = lib.mkForce [ ];
    systemd.sockets =
      lib.genAttrs
        [
          "fishermand-sysinstall"
          "fishermand-cryptenroll"
          "fishermand-shutdown"
          "fishermand-fisherman"
        ]
        (_: {
          wantedBy = [ "sockets.target" ];
          # Their ConditionPathExists=/usr/libexec/fishermand holds only once
          # the tmpfiles rule below has made the link. Without the order systemd
          # skipped the socket (Build Icefish run 53100803334).
          after = [ "systemd-tmpfiles-setup.service" ];
        });

    # The payload names FHS paths. The root is a transient overlay of the
    # image, so link them at boot, as Icefish does for /usr/share/ublue-os.
    systemd.tmpfiles.rules = [
      "L+ /usr/libexec - - - - ${root}/usr/libexec"
      "d /usr/lib 0755 root root -"
      "L+ /usr/lib/medium-live - - - - ${root}/usr/lib/medium-live"
      "L+ /usr/share/medium-live - - - - ${root}/usr/share/medium-live"
      # NixOS has no /etc/sudoers.d, and medium-live-setup stopped writing its
      # rule there: "/etc/sudoers.d/medium-live: No such file or directory"
      # (tunaOS run 47010241407).
      "d /etc/sudoers.d 0750 root root -"
    ];

    # The installer's autostart entry (frontends/lib.sh fe_autostart).
    environment.etc.${autostart}.source = "${root}/etc/${autostart}";

    # medium-live-setup turns on autologin in /etc/gdm/custom.conf and grants
    # the live user sudo in /etc/sudoers.d: both must be writable files that
    # the daemons read. (Live writes land in RAM; see the initrd below.)
    environment.etc."gdm/custom.conf".mode = lib.mkIf config.services.displayManager.gdm.enable "0644";
    security.sudo.extraConfig = ''
      @includedir /etc/sudoers.d
    '';

    # The first account comes from the installer frontend on a medium.
    systemd.services."${config.icefish.brand.id}-firstboot".unitConfig.ConditionKernelCommandLine =
      "!${liveArg}";

    # tunaOS's 90medium-sr0 module: Linux scans no partitions on an sr
    # device, so on a CD boot the root named by the live entry never shows
    # up. The udev rule starts one loop attach for each drive. Without it
    # the CD boot stopped with "Dependency failed for /sysroot" (tunaOS run
    # 46972615598). The script needs losetup (util-linux) and udevadm.
    boot.initrd.services.udev.rules = builtins.readFile "${sr0Dir}/61-medium-sr0.rules";
    # losetup needs the loop driver; without it the attach stopped with
    # "losetup: /dev/sr0: failed to set up loop device: No such file or
    # directory" and the CD boot timed out on the root (tunaOS run
    # 47010241407, CD lane).
    boot.initrd.kernelModules = [ "loop" ];

    # fishermand seals the LUKS root with systemd-repart and
    # systemd-cryptenroll, which dlopen() libtss2-tcti-device.so.0 (tunaOS
    # installer-medium/live-tpm2-tcti.sh, #5307). The initrd that unlocks the
    # installed root needs the tpm2 units too.
    security.tpm2.enable = lib.mkDefault true;
    boot.initrd.systemd.tpm2.enable = lib.mkDefault true;
    # root=gpt-auto finds an encrypted root, but it needs systemd-cryptsetup and
    # dm_crypt to open it. NixOS adds them only for a declared luks.devices
    # entry, and a published image cannot name the disk of a person.
    boot.initrd.luks.forceLuksSupportInInitrd = true;

    # medium-live-root.service of the payload, in the NixOS initrd: with
    # tunaos.live, a tmpfs overlay over /sysroot before bootc-root-setup
    # assembles the composefs root, so the live session writes to RAM and the
    # medium stays what fishermand copies. /sysroot/composefs is bound aside
    # and back: erofs mounts its image from a real file, not an overlay file.
    # (medium-live-relabel-scope is for SELinux, which Icefish does not ship.)
    boot.initrd.systemd = {
      initrdBin = [ pkgs.util-linux ];
      storePaths = [
        "${initrdSystemd}/lib/systemd/systemd-volatile-root"
        sr0Script
      ];
      services."medium-sr0@" = {
        description = "${brandName} live: partitions of the disc in %I";
        unitConfig = {
          DefaultDependencies = false;
          ConditionKernelCommandLine = liveArg;
          ConditionPathExists = "/etc/initrd-release";
        };
        serviceConfig = {
          Type = "oneshot";
          RemainAfterExit = true;
          ExecStart = "${sr0Script} %I";
        };
      };
      services.medium-live-root = {
        description = "${brandName} live: tmpfs overlay over the medium root";
        unitConfig = {
          DefaultDependencies = false;
          ConditionKernelCommandLine = liveArg;
          ConditionPathExists = "/etc/initrd-release";
        };
        requires = [ "sysroot.mount" ];
        after = [ "sysroot.mount" ];
        before = [
          "bootc-root-setup.service"
          "initrd-root-fs.target"
        ];
        serviceConfig = {
          Type = "oneshot";
          RemainAfterExit = true;
          ExecStartPre = "/bin/sh -c 'if [ -d /sysroot/composefs ]; then mkdir -p /run/medium-live/composefs && mount --bind /sysroot/composefs /run/medium-live/composefs; fi'";
          ExecStart = "${initrdSystemd}/lib/systemd/systemd-volatile-root overlay /sysroot";
          ExecStartPost = "/bin/sh -c 'if [ -d /run/medium-live/composefs ]; then mount --bind /run/medium-live/composefs /sysroot/composefs && umount /run/medium-live/composefs; fi'";
        };
      };
      services.bootc-root-setup = {
        wants = [ "medium-live-root.service" ];
        after = [ "medium-live-root.service" ];
      };
    };
  };
}
