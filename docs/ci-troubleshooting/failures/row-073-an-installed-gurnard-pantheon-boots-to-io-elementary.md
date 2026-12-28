---
symptom: "An installed **gurnard:pantheon** boots to io.elementary.greeter with no user card and no way to create one; strict first boot cannot find the installed account (the bundled GTK4 installer has no account step)"
area: "installer"
legacy_row: 73
---

# An installed gurnard:pantheon boots to io.elementary.greeter with no user card and no way …

**Symptom:** An installed **gurnard:pantheon** boots to io.elementary.greeter with no user card and no way to create one; strict first boot cannot find the installed account (the bundled GTK4 installer has no account step)

**Root cause:** io.elementary.greeter 8.1.2 (`src/MainWindow.vala` `load_users`) launches `io.elementary.initial-setup` when LightDM lists no users — that is Pantheon's only account-creation path. Nothing in `desktops.pantheon` pulled it in: `io.elementary.greeter` depends only on settings-daemon/lightdm/numlockx and recommends `elementary-default-settings`; only the absent `elementary-desktop` metapackage depends on it. Streaming every layer of `ghcr.io/tuna-os/gurnard:pantheon` (amd64 `sha256:ea40deed…`, 2026-11-06) found `usr/sbin/io.elementary.greeter` and no `initial-setup` path

**Fix:** List `io.elementary.initial-setup` (noble build 8.0.1 in `ppa:elementary-os/stable`) in `desktops.pantheon.packages.apt.required`. Its polkit rule lets the `lightdm` greeter user create the account and set the hostname
