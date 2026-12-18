# tunaOS#5491: the signed image must install its own policy and trust material.
# Use an isolated registry and disposable key, never the release secret.
{
  bootcModule,
  brand,
  signUpdate,
}:
{
  lib,
  nodes,
  pkgs,
  ...
}:
let
  registry = "registry:5000";
  image = "${registry}/fixture/icefish";
  keys = pkgs.runCommand "icefish-vm-test-keys" { nativeBuildInputs = [ pkgs.cosign ]; } ''
    mkdir "$out"
    cd "$out"
    HOME="$TMPDIR" COSIGN_PASSWORD= cosign generate-key-pair
  '';
  # Permit HTTP only in the isolated test network. The signer itself still
  # takes the exact same code path as publication to a TLS registry.
  httpCosign = pkgs.writeShellScriptBin "cosign" ''
    exec ${lib.getExe pkgs.cosign} "$@" --allow-http-registry
  '';
  machineModule = {
    imports = [
      bootcModule
      ../modules/icefish-base.nix
    ];
    icefish.brand = brand // {
      inherit image;
    };
    users.users.tuna = {
      isNormalUser = true;
      extraGroups = [ "wheel" ];
    };
    systemd.timers.uupd.wantedBy = lib.mkForce [ ];
    virtualisation = {
      directBoot.enable = false;
      mountHostNixStore = false;
      useEFIBoot = true;
      fileSystems = lib.mkForce { };
      memorySize = 4096;
      cores = 4;
      containers.registries.settings.registry = [
        {
          location = registry;
          insecure = true;
        }
      ];
    };
  };
in
{
  name = "icefish-update-signature";

  nodes = {
    installer = {
      virtualisation = {
        emptyDiskImages = [ 24576 ];
        memorySize = 4096;
        cores = 4;
        containers.enable = true;
      };
      environment.systemPackages = [ nodes.machine.boot.bootc.package ];
    };
    registry = {
      virtualisation.containers.enable = true;
      services.dockerRegistry = {
        enable = true;
        listenAddress = "0.0.0.0";
        openFirewall = true;
      };
      environment.systemPackages = [
        pkgs.skopeo
        pkgs.umoci
      ];
    };
    machine = machineModule;
    # Only the image from this node is used. Reboot the original VM into it.
    updated = {
      imports = [ machineModule ];
      icefish.updateSignatures = {
        enable = true;
        publicKey = "${keys}/cosign.pub";
      };
    };
  };

  testScript = ''
    import json
    import os

    def status():
        return json.loads(machine.succeed("bootc status --format json"))["status"]

    installer.start()
    installer.wait_for_unit("multi-user.target")
    installer.succeed(
        "bootc install to-disk"
        " --source-imgref oci:${nodes.machine.system.build.bootcImage}:latest"
        " --target-imgref ${image}:base"
        " --composefs-backend --filesystem ext4 --bootloader systemd"
        " --generic-image /dev/vdb >&2", timeout=1800)
    installer.shutdown()
    os.environ["NIX_DISK_IMAGE"] = str(installer.state_dir / "empty0.qcow2")

    registry.start()
    registry.wait_for_open_port(5000)
    registry.succeed(
        "skopeo copy --dest-tls-verify=false --digestfile /tmp/signed-digest"
        " oci:${nodes.updated.system.build.bootcImage}:latest docker://${image}:signed",
        timeout=1800)
    signed = registry.succeed("cat /tmp/signed-digest").strip()
    registry.succeed(
        "PATH=${httpCosign}/bin:$PATH COSIGN_PRIVATE_KEY=$(cat ${keys}/cosign.key)"
        f" bash ${signUpdate} ${image}@{signed} ${keys}/cosign.pub")
    registry.succeed(
        "skopeo copy --src-tls-verify=false --dest-tls-verify=false --preserve-digests"
        " docker://${image}:signed docker://${image}:base")

    machine.start()
    machine.wait_for_unit("multi-user.target", timeout=900)
    with subtest("Install without enforcement upgrades to the signed policy image"):
        machine.fail("test -e /etc/pki/containers/icefish-update.pub")
        machine.succeed("bootc upgrade", timeout=1800)
        t.assertEqual(status()["staged"]["image"]["imageDigest"], signed)
        machine.shutdown()
        machine.start()
        machine.wait_for_unit("multi-user.target", timeout=900)
        t.assertEqual(status()["booted"]["image"]["imageDigest"], signed)

    with subtest("Installed policy accepts the signed release"):
        machine.succeed("bootc upgrade --check")

    with subtest("Installed policy refuses an unsigned update before staging"):
        # A different manifest for the same sealed root, so this test needs
        # no third OS build and the refusal cannot be a composefs error.
        registry.succeed(
            "cp -r --no-preserve=mode ${nodes.updated.system.build.bootcImage} /tmp/unsigned"
            " && umoci config --image /tmp/unsigned:latest --config.label unsigned-fixture=true"
            " && skopeo copy --dest-tls-verify=false oci:/tmp/unsigned:latest docker://${image}:base",
            timeout=1800)
        rc, output = machine.execute("bootc upgrade 2>&1", timeout=120)
        t.assertNotEqual(rc, 0, output)
        t.assertIn("A signature was required, but no signature exists", output)
        t.assertIsNone(status()["staged"])

    with subtest("The same unsigned image is allowed outside the signing namespace"):
        registry.succeed(
            "skopeo copy --src-tls-verify=false --dest-tls-verify=false --preserve-digests"
            " docker://${image}:base docker://${registry}/other/icefish:base",
            timeout=1800)
        machine.succeed(
            "skopeo copy docker://${registry}/other/icefish:base oci:/tmp/other:latest",
            timeout=1800)
  '';
}
