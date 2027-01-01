# Install an Icefish image with `bootc install to-disk --composefs-backend`,
# boot the installed disk, and check the TunaOS contract on it. Modelled on
# nixos-bootc's nixos/tests/bootc/common.nix.
{
  nixos-bootc,
  flavor,
  flavorModules,
  # flake.nix brandOf: the names the image must carry (from tunaos.toml).
  brand,
  # flake.nix `build.version`: the version `bootc status` must show.
  version,
  # Process that proves the autologin desktop session started; null for base.
  session,
  # Shared contract checkers from flake.nix.
  desktopContract,
  brandingContract,
  baseContract,
  # flake.nix `flatpaksOf`: the default apps this flavor must declare.
  flatpaks,
  # flake.nix `flatparkOf` and the shared key pin: the FlatPark remote this
  # flavor must register, or null.
  flatparkRemote,
  flatpakrepoPin,
  # Give the machine a 3D GPU (virgl through the host's render node). niri
  # draws nothing without one; run this only on a runner with /dev/dri.
  gl ? false,
  # The installer medium's payload and tunaOS source, the same values
  # flake.nix mkSystemWith gives the published image. Null for flavors whose
  # frontend is not packaged. gnome must have one (checked below).
  payload ? null,
  mediumSource ? null,
  # scripts/installer-e2e/atspi_dump_guest.py: what the installer e2e reads the
  # accessibility tree with. Used where there is a payload.
  atspiDump ? null,
}:
{ nodes, lib, ... }:
let
  inherit (nodes.machine) system;
  # icefish.medium.* exists only where modules/medium-live.nix is imported,
  # which the machine node below does when a payload is passed. A gnome run
  # without one would silently drop the AppArmor gate (tunaOS#5487): fail.
  mediumPayload =
    if flavor == "gnome" && payload == null then
      throw "install-boot: gnome needs the medium payload so the AppArmor gate runs (tunaOS#5487)"
    else
      lib.attrByPath [ "icefish" "medium" "payload" ] null nodes.machine;
  greetdSession = {
    niri = "niri-session";
    cosmic = "start-cosmic";
  };
  # Commands that hold once the session shows the brand's wallpaper, and that
  # the greeter is set to it (tunaOS#5979). Each reads what the desktop itself
  # wrote or runs, not the default that this image ships.
  wallpaper = nodes.machine.icefish.wallpaper;
  wallpaperName = baseNameOf wallpaper;
  wallpaperChecks = {
    kde = [
      # Plasma's own config: the layout script of the look-and-feel ran.
      "grep -q '^Image=.*/share/wallpapers/TunaOS' /home/tuna/.config/plasma-org.kde.plasma.desktop-appletsrc"
      "cmp /run/current-system/sw/share/wallpapers/TunaOS/contents/images/*.jpg ${wallpaper}"
      "grep -qx 'background=${wallpaper}' /run/current-system/sw/share/sddm/themes/breeze/theme.conf.user"
      "test -f /run/current-system/sw/share/sddm/themes/breeze/Main.qml"
    ];
    cosmic = [
      # cosmic-bg writes the picture it draws on each output here.
      "grep -q '/${wallpaperName}' /home/tuna/.local/state/cosmic/com.system76.CosmicBackground/v1/wallpapers"
    ];
    niri = [
      # DMS keeps the wallpaper that it draws in the user's own state.
      "grep -q '/run/current-system/sw/share/backgrounds/.*/${brand.id}.jpg' /home/tuna/.local/state/dms/session.json"
      "pgrep -u tuna -f 'dms run'"
      "grep -q '${wallpaper}' /etc/greetd/regreet.toml"
    ];
    xfce = [
      # The running xfdesktop draws its compiled default: the brand's.
      "grep -aqF '${wallpaper}' \"/proc/$(pgrep -u tuna -f xfdesktop | head -n1)/exe\""
      "grep -qF 'background = ${wallpaper}' /etc/lightdm/lightdm-gtk-greeter.conf"
    ];
  };
in
{
  name = "${brand.id}-${flavor}-install-boot";

  nodes.installer = {
    virtualisation = {
      emptyDiskImages = [ 24576 ];
      memorySize = 4096;
      cores = 4;
      containers.enable = true;
    };
    environment.systemPackages = [ nodes.machine.boot.bootc.package ];
  };

  nodes.machine =
    {
      config,
      lib,
      pkgs,
      ...
    }:
    {
      imports = [
        nixos-bootc.nixosModules.default
        ../modules/icefish-base.nix
      ]
      ++ flavorModules
      ++ lib.optionals (payload != null) [ ../modules/medium-live.nix ];

      # optionalAttrs, not mkIf: a false mkIf still defines icefish.medium,
      # and a flavor with no payload does not import the module declaring it
      # ("The option `icefish.medium' does not exist").
      icefish = {
        inherit
          flavor
          version
          brand
          desktopContract
          brandingContract
          baseContract
          flatpaks
          flatparkRemote
          flatpakrepoPin
          ;
      }
      // lib.optionalAttrs (payload != null) {
        medium = {
          inherit payload;
          source = mediumSource;
        };
      };

      # The live kernel argument, as a systemd-stub addon: the testScript puts
      # it on the ESP for the AppArmor gate. Test machine only.
      environment.etc = lib.optionalAttrs (payload != null) {
        "tunaos-test/live.addon.efi".source = pkgs.runCommand "live.addon.efi" { } ''
          ${pkgs.buildPackages.systemdUkify}/lib/systemd/ukify build \
            --cmdline=tunaos.live \
            --stub=${config.systemd.package}/lib/systemd/boot/efi/addon${pkgs.stdenv.hostPlatform.efiArch}.efi.stub \
            --output=$out
        '';
      };

      users.users.tuna = {
        isNormalUser = true;
        initialPassword = "tuna";
        extraGroups = [ "wheel" ];
      };

      # greetd-based greeters log in through initial_session; the others
      # honour services.displayManager.autoLogin.
      services.greetd.settings.initial_session = lib.mkIf (greetdSession ? ${flavor}) {
        user = "tuna";
        command = greetdSession.${flavor};
      };
      services.displayManager.autoLogin = lib.mkIf (session != null && !(greetdSession ? ${flavor})) {
        enable = true;
        user = "tuna";
      };

      virtualisation = {
        directBoot.enable = false;
        mountHostNixStore = false;
        useEFIBoot = true;
        fileSystems = lib.mkForce { };
        memorySize = 4096;
        cores = 4;
        qemu.options =
          if gl then
            [
              "-vga none"
              "-device virtio-vga-gl"
              "-display egl-headless,rendernode=/dev/dri/renderD128"
            ]
          else
            [
              "-vga none"
              "-device virtio-gpu-pci"
            ];
        # The test runner's QEMU build has no OpenGL; virgl needs the full one.
        # mkForce: the test framework also sets it, to its no-GL build.
        # mkIf, not `//`: a shallow `// { qemu.package = …; }` on this set
        # replaced the whole `qemu` attribute and dropped qemu.options, so the
        # GL machine started with no -display and QEMU died trying GTK
        # (runs 46964603346 to 47048866452).
        qemu.package = lib.mkIf gl (lib.mkForce pkgs.qemu);
      };
      # grim takes the GL run's screenshot from inside the session; the test
      # machine has no host Nix store to run it from. Test machine only.
      environment.systemPackages =
        lib.optionals gl [ pkgs.grim ]
        ++ lib.optionals (mediumPayload != null) [
          pkgs.e2fsprogs
          pkgs.util-linux
        ];
    };

  testScript = ''
    import os, json

    installer.start()
    installer.wait_for_unit("multi-user.target")
    installer.succeed(
      "bootc install to-disk"
      " --source-imgref oci:${system.build.bootcImage}:latest"
      " --target-imgref ${brand.image}:${flavor}"
      " --composefs-backend --filesystem ext4 --bootloader systemd"
      " --generic-image /dev/vdb >&2",
      timeout=1800,
    )
    installer.shutdown()
    os.environ["NIX_DISK_IMAGE"] = str(installer.state_dir / "empty0.qcow2")

    machine.start()
    machine.wait_for_unit("multi-user.target", timeout=900)

    def report(title, cmd):
      rc, out = machine.execute(cmd + " 2>&1")
      print(f"=== {title} (rc={rc})\n{out}")
      return rc, out

    with subtest("Root is the composefs image, bootc sees the install"):
      digest = open("${system.build.composefsDigest}").read().strip()
      t.assertIn(f"composefs.digest=v1-sha512-12:{digest}", machine.succeed("cat /proc/cmdline"))
      booted = json.loads(machine.succeed("bootc status --format json"))["status"]["booted"]
      print("bootc booted:", json.dumps(booted, indent=1))
      t.assertEqual(booted["composefs"]["verity"], digest)
      t.assertEqual(booted["image"]["image"]["image"], "${brand.image}:${flavor}")
      t.assertEqual(booted["image"]["version"], "${version}")

    with subtest("Branding"):
      osr = machine.succeed("cat /etc/os-release")
      print(osr)
      t.assertRegex(osr, r'(?m)^NAME="?${lib.escapeRegex brand.name}"?$')
      t.assertRegex(osr, r'(?m)^VARIANT_ID="?${lib.escapeRegex brand.id}"?$')
      t.assertRegex(osr, r'(?m)^HOME_URL="?${lib.escapeRegex brand.homeUrl}"?$')
      t.assertRegex(osr, r'(?m)^ID="?nixos"?$')
      machine.succeed("jq -e '.\"image-flavor\" == \"${flavor}\"' /usr/share/ublue-os/image-info.json")

    with subtest("Shared userland"):
      machine.succeed("remora --help | grep -Fq 'Usage: remora'")
      machine.succeed("systemctl cat uupd.service uupd.timer >/dev/null")
      machine.succeed("systemctl is-enabled uupd.timer")
      machine.succeed("command -v flatpak podman distrobox")
      machine.succeed("flatpak remotes --system --columns=name | grep -qx flathub")
      ${
        if flatparkRemote != null then
          ''machine.succeed("flatpak remotes --system --columns=name | grep -qx flatpark")''
        else
          ''machine.fail("flatpak remotes --system --columns=name | grep -qx flatpark")''
      }

    with subtest("Default apps are declared, and a unit installs them"):
      # tunaOS#5980: no browser. The expected list is tunaos.toml's.
      apps = json.loads(${builtins.toJSON (builtins.toJSON (map (app: app.id) flatpaks))})
      declared = machine.succeed(
        # No file at all is right for base, so a missing one is an empty list.
        "sed -n 's/^\\[Flatpak Preinstall \\(.*\\)\\]$/\\1/p'"
        " /etc/flatpak/preinstall.d/*.preinstall 2>/dev/null || true").split()
      t.assertEqual(declared, apps)
      if "${flavor}" == "base":
        t.assertEqual(apps, [])
      else:
        t.assertIn("org.mozilla.firefox", apps)
        t.assertIn("io.github.kolunmi.Bazaar", apps)
        machine.succeed("systemctl is-enabled flatpak-preinstall.service")
        machine.succeed("systemctl cat flatpak-preinstall.service | grep -q '/bin/flatpak preinstall -y'")
    ${lib.optionalString (flavor == "niri") ''
      with subtest("niri has a file manager"):
        machine.succeed("command -v nautilus && test -e /run/current-system/sw/share/applications/org.gnome.Nautilus.desktop")
    ''}

    ${lib.optionalString (session != null) ''
      with subtest("${flavor} reaches an autologin session"):
        machine.wait_for_unit("display-manager.service")
        # NixOS wraps most binaries, so the process name can be
        # .<name>-wrapped: match the command line, not the name.
        machine.wait_until_succeeds(
          "pgrep -u tuna -f '(^|/)\\.?${session}(-wrapped)?( |$)'", timeout=600)
        report("logind sessions",
               "loginctl list-sessions --no-legend; for s in $(loginctl list-sessions --no-legend | awk '{print $1}'); do"
               " loginctl show-session $s -p Name -p Type -p Class -p State -p Remote -p Service; echo; done")
        # And logind must see the user's session active. A greeter that logs
        # in for real registers it as wayland, and so does niri-session.
        # start-cosmic under greetd's initial_session (the autologin used
        # here) leaves the session registered as tty; cosmic-comp runs on it.
        machine.wait_until_succeeds(
          "for s in $(loginctl list-sessions --no-legend | awk '$3==\"tuna\"{print $1}'); do"
          " echo $(loginctl show-session $s -p Type --value)-$(loginctl show-session $s -p State --value); done"
          " | grep -x '${if flavor == "cosmic" then "tty" else "wayland"}-active'", timeout=300)
        machine.sleep(30)
        # With a 3D GPU niri must render, not refuse the renderer as it does
        # on the hosted runners' virtio-gpu. (A Python if, not an interpolated
        # Nix fragment: Nix indented strings strip the fragment's indentation, which put
        # this line at column 0 and broke the subtest, GPU job of run
        # 46921257929.)
        if ${if gl then "True" else "False"}:
          machine.fail("journalctl -b | grep -q 'software EGL renderers are skipped'")
        # niri skips software EGL renderers, so under the VM's virtio-gpu
        # (no virgl) it runs and holds the session but draws nothing: its
        # screenshot is the text console. Look at the picture; a pass here
        # proves the session for niri, not the display.
        if ${if gl then "True" else "False"}:
          # QEMU's screendump of an egl-headless display is empty (pnmtopng
          # failed, run 47050174970). Take the frame niri drew, through its
          # screencopy, as the session user.
          sock = machine.succeed(
            "ls /run/user/1000 | grep -E '^wayland-[0-9]+$' | head -1").strip()
          machine.succeed(
            "su - tuna -c 'XDG_RUNTIME_DIR=/run/user/1000 WAYLAND_DISPLAY=" + sock
            + " grim /tmp/${flavor}-session.png'")
          # The installed system does not mount the driver's xchg share
          # (copy_from_machine failed, run 47053785944), so the PNG comes
          # back over the test shell.
          import base64
          png = base64.b64decode(machine.succeed("base64 -w0 /tmp/${flavor}-session.png"))
          with open(os.path.join(machine.out_dir, "${flavor}-session.png"), "wb") as f:
            f.write(png)
          # A blank frame compresses to a few KiB; a drawn desktop does not.
          t.assertGreater(len(png), 20000, "niri's frame is blank")
        else:
          machine.screenshot("${flavor}-session")

      wallpaper_checks = json.loads(${
        builtins.toJSON (builtins.toJSON (wallpaperChecks.${flavor} or [ ]))
      })
      if wallpaper_checks:
        with subtest("${flavor} shows the brand's wallpaper"):
          for check in wallpaper_checks:
            machine.wait_until_succeeds(check, timeout=120)

      with subtest("Shared desktop contract, unchanged (measured, not asserted)"):
        report("verify-desktop-experience ${flavor} --runtime",
               "bash /etc/${brand.projectId}/verify-desktop-experience ${flavor} --runtime")
    ''}

    with subtest("Shared base and branding contracts (measured; few rows asserted)"):
      _, branding = report("verify-branding --runtime",
                           "bash /etc/${brand.projectId}/verify-branding --runtime")
      # The image declares the remotes it registers.
      t.assertIn("ok: [flatpak.remotes]", branding)
      # The wallpaper is installed (tunaOS#5979). The checker looks for the
      # "tunaos" directory, so a fork with another project id has no such row.
      # The whole verdict is not asserted: the per-desktop checkers read FHS
      # paths (#5910).
      ${lib.optionalString (
        brand.projectId == "tunaos"
        && lib.elem flavor [
          "kde"
          "cosmic"
          "niri"
          "pantheon"
        ]
      ) ''t.assertIn("ok: TunaOS wallpaper present", branding)''}
      report("verify-base-contract --runtime",
             "bash /etc/${brand.projectId}/verify-base-contract --runtime")

    if apps:
      with subtest("Default apps install when Flathub answers (measured)"):
        # Flathub is an outside service, so no connection or a slow download
        # is a line in the log, not a failure. But when the unit says it is
        # done, the apps must be there. Without a connection, do not wait.
        rc, _ = machine.execute(
          "curl -fsS --max-time 30 -o /dev/null https://dl.flathub.org/repo/flathub.flatpakrepo"
          ${lib.optionalString (
            flatparkRemote != null
          ) ''" && curl -fsS --max-time 30 -o /dev/null ${flatparkRemote.url}"''}
          " && timeout 900 sh -c 'until systemctl is-active --quiet flatpak-preinstall.service; do sleep 5; done'",
          timeout=930)
        report("flatpak-preinstall journal", "journalctl -b -u flatpak-preinstall.service --no-pager | tail -30")
        if rc == 0:
          installed = machine.succeed("flatpak list --system --app --columns=application").split()
          print("=== default apps installed:", installed)
          for app in apps:
            t.assertIn(app, installed)
        else:
          print("=== default apps NOT PROVEN: no connection to Flathub, or not finished in 900 s")

    with subtest("User data, /etc, users and the machine ID survive a reboot"):
      machine_id = machine.succeed("cat /etc/machine-id").strip()
      t.assertRegex(machine_id, r"^[0-9a-f]{32}$")
      machine.succeed("su - tuna -c 'echo keep > ~/persist-check'")
      # The path accountsservice and GNOME Initial Setup take.
      machine.succeed("useradd -m added && echo added:pw | chpasswd")
      machine.succeed("echo marker > /etc/persist-check")
      # A cold boot. machine.reboot() sends ctrl-alt-delete, which a desktop
      # session takes as a logout request rather than a reboot.
      machine.shutdown()
      machine.start()
      machine.wait_for_unit("multi-user.target", timeout=900)
      t.assertEqual(machine.succeed("cat /etc/machine-id").strip(), machine_id)
      t.assertEqual(machine.succeed("cat /home/tuna/persist-check").strip(), "keep")
      machine.succeed("id added && test -d /home/added")
      machine.succeed("grep -q '^added:' /etc/shadow")
      t.assertEqual(machine.succeed("cat /etc/persist-check").strip(), "marker")
      # Declared users are still applied on top of the persistent /etc.
      machine.succeed("id tuna")

    with subtest("No failed units"):
      rc, failed = report("systemctl --failed", "systemctl --failed --no-legend --plain")
      t.assertEqual(failed.strip(), "", "failed units")

    report("findmnt /", "findmnt /")
    report("df", "df -h / /sysroot /var")
    ${lib.optionalString (mediumPayload != null) ''
      # The evidence() steps are report-only. The live boot and the enforce-mode
      # gate (tunaOS#5487) fail the job: no live argument, fishermand not active,
      # a profile not attached, or any DENIED event.
      # PR #5499 booted without the live kernel argument, so fishermand and the
      # frontend never ran under their profiles. Boot the installed system with
      # the live argument and exercise both programs.
      with subtest("AppArmor evidence on the live path"):
        report("apparmor enabled", "cat /sys/module/apparmor/parameters/enabled")
        report("apparmor profiles", "cat /sys/kernel/security/apparmor/profiles")
        # Add the live argument (liveArg in modules/medium-live.nix) with a
        # global systemd-stub addon, then cold-boot. Icefish boots a sealed UKI:
        # its boot entry has no options line, and an added one would replace
        # the UKI's composefs.digest= (installer-medium/add-live-entry.sh).
        # The stub appends an addon's command line to the UKI's own.
        esps = [
          f[0] for f in (l.split() for l in machine.succeed("lsblk -nrpo NAME,PARTTYPE").splitlines())
          if f[1:] == ["c12a7328-f81f-11d2-ba4b-00a0c93ec93b"]
        ]
        t.assertEqual(len(esps), 1, f"expected one ESP, found {esps}")
        machine.succeed(
          "mkdir -p /run/tunaos-test-esp"
          f" && mount {esps[0]} /run/tunaos-test-esp"
          " && mkdir -p /run/tunaos-test-esp/loader/addons"
          " && cp -L /etc/tunaos-test/live.addon.efi /run/tunaos-test-esp/loader/addons/live.addon.efi"
          " && sync && umount /run/tunaos-test-esp")
        machine.shutdown()
        machine.start()
        machine.wait_for_unit("multi-user.target", timeout=900)
        cmdline = machine.succeed("cat /proc/cmdline")
        t.assertIn("tunaos.live", cmdline, "the stub addon did not add the live argument")
        t.assertIn("composefs.digest=", cmdline, "the live boot lost the sealed root's digest")
        # Each evidence step is guarded: a raise prints a line, later steps run.
        def evidence(label, cmd):
          try:
            return report(label, cmd)
          except Exception as e:
            print(f"EVIDENCE STEP FAILED (report only) {label}: {e!r}")
            return 1, ""

        evidence("cmdline", "cat /proc/cmdline")
        # The live session as the medium starts it: medium-live-setup makes the
        # account and runs each hook, and the autostarted frontend writes the
        # stamp that the installer e2e waits for (image-installer run
        # 53092916417 failed on both).
        setup_rc, setup_state = evidence("medium-live-setup",
          "for i in $(seq 60); do s=$(systemctl show -p ActiveState --value medium-live-setup.service);"
          " [ \"$s\" = activating ] || break; sleep 1; done;"
          " journalctl -b -u medium-live-setup.service --no-pager; test \"$s\" = active")
        stamp_rc, stamp_out = evidence("frontend readiness stamp",
          "for i in $(seq 180); do"
          " for f in /run/user/*/tuna-installer-ready; do [ ! -e \"$f\" ] || { cat \"$f\"; exit 0; }; done;"
          " sleep 1; done; journalctl -b --no-pager | grep -iE 'installer|gnome-setup' | tail -40; exit 1")
        # The installer e2e drives the live session through this script and the
        # python that guest-python.env names (image-installer run 53168591361
        # had none). Same command as scripts/installer-e2e/tree_dump.py.
        import base64
        with open("${atspiDump}", "rb") as dump_file:
            dump_script = base64.b64encode(dump_file.read()).decode()
        tree_rc, tree_out = evidence("accessibility tree of the installer",
          f"echo {dump_script} | base64 -d >/tmp/atspi_dump.py; uid=$(id -u liveuser);"
          " as='runuser -u liveuser -- env XDG_RUNTIME_DIR=/run/user/'$uid"
          "' DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/'$uid'/bus';"
          " $as busctl --user set-property org.a11y.Bus /org/a11y/bus org.a11y.Status IsEnabled b true || true;"
          " for i in $(seq 12); do for app in org.gnome.Setup setup; do"
          " out=$($as $(cat /usr/share/medium-live/guest-python.env) python3 - dump $app </tmp/atspi_dump.py 2>&1) || true;"
          " case $out in *'\"role\": \"'*button*) printf %.1500s \"$out\"; exit 0;; esac; done; sleep 5; done;"
          " printf %.1500s \"$out\"; exit 1")
        # Not is-active: the frontend may already have started fishermand, which
        # fails here without the medium's pinned tools.
        sockets_rc, sockets_out = evidence("fishermand sockets not skipped at boot",
          "rc=0; for s in sysinstall cryptenroll shutdown fisherman; do"
          " r=$(systemctl show -p ConditionResult --value fishermand-$s.socket); echo \"$s $r\";"
          " [ \"$r\" = yes ] || rc=1; done; exit $rc")
        # The pinned tools are Fedora binaries: their loader and what they
        # dlopen() must be in the image (modules/medium-live.nix).
        libs_rc, libs_out = evidence("libraries of the pinned systemd tools",
          "test -e /lib64/ld-linux-x86-64.so.2 || exit 1;"
          " cd /run/current-system/sw/share/nix-ld/lib || exit 1; rc=0;"
          " for l in ld.so libcryptsetup.so.12 libfdisk.so.1 libblkid.so.1 libmount.so.1 libcrypto.so.3"
          " libtss2-esys.so.0 libtss2-mu.so.0 libtss2-rc.so.0 libtss2-tcti-device.so.0; do"
          " test -e $l || { echo missing $l; rc=1; }; done; exit $rc")
        evidence("live marker", "mkdir -p /run/tunaos && touch /run/tunaos/live && ls -l /run/tunaos/live")
        evidence("apparmor profiles (second boot)", "cat /sys/kernel/security/apparmor/profiles")
        # medium-fishermand refuses to start without the medium's pinned systemd
        # tools, and only build-medium.sh ships their medium-sysinstall.raw. The
        # image's own tools stand in for that sysext here, so this test does not
        # prove the pinned build.
        machine.succeed(
          "d=/run/medium-sysinstall-ext/usr/libexec/medium-sysinstall; mkdir -p $d"
          " && for b in systemd-repart systemd-cryptenroll; do"
          " ln -sfn /run/current-system/sw/bin/$b $d/$b && test -x $d/$b || exit 1; done")
        # The autostarted frontend can reach the sockets before the tools exist;
        # clear the failed state that such a start leaves.
        evidence("reset fishermand", "systemctl reset-failed 'fishermand*'")
        # fishermand serves varlink sockets, not D-Bus: one read-only call.
        evidence("start fishermand", "systemctl start fishermand.service; systemctl status fishermand.service --no-pager")
        evidence("varlinkctl info", "varlinkctl info /run/fisherman/io.tunaos.Fisherman")
        _, fm_active = evidence("fishermand active", "systemctl is-active fishermand.service")
        _, fm_journal = evidence("fishermand journal", "journalctl -b -u fishermand.service --no-pager")
        # Exercise the disk path with the same enforce profile as fishermand:
        # partition and lock a disposable loop disk, format it, mount it below
        # the daemon's work directory, copy a system file, and run a program
        # from the mount point of the medium's pinned systemd tools. This is
        # not a full install, but catches rules needed beyond daemon startup
        # and read-only Varlink. PATH leaves out /run/wrappers: the setuid
        # mount there is not a program that the daemon's PATH reaches.
        disk_rc, disk_out = evidence(
          "fishermand disk operations under enforcement",
          """aa-exec -p fishermand -- /bin/sh -eu -c '
          PATH=/run/current-system/sw/bin
          image=/tmp/tunaos-apparmor-install.img
          target=/run/fishermand/apparmor-check
          tools=/run/medium-sysinstall-ext/apparmor-check
          loop=
          mounted=0
          cleanup() {
            if [ "$mounted" -eq 1 ]; then umount "$target" || true; fi
            if [ -n "$loop" ]; then losetup -d "$loop" || true; fi
            rm -f "$image"
            rmdir "$target" 2>/dev/null || true
            rm -f "$tools/true"
            rmdir "$tools" 2>/dev/null || true
          }
          trap cleanup EXIT
          label=$(cat /proc/self/attr/apparmor/current 2>/dev/null || cat /proc/self/attr/current)
          test "$label" = "fishermand (enforce)"
          mkdir -p "$tools"
          cp "$PATH/true" "$tools/true"
          "$tools/true"
          truncate -s 128M "$image"
          loop=$(losetup --find --show --partscan "$image")
          printf "label: gpt\n,64M,L\n" | sfdisk "$loop"
          flock "$loop" true
          udevadm settle
          part="$loop"p1
          for i in $(seq 1 50); do
            [ -b "$part" ] && break
            sleep 0.1
          done
          test -b "$part"
          mkfs.ext4 -F "$part"
          mkdir -p "$target"
          mount "$part" "$target"
          mounted=1
          cp /etc/os-release "$target/os-release"
          cmp /etc/os-release "$target/os-release"
          umount "$target"
          mounted=0
          losetup -d "$loop"
          loop=
          '"""
        )
        # Attachment, read from the running process (not inferred from events).
        _, fm_attr = evidence("fishermand attachment",
          "p=$(systemctl show -p MainPID --value fishermand.service); "
          "cat /proc/$p/attr/apparmor/current 2>/dev/null || cat /proc/$p/attr/current")
        # The GNOME frontend for about 30 seconds, then it stops. On a live boot
        # medium-live-setup gives GDM's autologin to liveuser, so its session
        # has the compositor. The attachment is read ~10 s into the run. The
        # session's own autostarted gnome-setup counts too. The wrapper passes
        # its argv[0] on, so find the process by its executable, not its command
        # line. runuser keeps this shell's HOME=/root, which file modes close to
        # liveuser before AppArmor logs anything: set the live user's home, so
        # that the gate sees a denied write there.
        _, gs_attr = evidence("launch gnome-setup",
               "for i in $(seq 120); do "
               "uid=$(id -u liveuser 2>/dev/null) && [ -S /run/user/$uid/wayland-0 ] && break; sleep 1; done; "
               "if [ -n \"$uid\" ] && [ -S /run/user/$uid/wayland-0 ]; then "
               "(runuser -u liveuser -- env HOME=$(getent passwd liveuser | cut -d: -f6)"
               " USER=liveuser LOGNAME=liveuser XDG_RUNTIME_DIR=/run/user/$uid WAYLAND_DISPLAY=wayland-0"
               " DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$uid/bus"
               " timeout 30 ${mediumPayload.frontend}/bin/gnome-setup >/tmp/gs.log 2>&1 &); sleep 10; "
               "for p in /proc/[0-9]*; do case $(readlink $p/exe) in */.gnome-setup-wrapped) "
               "cat $p/attr/apparmor/current 2>/dev/null || cat $p/attr/current; echo;; esac; done; sleep 22; "
               "else echo 'no wayland-0 socket for liveuser'; "
               "journalctl -b -u medium-live-setup -u display-manager --no-pager; fi")
        rc, ev = evidence("apparmor events", "journalctl -b -k -o cat | grep 'apparmor='")
        try:
          with open(os.path.join(machine.out_dir, "apparmor-events.txt"), "w") as f:
            f.write(ev)
          for prof in ("fishermand", "gnome-setup"):
            n = {k: len([l for l in ev.splitlines() if 'apparmor="%s"' % k in l and 'profile="' in l and prof in l.split('profile="')[1].split('"')[0]]) for k in ("ALLOWED", "DENIED")}
            print(f"apparmor summary {prof}: ALLOWED={n['ALLOWED']} DENIED={n['DENIED']}")
        except Exception as e:
          print(f"APPARMOR SUMMARY FAILED (report only): {e!r}")

      with subtest("AppArmor enforce-mode gate (tunaOS#5487)"):
        cmdline = machine.succeed("cat /proc/cmdline")
        t.assertIn("tunaos.live", cmdline, "live boot failed: tunaos.live missing from /proc/cmdline")
        # What stage 6 (run_e2e.py mac_state) reads for AppArmor.
        t.assertEqual(machine.succeed("cat /sys/module/apparmor/parameters/enabled").strip(), "Y", "apparmor not enabled")
        t.assertNotEqual(machine.succeed("cat /sys/kernel/security/apparmor/profiles").strip(), "", "no AppArmor profile loaded")
        t.assertEqual(setup_rc, 0, f"medium-live-setup failed:\n{setup_state}")
        t.assertEqual(stamp_rc, 0, f"the live session never started the installer:\n{stamp_out}")
        t.assertEqual(tree_rc, 0, f"no accessibility tree of the installer:\n{tree_out}")
        t.assertEqual(sockets_rc, 0, f"systemd skipped a fishermand socket at boot:\n{sockets_out}")
        t.assertEqual(libs_rc, 0, f"libraries of the pinned systemd tools:\n{libs_out}")
        t.assertEqual(fm_active.strip(), "active", f"fishermand.service is not active; its journal:\n{fm_journal}")
        t.assertIn("fishermand (enforce)", fm_attr, f"fishermand not attached in enforce mode: {fm_attr!r}")
        _, gs_log = machine.execute("cat /tmp/gs.log")
        t.assertIn(".gnome-setup-wrapped (enforce)", gs_attr, f"gnome-setup not attached in enforce mode: {gs_attr!r}; /tmp/gs.log: {gs_log!r}")
        t.assertEqual(disk_rc, 0, f"fishermand-profile disk operations failed (rc={disk_rc}):\n{disk_out}")
        rc, gate_ev = machine.execute("journalctl -b -k -o cat | grep 'apparmor='")
        for prof in ("fishermand", "gnome-setup"):
          mine = [l for l in gate_ev.splitlines() if 'profile="' in l and prof in l.split('profile="')[1].split('"')[0]]
          denied = [l for l in mine if 'apparmor="DENIED"' in l]
          t.assertEqual(len(denied), 0, f"profile {prof}: {len(denied)} denied events:\n" + "\n".join(denied[:40]))
    ''}
  '';
}
