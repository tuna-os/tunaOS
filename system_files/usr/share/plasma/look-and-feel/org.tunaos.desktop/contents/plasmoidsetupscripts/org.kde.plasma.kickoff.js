applet.currentConfigGroup = ["General"]
// The TunaOS mark (hicolor apps/tunaos.svg, the variant logo from
// 90-image-info.sh). distributor-logo-symbolic is in no icon theme these
// images ship, and the launcher showed a blank page icon (tunaOS run
// 46176146745, usb-6-desktop-status.png).
applet.writeConfig("icon", "tunaos")
applet.reloadConfig()
