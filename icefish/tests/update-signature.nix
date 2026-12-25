# The update signature policy on an installed machine (#5491): install an image
# without the policy, `bootc upgrade` to an image that requires a key, then,
# under that policy, upgrade to a signed image, which must be accepted, and
# offer an unsigned one, which must be refused. The key is made for this test
# and signs nothing else. Modelled on install-boot.nix.
#
#   A  the default policy; installed with `bootc install to-disk`.
#   B  icefish.updatePolicy.publicKeyFile set to the test key, and signed. A's
#      policy pulls it, so its signature is not checked.
#   D  as B with one more file, so another digest; signed. B's policy checks it.
#   C  as B with another file; unsigned.
#
# The accepted D shows that the machine finds signatures. Without it, the
# refusal of C would also pass on a machine that refuses every update.
#
# All four carry the test instrumentation, so the machine stays controllable
# after it reboots into an update. B, C and D are not in A's closure: the
# machine gets them only from the registry on the `registry` node.
{
  nixos-bootc,
  # flake.nix brandOf, with `image` pointed at the registry node.
  brand,
  # flake.nix `build.version`.
  version,
}:
{ nodes, hostPkgs, ... }:
let
  flavor = "base";
  registry = "registry:5000";
  ref = "${brand.image}:${flavor}";
  testKeys =
    hostPkgs.runCommand "update-signature-test-keys" { nativeBuildInputs = [ hostPkgs.cosign ]; }
      ''
        export HOME=$TMPDIR COSIGN_PASSWORD=
        mkdir $out
        cd $out
        cosign generate-key-pair --output-key-prefix signer
      '';
  inherit (nodes.machine.system.build)
    bootcImage
    updateImageB
    updateImageC
    updateImageD
    ;
in
{
  name = "${brand.id}-${flavor}-update-signature";

  nodes.installer = {
    virtualisation = {
      emptyDiskImages = [ 24576 ];
      memorySize = 4096;
      cores = 4;
      containers.enable = true;
    };
    environment.systemPackages = [ nodes.machine.boot.bootc.package ];
  };

  nodes.registry =
    { pkgs, ... }:
    {
      services.dockerRegistry = {
        enable = true;
        package = pkgs.distribution;
        listenAddress = "0.0.0.0";
        port = 5000;
        openFirewall = true;
      };
      virtualisation = {
        diskSize = 16384;
        memorySize = 2048;
        cores = 2;
      };
      environment.systemPackages = [
        pkgs.cosign
        pkgs.skopeo
      ];
    };

  nodes.machine =
    { extendModules, lib, ... }:
    let
      signed = {
        icefish.updatePolicy.publicKeyFile = "${testKeys}/signer.pub";
      };
      imageWith = modules: (extendModules { inherit modules; }).config.system.build.bootcImage;
    in
    {
      imports = [
        nixos-bootc.nixosModules.default
        ../modules/icefish-base.nix
      ];

      icefish = {
        inherit flavor version brand;
      };

      # Without a user, the first-boot prompt holds multi-user.target.
      users.users.tuna = {
        isNormalUser = true;
        initialPassword = "tuna";
      };

      # The test registry speaks plain HTTP. Test machines only.
      environment.etc."containers/registries.conf.d/99-test-registry.conf".text = ''
        [[registry]]
        location = "${registry}"
        insecure = true
      '';

      # Lazy: nothing in this system refers to them.
      system.build.updateImageB = imageWith [ signed ];
      system.build.updateImageC = imageWith [
        signed
        { environment.etc."tunaos-test/image-c".text = "unsigned\n"; }
      ];
      system.build.updateImageD = imageWith [
        signed
        { environment.etc."tunaos-test/image-d".text = "signed\n"; }
      ];

      virtualisation = {
        directBoot.enable = false;
        mountHostNixStore = false;
        useEFIBoot = true;
        fileSystems = lib.mkForce { };
        memorySize = 4096;
        cores = 4;
      };
    };

  testScript = ''
    import os, json

    def push(image):
      registry.succeed(
        "skopeo --insecure-policy copy --dest-tls-verify=false"
        " --digestfile /tmp/digest oci:" + image + ":latest docker://${ref} >&2",
        timeout=1800,
      )
      return registry.succeed("cat /tmp/digest").strip()

    def sign(digest):
      # The attached .sig signature, which containers/image reads.
      registry.succeed(
        "COSIGN_PASSWORD= cosign sign --yes --key ${testKeys}/signer.key"
        " --new-bundle-format=false --use-signing-config=false --tlog-upload=false"
        " --allow-http-registry ${brand.image}@" + digest + " >&2")

    def status():
      return json.loads(machine.succeed("bootc status --format json"))["status"]

    def upgrade_and_boot(digest):
      machine.succeed("bootc upgrade >&2", timeout=1800)
      t.assertEqual(status()["staged"]["image"]["imageDigest"], digest)
      # A cold boot, as in install-boot.nix.
      machine.shutdown()
      machine.start()
      machine.wait_for_unit("multi-user.target", timeout=900)
      t.assertEqual(status()["booted"]["image"]["imageDigest"], digest)
      machine.succeed("grep -q sigstoreSigned /etc/containers/policy.json")
      machine.wait_until_succeeds("curl --fail --silent http://${registry}/v2/", timeout=120)

    registry.start()
    registry.wait_for_unit("docker-registry.service")
    registry.wait_for_open_port(5000)

    installer.start()
    installer.wait_for_unit("multi-user.target")
    installer.succeed(
      "bootc install to-disk"
      " --source-imgref oci:${bootcImage}:latest"
      " --target-imgref ${ref}"
      " --composefs-backend --filesystem ext4 --bootloader systemd"
      " --generic-image /dev/vdb >&2",
      timeout=1800,
    )
    installer.shutdown()
    os.environ["NIX_DISK_IMAGE"] = str(installer.state_dir / "empty0.qcow2")

    machine.start()
    machine.wait_for_unit("multi-user.target", timeout=900)
    machine.wait_until_succeeds("curl --fail --silent http://${registry}/v2/", timeout=120)

    with subtest("The installed image asks for no signature"):
      t.assertEqual(status()["booted"]["image"]["image"]["image"], "${ref}")
      # A missing policy.json must not pass for one without the rule.
      machine.succeed(
        "test -s /etc/containers/policy.json"
        " && ! grep -q sigstoreSigned /etc/containers/policy.json")

    with subtest("An update to an image that carries the policy"):
      digest_b = push("${updateImageB}")
      sign(digest_b)
      upgrade_and_boot(digest_b)

    with subtest("Under the policy, a signed update is accepted"):
      digest_d = push("${updateImageD}")
      t.assertNotEqual(digest_d, digest_b)
      sign(digest_d)
      upgrade_and_boot(digest_d)

    with subtest("Under the policy, an unsigned update is refused"):
      digest_c = push("${updateImageC}")
      t.assertNotIn(digest_c, [digest_b, digest_d])
      rc, out = machine.execute("bootc upgrade 2>&1", timeout=1800)
      print(out)
      t.assertNotEqual(rc, 0, "bootc upgrade accepted an unsigned image")
      # The refusal by the signature policy, not a network or registry error.
      t.assertIn("A signature was required, but no signature exists", out)
      after = status()
      t.assertIsNone(after.get("staged"), "the unsigned image is staged")
      t.assertEqual(after["booted"]["image"]["imageDigest"], digest_d)
  '';
}
