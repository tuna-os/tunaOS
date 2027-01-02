# TPM2 unlock of a LUKS2 root in the systemd initrd (#5486). The machine makes
# a LUKS2 volume, enrols a TPM2 token with systemd-cryptenroll, reboots into
# it, and must reach multi-user with no passphrase typed. The initrd settings
# are the ones modules/medium-live.nix sets. Modelled on nixpkgs
# nixos/tests/systemd-initrd-luks-tpm2.nix.
{ lib, ... }:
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
        systemd.enable = true;
        systemd.tpm2.enable = true;
        luks.forceLuksSupportInInitrd = true;
        availableKernelModules = [ "tpm_tis" ];
      };
      security.tpm2.enable = true;

      environment.systemPackages = with pkgs; [
        cryptsetup
        tpm2-tools
      ];

      specialisation.boot-luks.configuration = {
        boot.initrd.luks.devices = lib.mkVMOverride {
          cryptroot = {
            device = "/dev/vdb";
            crypttabExtraOpts = [ "tpm2-device=auto" ];
          };
        };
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
      machine.succeed("echo -n supersecret | cryptsetup luksFormat --type luks2 -q --iter-time=1 /dev/vdb -")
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
