#!/usr/bin/env bats

REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"

# The Application Launcher icon must name an icon the image ships. With
# "distributor-logo-symbolic" (in no theme of these images) the panel showed a
# blank page icon (albacore:kde run 46176146745, usb-6-desktop-status.png).
@test "kickoff names the TunaOS icon that the image installs in hicolor" {
  local f icon
  for f in "${REPO_ROOT}"/system_files/usr/share/plasma/look-and-feel/org.tunaos*/contents/plasmoidsetupscripts/org.kde.plasma.kickoff.js; do
    icon="$(sed -n 's/^applet.writeConfig("icon", "\([^"]*\)").*/\1/p' "$f")"
    [ "$icon" = "tunaos" ]
  done
  [ -f "${REPO_ROOT}/system_files/usr/share/icons/hicolor/scalable/apps/tunaos.svg" ]
  grep -q '/usr/share/icons/hicolor/scalable/apps/tunaos.svg' "${REPO_ROOT}/build_scripts/90-image-info.sh"
}
