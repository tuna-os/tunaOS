# TPM2 unlock of a LUKS2 root in the systemd initrd (#5486). The machine makes
# a LUKS2 volume, enrols a TPM2 token with systemd-cryptenroll, reboots into
# it, and must reach multi-user with no passphrase typed. Modelled on nixpkgs
# nixos/tests/systemd-initrd-luks-tpm2.nix.
#
# What this holds to the published image:
#   - The initrd switches (systemd, tpm2, forceLuksSupportInInitrd) and the
#     initrd driver list are read from `icefish`, the NixOS configuration of a
#     published flavor (flake.nix), not copied. The evaluation fails when that
#     configuration stops setting them, and the machine boots the list that the
#     image boots.
#   - The root is named by rd.luks.name= on the kernel command line, and the
#     machine declares no boot.initrd.luks.devices: a declared device turns
#     LUKS support on by itself. Published images declare none, so only
#     forceLuksSupportInInitrd puts systemd-cryptsetup and dm_crypt in their
#     initrd. Here, too, the unlock fails without it.
#
# What it does not hold: gpt-auto discovery of the root partition (the
# machine boots a NixOS test disk, whose root is not of the root partition
# type, and gpt-auto finds the root only on the disk of the ESP), and the
# composefs root of the bootc image. Those are open in
# docs/NIXOS-INSTALLER-PATH.md.
{
  # config of a published flavor: self.nixosConfigurations.<flavor>.config.
  icefish,
}:
{ lib, ... }:
let
  initrd = icefish.boot.initrd;
  # The LUKS UUID is fixed so that the command line can name the volume
  # before the volume exists.
  luksUuid = "5f6bb9c1-1a0b-4c5d-9a57-3f0d6e2a7c11";
in
assert lib.assertMsg (
  initrd.systemd.enable && initrd.systemd.tpm2.enable && initrd.luks.forceLuksSupportInInitrd
) "icefish-tpm2-unlock: the published flavor no longer sets systemd, tpm2 and forceLuksSupportInInitrd in the initrd";
{
  name = "icefish-tpm2-unlock";

  nodes.machine =
    { pkgs, ... }:
    {
      virtualisation = {
        emptyDiskImages = [ 512 ];
        useBootLoader = true;
        mountHostNixStore = true;
        # Only OVMFFull carries the TCG (TPM) support.
        efi.OVMF = pkgs.OVMFFull;
        useEFIBoot = true;
        tpm.enable = true;
      };
      boot.loader.systemd-boot.enable = true;

      boot.initrd = {
        systemd.enable = initrd.systemd.enable;
        systemd.tpm2.enable = initrd.systemd.tpm2.enable;
        luks.forceLuksSupportInInitrd = initrd.luks.forceLuksSupportInInitrd;
        # The published image's driver list (hardware.enableAllHardware, and
        # what the tpm2 switch adds).
        availableKernelModules = initrd.availableKernelModules;
      };
      security.tpm2.enable = true;

      environment.systemPackages = with pkgs; [
        cryptsetup
        tpm2-tools
      ];

      specialisation.boot-luks.configuration = {
        boot.kernelParams = [
          "rd.luks.name=${luksUuid}=cryptroot"
          "rd.luks.options=${luksUuid}=tpm2-device=auto"
        ];
        virtualisation.rootDevice = "/dev/mapper/cryptroot";
      };
    };

  testScript =
    { nodes, ... }:
    let
      boot-luks = nodes.machine.specialisation.boot-luks.configuration.system.build.toplevel;
    in
    # python
    ''
      machine.wait_for_unit("multi-user.target")
      machine.succeed("echo -n supersecret | cryptsetup luksFormat --type luks2 -q --iter-time=1 --uuid ${luksUuid} /dev/vdb -")
      machine.succeed("echo -n supersecret | cryptsetup luksOpen -q /dev/vdb cryptroot")
      machine.succeed("mkfs.ext4 /dev/mapper/cryptroot")
      machine.succeed("PASSWORD=supersecret systemd-cryptenroll --tpm2-pcrs= --tpm2-device=auto /dev/vdb")

      # The token is in the LUKS2 header.
      dump = machine.succeed("cryptsetup luksDump /dev/vdb")
      assert "systemd-tpm2" in dump, dump

      # Nothing answers a passphrase prompt: a boot that reaches multi-user
      # unlocked the root with the TPM2 alone.
      machine.succeed("${boot-luks}/bin/switch-to-configuration boot")
      machine.succeed("sync")
      machine.crash()

      machine.wait_for_unit("multi-user.target")
      assert "/dev/mapper/cryptroot on / type ext4" in machine.succeed("mount")
    '';
}
