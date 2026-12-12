# Same pin as tunaOS build_scripts/install-remora.sh.
{ stdenvNoCC, fetchurl }:
let
  assets = {
    x86_64-linux = {
      arch = "amd64";
      sha256 = "835c12d9325446aacb990341cfb44f6c0bfdf1d5ac6e6ed928d81aa7ca61172b";
    };
    aarch64-linux = {
      arch = "arm64";
      sha256 = "65aa32d781825fab5ed1397fce557bd2248f6210ead19e1ab57931457c8287f3";
    };
  };
  asset = assets.${stdenvNoCC.hostPlatform.system};
in
stdenvNoCC.mkDerivation rec {
  pname = "remora";
  version = "v0.4.6";
  src = fetchurl {
    url = "https://github.com/tuna-os/remora/releases/download/${version}/remora-linux-${asset.arch}";
    inherit (asset) sha256;
  };
  dontUnpack = true;
  installPhase = ''
    install -Dm0755 $src $out/bin/remora
  '';
  doInstallCheck = true;
  installCheckPhase = ''
    $out/bin/remora --help | grep -Fq 'Usage: remora <command> [args]'
  '';
  meta.platforms = builtins.attrNames assets;
}
