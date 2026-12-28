# Same pin as tunaOS build_scripts/install-remora.sh.
{ stdenvNoCC, fetchurl }:
stdenvNoCC.mkDerivation rec {
  pname = "remora";
  # renovate: datasource=github-releases depName=tuna-os/remora
  version = "v0.4.6";
  src = fetchurl {
    url = "https://github.com/tuna-os/remora/releases/download/${version}/remora-linux-amd64";
    sha256 = "835c12d9325446aacb990341cfb44f6c0bfdf1d5ac6e6ed928d81aa7ca61172b";
  };
  dontUnpack = true;
  installPhase = ''
    install -Dm0755 $src $out/bin/remora
  '';
  doInstallCheck = true;
  installCheckPhase = ''
    $out/bin/remora --help | grep -Fq 'Usage: remora <command> [args]'
  '';
}
