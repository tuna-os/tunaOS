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
in
{
  options.icefish.medium.payload = lib.mkOption {
    type = lib.types.nullOr lib.types.package;
    default = null;
    description = "The medium payload of this flavor's desktop (pkgs/medium-payload.nix), or null for none.";
  };

  config = lib.mkIf (cfg.payload != null) {
    # Data files (applications, icons, gnome-shell extension, polkit) and units.
    environment.systemPackages = [ cfg.payload ];
    systemd.packages = [ cfg.payload ];

    # Containerfile.live's `systemctl enable` list.
    systemd.services.medium-live-setup = {
      wantedBy = [ "graphical.target" ];
      # medium-live-setup runs an inline python3 and useradd/passwd.
      path = with pkgs; [
        python3
        shadow
        gnused
        coreutils
        systemd
      ];
    };
    systemd.services.medium-live-session-focus.wantedBy = [ "graphical.target" ];
    systemd.services.medium-e2e-ssh.wantedBy = [ "multi-user.target" ];
    systemd.sockets = lib.genAttrs [
      "fishermand-sysinstall"
      "fishermand-cryptenroll"
      "fishermand-shutdown"
      "fishermand-fisherman"
    ] (_: { wantedBy = [ "sockets.target" ]; });

    # The payload names FHS paths. The root is a transient overlay of the
    # image, so link them at boot, as Icefish does for /usr/share/ublue-os.
    systemd.tmpfiles.rules = [
      "L+ /usr/libexec - - - - ${root}/usr/libexec"
      "d /usr/lib 0755 root root -"
      "L+ /usr/lib/medium-live - - - - ${root}/usr/lib/medium-live"
      "L+ /usr/share/medium-live - - - - ${root}/usr/share/medium-live"
    ];

    # The installer's autostart entry (frontends/lib.sh fe_autostart).
    environment.etc."xdg/autostart/org.tunaos.installer-live.desktop".source =
      "${root}/etc/xdg/autostart/org.tunaos.installer-live.desktop";

    # medium-live-setup turns on autologin in /etc/gdm/custom.conf and grants
    # the live user sudo in /etc/sudoers.d: both must be writable files that
    # the daemons read. (Live writes land in RAM; see the initrd below.)
    environment.etc."gdm/custom.conf".mode = lib.mkIf config.services.displayManager.gdm.enable "0644";
    security.sudo.extraConfig = ''
      @includedir /etc/sudoers.d
    '';

    # The first account comes from the installer frontend on a medium.
    systemd.services.icefish-firstboot.unitConfig.ConditionKernelCommandLine = "!tunaos.live";

    # medium-live-root.service of the payload, in the NixOS initrd: with
    # tunaos.live, a tmpfs overlay over /sysroot before bootc-root-setup
    # assembles the composefs root, so the live session writes to RAM and the
    # medium stays what fishermand copies. /sysroot/composefs is bound aside
    # and back: erofs mounts its image from a real file, not an overlay file.
    # (medium-live-relabel-scope is for SELinux, which Icefish does not ship.)
    boot.initrd.systemd = {
      initrdBin = [ pkgs.util-linux ];
      storePaths = [ "${initrdSystemd}/lib/systemd/systemd-volatile-root" ];
      services.medium-live-root = {
        description = "TunaOS live: tmpfs overlay over the medium root";
        unitConfig = {
          DefaultDependencies = false;
          ConditionKernelCommandLine = "tunaos.live";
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
