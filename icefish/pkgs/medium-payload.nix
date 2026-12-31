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
  desktop,
  tunaos,
  fishermand,
  frontend,
}:
runCommand "medium-payload-${desktop}"
  {
    nativeBuildInputs = [ bash ];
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

    patchShebangs "$root/usr/libexec"

    ln -s root/usr/share "$out/share"
    mkdir -p "$out/lib"
    ln -s ../root/usr/lib/systemd "$out/lib/systemd"
  ''
