# Boot one installed image many times and record every stall (#5488).
#
# The published-boot and install-boot tests sometimes stop after
# "Starting Switch Root...": the console prints nothing more, and the same
# image boots on a rerun. One boot per job is too few to study that. This
# test installs the image once, as published-boot does, and then boots
# `boots` throwaway qcow2 overlays of the disk in plain QEMU, one after
# another. Each boot must reach the serial getty's banner in
# `stallAfter` seconds. When a boot stalls, the test collects:
#   - the vCPU state from the QEMU monitor (is the guest running or idle),
#   - sysrq w, t and l task dumps (printed only by the debug arm, which has
#     sysrq_always_enabled and ignore_loglevel),
#   - whether a key on the serial console, then a key on the keyboard, lets
#     the boot go on. systemd#35499 reports boots that stop at switch-root
#     and continue on a key press.
# The summary line of each boot starts with "=== boot-loop". The test fails
# if any boot stalled, so that the job shows the count.
{
  # The flake.nix boot-loop arm: a name, and the image built with its kernel
  # command line.
  arm,
  image,
  brand,
  boots ? 40,
  stallAfter ? 120,
}:
{ pkgs, lib, ... }:
let
  ovmf = pkgs.OVMF.fd;
  banner = "Welcome to ${lib.escapeRegex brand.name} .* - ttyS0";
in
{
  name = "${brand.id}-boot-loop-${arm}";

  nodes.installer =
    { pkgs, ... }:
    {
      virtualisation = {
        emptyDiskImages = [ 24576 ];
        diskSize = 32768;
        memorySize = 4096;
        cores = 4;
        podman.enable = true;
      };
      environment.systemPackages = [ pkgs.skopeo ];
    };

  testScript = ''
    import json, os, shutil, subprocess, time

    installer.start()
    installer.wait_for_unit("multi-user.target")
    installer.succeed(
      "skopeo copy --quiet oci:${image}:latest containers-storage:${brand.image}:loop >&2",
      timeout=1800,
    )
    installer.succeed(
      "podman run --rm --privileged --pid=host -v /dev:/dev"
      " --security-opt label=type:unconfined_t"
      " ${brand.image}:loop"
      " bootc install to-disk --composefs-backend --filesystem ext4 --bootloader systemd"
      " --generic-image --wipe /dev/vdb >&2",
      timeout=1800,
    )
    installer.shutdown()
    disk = installer.state_dir / "empty0.qcow2"

    def boot(n):
      overlay = installer.state_dir / f"loop{n}.qcow2"
      subprocess.run(
        ["${pkgs.qemu_kvm}/bin/qemu-img", "create", "-q", "-f", "qcow2",
         "-b", str(disk), "-F", "qcow2", str(overlay)],
        check=True,
      )
      vars_n = installer.state_dir / f"OVMF_VARS{n}.fd"
      shutil.copy("${ovmf}/FV/OVMF_VARS.fd", vars_n)
      os.chmod(vars_n, 0o644)
      m = create_machine(
        "${pkgs.qemu_kvm}/bin/qemu-system-x86_64"
        " -machine q35,accel=kvm:tcg -cpu max -m 4096 -smp 4"
        " -drive if=pflash,format=raw,readonly=on,file=${ovmf}/FV/OVMF_CODE.fd"
        f" -drive if=pflash,format=raw,file={vars_n}"
        f" -drive file={overlay},format=qcow2,if=virtio"
        " -vga none -device virtio-gpu-pci"
        " -nic user,model=virtio-net-pci",
        name=f"boot{n}",
      )
      m.start(allow_reboot=False)
      return m

    def reaches_banner(m, seconds):
      try:
        m.wait_for_console_text(r"${banner}", timeout=seconds)
        return True
      except Exception:
        return False

    results = []
    for n in range(1, ${toString boots} + 1):
      m = boot(n)
      start = time.monotonic()
      try:
        if reaches_banner(m, ${toString stallAfter}):
          results.append({"boot": n, "result": "ok", "seconds": round(time.monotonic() - start, 1)})
          print(f"=== boot-loop ${arm} {n}: ok in {results[-1]['seconds']} s")
          continue

        print(f"=== boot-loop ${arm} {n}: STALL, no banner in ${toString stallAfter} s")
        for cmd in ("info status", "info cpus", "info registers -a"):
          try:
            print(f"=== monitor: {cmd}\n" + m.send_monitor_command(cmd))
          except Exception as e:
            print(f"=== monitor: {cmd} failed: {e}")
        try:
          print("=== screen text\n" + m.get_screen_text())
        except Exception as e:
          print(f"=== screen text failed: {e}")
        m.screenshot(f"stall-${arm}-{n}")
        # Task states. The output reaches the serial console through printk.
        for key in ("alt-sysrq-w", "alt-sysrq-t", "alt-sysrq-l"):
          m.send_monitor_command(f"sendkey {key}")
          time.sleep(5)
        time.sleep(10)
        # Does input let it go on? First the serial console, then the
        # keyboard (the VT).
        how = "none"
        m.send_console("\n")
        if reaches_banner(m, 60):
          how = "serial-key"
        else:
          m.send_key("ret")
          if reaches_banner(m, 60):
            how = "vt-key"
        print(f"=== boot-loop ${arm} {n}: after the stall, resumed by: {how}")
        results.append({"boot": n, "result": "stall", "resumed_by": how})
      finally:
        m.crash()

    stalls = [r for r in results if r["result"] == "stall"]
    summary = {"arm": "${arm}", "boots": len(results), "stalls": len(stalls), "results": results}
    print("=== boot-loop summary " + json.dumps(summary))
    with open(os.path.join(installer.out_dir, "boot-loop-${arm}.json"), "w") as f:
      json.dump(summary, f, indent=1)
    t.assertEqual(stalls, [], f"{len(stalls)} of {len(results)} boots stalled")
  '';
}
