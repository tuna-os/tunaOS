# Same pins as tunaOS image-versions.yaml (uupd, uupd_sha256, uupd_units_sha256).
{
  stdenvNoCC,
  fetchurl,
  lib,
}:
let
  # renovate: datasource=github-releases depName=ublue-os/uupd
  version = "v1.5.5";
  unit =
    name: sha256:
    fetchurl {
      url = "https://raw.githubusercontent.com/ublue-os/uupd/${version}/${name}";
      inherit sha256;
      # raw.githubusercontent.com answers 503 for minutes at a time. fetchurl's
      # own three retries end after 7 s; these wait 1, 2, 4 ... 128 s.
      curlOptsList = [
        "--retry"
        "8"
      ];
    };
in
stdenvNoCC.mkDerivation {
  pname = "uupd";
  inherit version;
  src = fetchurl {
    url = "https://github.com/ublue-os/uupd/releases/download/${version}/uupd_Linux_x86_64.tar.gz";
    sha256 = "d8d420a153de11589abad3292eef2131a75ac3487414065a2661a558ef0d027c";
  };
  sourceRoot = ".";
  installPhase = ''
    install -Dm0755 uupd $out/bin/uupd
    install -Dm0644 ${unit "uupd.service" "65dd2b64dcb6a9f77227612aa624ef17fe43b32eb835b51d7d22a22755dc21a8"} $out/lib/systemd/system/uupd.service
    install -Dm0644 ${unit "uupd.timer" "bbb5f098ec33d047bdef571e0bc112364df157e0f92d73e0febab703c4a3c099"} $out/lib/systemd/system/uupd.timer
    install -Dm0644 ${unit "uupd-manual.service" "54d4bc5913b40463b178176d2654163111ea5ac952f88ede4d977fbb0905b5e6"} $out/lib/systemd/system/uupd-manual.service
    # Units name /usr/bin/uupd; NixOS has no /usr/bin.
    sed -i "s|/usr/bin/uupd|$out/bin/uupd|g" $out/lib/systemd/system/*.service
  '';
  meta.platforms = lib.platforms.linux;
}
