# fishermand, the installer daemon of the TunaOS image installer (ADR 0018).
# Same build as tunaOS installer-medium/daemon/build-fishermand.sh: the Go
# module fisherman/fisherman of tuna-os/installer at tunaOS's fisherman_ref,
# CGO off, installed as libexec/fishermand. The source is the flake input
# `installer`, pinned to that commit; move both pins together.
{
  lib,
  buildGoModule,
  src,
  rev,
}:
buildGoModule {
  pname = "fishermand";
  version = "0-unstable-${builtins.substring 0 7 rev}";
  inherit src;
  modRoot = "fisherman/fisherman";
  subPackages = [ "cmd/fishermand" ];
  # The module has no dependencies (no go.sum).
  vendorHash = null;
  env.CGO_ENABLED = "0";
  ldflags = [
    "-s"
    "-w"
  ];
  postInstall = ''
    install -Dm0755 $out/bin/fishermand $out/libexec/fishermand
    rm -r $out/bin
    install -d $out/share/medium-live
    echo ${rev} > $out/share/medium-live/fishermand.ref
  '';
  meta = {
    description = "TunaOS installer daemon (io.systemd.SysInstall-compatible Varlink API)";
    homepage = "https://github.com/tuna-os/installer";
    platforms = lib.platforms.linux;
    mainProgram = "fishermand";
  };
}
