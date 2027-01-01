# The TunaOS installer medium's live payload for one desktop, staged the way
# tunaOS installer-medium/Containerfile.live stages it, by tunaOS's own
# scripts from the pinned tunaOS source:
#   - live/usr (units, libexec scripts, polkit) and the post-install hook;
#   - fishermand (daemon/build-fishermand.sh layout and payload list);
#   - the desktop's frontend (frontends/install-frontend.sh, which also checks
#     the frontend contract: autostart entry, readiness stamp, payload list).
# Output: $out/root is the staged FHS tree; $out/share and $out/lib/systemd
# point into it so NixOS picks up the data files and units. The dracut
# modules are left out: the NixOS initrd ports the two initrd units
# (modules/medium-live.nix).
{
  lib,
  runCommand,
  bash,
  python3,
  gnugrep,
  at-spi2-core,
  glib,
  gobject-introspection,
  desktop,
  projectName,
  tunaos,
  fishermand,
  frontend,
}:
let
  # What the installer e2e reads the accessibility tree with
  # (scripts/installer-e2e/atspi_dump_guest.py). NixOS has no python3 on PATH:
  # "env: python3: No such file or directory" (image-installer run 53168591361).
  guestPython = python3.withPackages (ps: [ ps.pygobject3 ]);
  typelibs = lib.makeSearchPath "lib/girepository-1.0" [
    at-spi2-core
    (lib.getLib glib)
    (lib.getLib gobject-introspection)
  ];
in
runCommand "medium-payload-${desktop}"
  {
    nativeBuildInputs = [
      bash
      python3
    ];
    passthru = { inherit frontend; };
  }
  ''
    root=$out/root
    mkdir -p "$root"

    # Containerfile.live: COPY live/usr/ /usr/ and the post-install hook.
    cp -r ${tunaos}/installer-medium/live/usr "$root/usr"
    chmod -R u+w "$root"
    rm -rf "$root/usr/lib/dracut"
    install -Dm0755 ${tunaos}/installer-medium/hooks/medium-install-post "$root/usr/libexec/medium-install-post"
    install -Dm0644 ${tunaos}/installer-medium/hooks/medium-install-post@.service \
      "$root/usr/lib/systemd/system/medium-install-post@.service"

    # daemon/build-fishermand.sh's layout and payload list.
    install -Dm0755 ${fishermand}/libexec/fishermand "$root/usr/libexec/fishermand"
    install -Dm0644 ${fishermand}/share/medium-live/fishermand.ref "$root/usr/share/medium-live/fishermand.ref"
    mkdir -p "$root/usr/share/medium-live/payload.d"
    printf '%s\n' /usr/libexec/fishermand /usr/share/medium-live/fishermand.ref \
      >"$root/usr/share/medium-live/payload.d/fishermand.list"

    # frontends/build-frontend.sh's output layout: MEDIUM_PAYLOAD/<name>/usr.
    work=$TMPDIR/work
    mkdir -p "$work/${frontend.pname}/usr"
    cp -rL ${frontend}/. "$work/${frontend.pname}/usr/"
    chmod -R u+w "$work"
    cp -r ${tunaos}/installer-medium/frontends "$TMPDIR/frontends"
    chmod -R u+w "$TMPDIR/frontends"
    patchShebangs "$TMPDIR/frontends"
    # Icefish keeps gnome-setup, which Nix builds (pkgs/gnome-setup.nix).
    MEDIUM_GNOME_FRONTEND=gnome-setup MEDIUM_PAYLOAD="$work" MEDIUM_FRONTENDS_DIR="$TMPDIR/frontends" \
      bash "$TMPDIR/frontends/install-frontend.sh" ${lib.escapeShellArg desktop} "$root"

    # Containerfile.live's live-identity.sh step: the launcher, the GNOME
    # extension and the polkit action name the project.
    identity="$root/usr/share/tunaos/identity-config.env"
    mkdir -p "''${identity%/*}"
    printf 'TUNAOS_PROJECT_NAME=%q\n' ${lib.escapeShellArg projectName} >"$identity"
    LIVE_IDENTITY_ROOT="$root" bash ${tunaos}/installer-medium/live-identity.sh
    rm "$identity"
    rmdir "''${identity%/*}"

    # A NixOS root has no /usr/bin and no /usr/share/icons. The live session of
    # image-installer run 53092916417 stopped on "/usr/bin/python3: bad
    # interpreter" and "/usr/bin/gnome-setup: No such file or directory".
    patchShebangs "$root"
    substituteInPlace "$root/usr/libexec/medium-live-gnome-setup" \
      --replace-fail /usr/bin/gnome-setup ${frontend}/bin/gnome-setup
    substituteInPlace "$root/usr/share/polkit-1/rules.d/50-tunaos-medium-live.rules" \
      --replace-fail /usr/bin/grep ${gnugrep}/bin/grep
    substituteInPlace "$root/usr/share/applications/org.gnome.Setup.desktop" \
      --replace-fail Icon=/usr/share/ "Icon=$root/usr/share/"

    printf '%s\n' "PATH=${guestPython}/bin GI_TYPELIB_PATH=${typelibs}" \
      >"$root/usr/share/medium-live/guest-python.env"
    env $(cat "$root/usr/share/medium-live/guest-python.env") python3 -c \
      'import gi; gi.require_version("Atspi", "2.0"); from gi.repository import Atspi'

    # Fail here, not on a booted medium: no script may name an interpreter or a
    # program in /usr/bin. Comments may.
    bad=0
    while IFS= read -r -d "" file; do
      IFS= read -r first <"$file" || true
      case "$first" in
      "#!${builtins.storeDir}/"*) ;;
      "#!"*) echo "medium-payload: $file: interpreter outside the store: $first" >&2; bad=1 ;;
      *) continue ;;
      esac
      if sed 1d "$file" | grep -nE '^[^#]*/usr/s?bin/' >&2; then
        echo "medium-payload: $file runs a program from /usr/bin" >&2
        bad=1
      fi
    done < <(grep -rlIZ '^#!' "$root/usr/libexec" "$root/usr/lib/medium-live")
    [ "$bad" = 0 ]

    ln -s root/usr/share "$out/share"
    mkdir -p "$out/lib"
    ln -s ../root/usr/lib/systemd "$out/lib/systemd"
  ''
