# System GUI: see, update and go back without a terminal

**Status**: design, with a first build. The app is
[tuna-os/tuna-system](https://github.com/tuna-os/tuna-system). No image ships it
yet.

The owner set the goal:

> A typical user of TunaOS should never have to open their terminal.

We start with one section of the updates and undo guide, called
[Look at your system][guide].

## What a person must be able to do

1. See which TunaOS they run: name, version, build date, image fingerprint.
2. See if an update waits, check for one, and restart to finish it.
3. Go back to the previous version with one clear button.
4. See if the disk has encryption and a recovery key. Learn where to keep the key.
5. See Secure Boot and TPM status in plain words.
6. Copy a block of system facts into a request for help.

All six must work the same on GNOME, KDE Plasma, COSMIC, XFCE, niri with
DankMaterialShell, and Pantheon.

## What exists today

This is a snapshot of 2026-11-29. Each row has a link to its source. Nobody has
opened these pages on a TunaOS image yet. Each cell says what the source code
does. It does not say what a screenshot shows.

### In upstream projects

| Project | What it does for bootc images | Source |
|---|---|---|
| GNOME Software | An `rpm-ostree` plugin talks to the `rpm-ostreed` D-Bus service. No bootc plugin. It reads the rollback deployment and has no rollback button. | [plugin source](https://gitlab.gnome.org/GNOME/gnome-software/-/raw/main/plugins/rpm-ostree/gs-plugin-rpm-ostree.c) |
| KDE Discover | An `rpm-ostree` backend since Plasma 5.27. No bootc backend. A proposal exists. | [blog post](https://tim.siosm.fr/blog/2022/11/22/rpm-ostree-support-in-discover), [proposal](https://discuss.kde.org/t/bootc-backend-for-discover/44360) |
| COSMIC | No ostree or bootc updater. The Fedora COSMIC Atomic guide uses the command line. | [Fedora docs](https://docs.fedoraproject.org/en-US/atomic-desktops/updates-upgrades-rollbacks/) |
| Cockpit | `cockpit-bootc` is a third-party module (status, upgrade, rollback). It needs Cockpit and administrator access. | [repository](https://github.com/pbuchan-rh/cockpit-bootc) |
| Bazaar | A Flatpak store. It does not handle system updates. | [Bluefin docs](https://docs.projectbluefin.io/administration/) |
| uupd | The Universal Blue updater. A timer runs it. It has no window. | [repository](https://github.com/ublue-os/uupd) |
| Bazzite Updater | A KDE-style app for Bazzite. It calls `uupd` and a rollback helper. | [docs](https://docs.bazzite.gg/Installing_and_Managing_Software/Updates_Rollbacks_and_Rebasing/bazzite_updater) |
| bootc | Only a command line. No D-Bus, no varlink. The documented way is to run `bootc` and read `bootc status --json`. `bootc status` needs root. | [API page](https://bootc.dev/bootc/bootc-api.7.html), [issue 409](https://github.com/bootc-dev/bootc/issues/409) |
| rpm-ostree | A D-Bus service with polkit actions. Not on every TunaOS base. | [policy file](https://raw.githubusercontent.com/coreos/rpm-ostree/main/src/daemon/org.projectatomic.rpmostree1.policy) |

### In the tuna-os organization

| Part | State |
|---|---|
| `tuna-os/finupdate` | A GTK 4 updater for Bluefin and Universal Blue. The repository is **archived**. It starts `bootc` through `pkexec`, and its polkit rule lets every member of `wheel` run any `bootc` command with no password. We do not reuse that design. |
| `uupd` in the images | The images install `uupd` and enable its timer. `bootc-fetch-apply-updates.timer` is masked. `tunaos-uupd-notify` shows one "Updates failed" notice with a "Try again" action. The image adds one notice, for failed updates. ([install-uupd.sh](../build_scripts/install-uupd.sh)) |
| `tuna-os/fisherman` | `fishermand` is a Varlink service. It authorizes each call with `pkcheck`. It exists for the installer and runs on the live medium. It is not in the installed system. ([docs](https://github.com/tuna-os/fisherman/blob/main/docs/FISHERMAND.md)) |
| `tuna-os/installer` | Five frontends (GNOME, KDE, COSMIC, niri, XFCE) for one backend. [Its parity page](https://github.com/tuna-os/installer/blob/dev/docs/PARITY.md) shows what five separate frontends cost. |
| `tuna-os/remora` | Local package layers on a bootc system. It does not show updates or versions. |
| Bazaar | Preinstalled on every desktop image from the GNOME 51 runtime. ([`flatpak_preinstall`](../tunaos.toml)) |
| Cockpit, GNOME Software, Discover | Not usable. The GNOME images exclude GNOME Software. KDE images hide the Discover launcher. No image installs Cockpit. |

### What a person can do today without a terminal

| Need | GNOME and Tuna Desktop | KDE Plasma | COSMIC | XFCE | niri and DMS | Pantheon |
|---|---|---|---|---|---|---|
| See name and version | Settings, System, About: *OS Name* (`PRETTY_NAME`) and *OS Build* (`IMAGE_VERSION`) | System Settings, About this System: `NAME` and `VERSION_ID`. `BUILD_ID` shows only if `ShowBuild=true` is set. | Settings, System, About: `PRETTY_NAME` | Settings, About Xfce: Xfce version. Which `os-release` fields it shows: unverified. | DMS Settings, About: shows DMS versions, not the OS | Settings, System, Operating System: `NAME` and `VERSION` |
| See build date or image fingerprint | No | No | No | No | No | No |
| See that an update waits | No. Updates run in the background. | No. Discover is hidden and does not know bootc. | No | No | DMS Settings, Software updates: backends include `rpm-ostree`, none for bootc. Result on our image: unverified. | An updates card exists. Result on our image: unverified. |
| Check for updates | No | No | No | No | Same as above | Same as above |
| Restart to finish | Power menu, Restart | Power menu, Restart | Power menu, Restart | Power menu, Restart | Power menu, Restart | Power menu, Restart |
| Go back to the previous version | No. The boot menu at start-up lists it. | No | No | No | No | No |
| Copy system facts | About page, *System Details* copy row (Markdown report) | Copy buttons exist in the About code. Not checked in the QML. | No copy button | Unverified | No copy button | Text can be selected. No copy button. |
| Secure Boot and TPM | Settings, Privacy & Security, Device Security (needs `fwupd`) | Info Center, Firmware Security (needs `fwupd` and `aha`) | No page | No | No | No |
| Disk encryption and recovery key | No page shows it. GNOME Disks is in the image. | No page shows it | No page | No page | No page | No page |
| A password dialog for polkit | Built into the shell | `polkit-kde-agent` | `cosmic-osd` | **None named in the package list. Verify.** | Built into DMS (needs a recent Quickshell); on Yellowfin (EL10), no separate agent package exists and the dialog is unproven | `pantheon-agent-polkit` |

What the table tells us:

- No desktop shows the image fingerprint, the build date, an update that waits,
  or a way back. A person with no terminal cannot do needs 2 to 4 today.
- Two desktops show Secure Boot and TPM in pages that read from `fwupd`. They
  have no row for LUKS. We have not checked that `fwupd` is in every image.
- The About pages read different `os-release` fields. GNOME shows `IMAGE_VERSION`
  as the build. COSMIC reads only `PRETTY_NAME`. KDE can show `BUILD_ID` with
  one switch (`ShowBuild=true` in `/etc/xdg/kcm-about-distrorc`).
  Sources: [GNOME](https://gitlab.gnome.org/GNOME/gnome-control-center/-/raw/main/panels/system/about/cc-about-page.c),
  [KDE](https://raw.githubusercontent.com/KDE/kinfocenter/master/kcms/about-distro/src/main.cpp),
  [COSMIC](https://raw.githubusercontent.com/pop-os/cosmic-settings/master/cosmic-settings/src/pages/system/info.rs),
  [Pantheon](https://raw.githubusercontent.com/elementary/settings-system/main/src/Views/OperatingSystemView.vala),
  [DMS](https://raw.githubusercontent.com/AvengeMedia/DankMaterialShell/master/quickshell/Modules/Settings/AboutTab.qml).
- The package list for XFCE has no polkit agent. Without an agent, no password
  dialog can show. Look in an XFCE image for `xfce-polkit` or `polkit-gnome`
  before the app ships there.

## Decision

Build one small app, **TunaOS System**, as a GTK 4 and libadwaita Flatpak. It
asks a small root helper over D-Bus. The helper asks polkit, then runs `bootc`.

```text
TunaOS System (GTK 4, libadwaita; runs as the user)
      │  D-Bus system bus: org.tunaos.System1
      ▼
tuna-system-helper (root; starts on demand; quits after 60 s idle)
      │  polkit CheckAuthorization for each call
      ▼
bootc status / upgrade --check / upgrade / rollback        systemd-logind: Reboot
```

### Why one app

The installer already has five frontends. Its parity page shows the gaps that
come from that choice. A second family of five apps for a system window would
repeat the cost. One app also gives the same words and the same buttons on every
desktop, which is the goal.

### Why GTK 4 and libadwaita

- Bazaar is a GTK 4 and libadwaita app. Every desktop image preinstalls it from
  the `org.gnome.Platform//51` runtime. An app on that runtime costs no second
  runtime download on any desktop.
- The Flatpak carries the Adwaita icon theme and fonts. The app picks that
  theme itself. A theme from KDE or COSMIC cannot change the icons.
- A Qt or libcosmic app would need its own runtime on the other desktops. The
  preinstall list holds Bazaar, Firefox, Extension Manager, the GTK Office Suite
  and Compass. The suite needs the GNOME 50 runtime and Compass needs
  Freedesktop 26.08. No Qt or COSMIC runtime is in every image.

### Why a Flatpak for the app and a host package for the helper

- The app needs GTK 4 and libadwaita. Only the GNOME images carry them. The
  Flatpak carries them for the rest.
- The helper must run on the host, as root, next to `bootc`. It is one static
  program, a D-Bus service file, a polkit policy and one unit file.

### Why D-Bus and not Varlink

- polkit is a D-Bus service. The caller is a bus name, so polkit finds the
  right process. This holds in a Flatpak sandbox.
- D-Bus starts the helper when the app first calls it. When the app is shut,
  nothing runs as root.
- A Flatpak gets one bus name with `--system-talk-name`. A Varlink socket
  needs a file permission outside the sandbox.
- `fishermand` uses Varlink because the interfaces it serves (`io.systemd.*`)
  are Varlink and it runs on the live medium. Neither reason applies here. We
  keep its good habit: each call has its own polkit action, and no secret goes
  in an action.

### Why not the other options

| Option | Reason against |
|---|---|
| Extend GNOME Software or Discover | Both talk to `rpm-ostree`. Not every TunaOS base has it, and `uupd` drives `bootc`. The GNOME images exclude GNOME Software and the KDE images hide Discover. |
| Cockpit with `cockpit-bootc` | No image installs Cockpit. It needs a web service and a browser, and the module is third party. |
| `finupdate` | Archived. It runs `bootc` through `pkexec` with a passwordless `wheel` rule for any `bootc` argument. It is built for Bluefin. |
| Run `pkexec bootc` from the app | A caller could choose any `bootc` argument, for example a new image. The helper fixes the arguments. |
| Use `rpm-ostreed` | Absent on the Debian, Ubuntu, Arch, openSUSE and Gentoo bases. |
| Read a status file that a service writes (bootc issue 409) | Works for reading only. The app also needs to act, so it needs a service with polkit anyway. |
| One native app per desktop | Five codebases for four pages. See the installer parity page. |

## The helper

`org.tunaos.System1` on the system bus, object `/org/tunaos/System1`.

| Method | Runs as root | polkit action | Default for someone at the screen |
|---|---|---|---|
| `GetStatus() → s` | `bootc status --format=json --format-version=1` | `org.tunaos.System1.read` | allowed |
| `CheckForUpdate() → s` | `bootc upgrade --check`, then status | `org.tunaos.System1.check-for-update` | allowed |
| `InstallUpdate() → s` | `bootc upgrade --quiet`, then status | `org.tunaos.System1.install-update` | administrator password |
| `GoBack() → s` | `bootc rollback`, then status | `org.tunaos.System1.go-back` | administrator password |

Each method returns the text of `bootc status`. The `Operation` property and the
`OperationChanged` signal tell the app which call runs.

Rules that the code and its tests keep:

- No argument comes from the caller. The arguments above never change.
- The helper asks polkit first. If it cannot reach polkit, the call fails.
- One call runs at a time. A second call gets `Error.Busy`.
- The helper checks that the answer from `bootc` is a status document.
- `bootc` runs from `/usr/bin/bootc` with a cleaned environment.
- Errors have four names: `NotAllowed`, `Busy`, `NotImage`, `Failed`. The app
  maps each to one calm sentence. The raw text goes under *Details*.
- Restart does not use the helper. The app calls `systemd-logind` `Reboot`,
  which has its own polkit check.

`bootc rollback` swaps the boot order. A second call undoes it. This gives the
*Undo* button. It also drops an update that waits to install. The Previous
Version page says so before the person confirms.

## The pages

All words live in one file, `crates/core/src/text.rs`. A test fails when a
sentence uses a word that only an administrator knows (bootc, deployment,
rollback, polkit, and others).

| Page | Shows | Buttons | Built |
|---|---|---|---|
| Overview | System name, version, build date, image name, image fingerprint, and one line: *Up to Date*, *Update Available* or *Update Ready* | The line opens Updates. Copy System Information, copy fingerprint | yes |
| Updates | The same line, with a spinner while a call runs | Check for Updates, Download and Install, Restart Now | yes |
| Previous Version | The previous version, or "No Previous Version Yet" on a new install | Go Back, then Restart Now or Undo | yes |
| Disk protection | See below | See below | no |
| Copy system information | A text block with version, update state, kernel, desktop, Secure Boot and TPM. No user name, host name, address or home path. | One button on Overview and in the menu | yes |

An answer of "up to date" needs a check. `bootc` does not record a check. The app checks once when it opens. It says
*Up to Date* only after that check succeeds. Before it, the line reads
*Not Checked Yet*.

### Disk protection page (not built)

Plain words for four facts. Which source gives each:

| Fact | Source | Needs the helper |
|---|---|---|
| Disk is encrypted | `/sys/block/*/dm/uuid` starts with `CRYPT-LUKS` | No |
| A TPM chip is there | `/sys/class/tpm/tpm0` | No |
| Secure Boot is on | EFI variable `SecureBoot` under `/sys/firmware/efi/efivars` | Yes, in a Flatpak (the sandbox hides `/sys/firmware`) |
| A recovery key exists and the TPM unlocks the disk | LUKS key slots and tokens | Yes. Reading the LUKS header needs root. |

Rules for the words:

- Say *recovery key*, not *keyslot* or *token*.
- Say where the key lives: **not on this computer**. The installer shows the
  key once. TunaOS cannot show it again. A person keeps it on paper, in a
  password manager, or on another device.
- Say what a missing key means. After a firmware update or a Secure Boot
  change, the TPM can fail to unlock the disk. Then the passphrase unlocks it.
  Without a passphrase or a key, the data is gone. See [LUKS-TPM.md](LUKS-TPM.md).
- A second helper method, `GetProtection() → s`, returns the four facts as JSON
  with the same polkit pattern. Making a new recovery key is a later change.

## Edge cases and open risks

1. **Automatic updates can undo a go back.** `uupd` runs `bootc upgrade` on a
   timer. After a go back, the next run can stage the newer version again. The
   `bootc rollback` manual says the same. The Previous Version page states that the newer
   version can return. A durable fix is a "pause automatic updates" switch: two
   more helper calls that stop and start `uupd.timer`. **Owner decision.**
2. **The window handles a computer that is not an image system.** `bootc
   status` then reports no booted image, or `bootc` is missing. The app says
   *This Computer Cannot Be Updated Here* and hides the buttons. A unit test reads a
   real `bootc 1.17.1` answer from a container.
3. **A live session is read only.** `bootc` sets `readOnly`. The app says that
   nothing is installed.
4. **A system with local changes** (`incompatible`) shows in the copied facts.
   The Updates page does not explain it yet.
5. **XFCE has no polkit agent in the package list.** See the table above.
6. **`bootc status` blocks while an upgrade holds the lock**
   ([issue 585](https://github.com/bootc-dev/bootc/issues/585)). The helper
   refuses a second call at once. A `uupd` run outside the helper can still
   make a call slow. The app shows the spinner.

## What ships in the images

Nothing yet. The changes below are the whole list. They need the owner's
approval to publish, and a rebuild of the desktop images (the nightly does it).

| # | Change | Where | Blocked on |
|---|---|---|---|
| 1 | Publish the Flatpak `org.tunaos.System` to FlatPark (a PR to `flatpark/flatpark` that repackages per-arch `/app` release tarballs, as Blueshell and the Office Suite are). TunaOS uses no `tuna-os` remote. | `tuna-os/tuna-system`, `flatpark/flatpark` | Owner: publishing |
| 2 | Add `{ id = "org.tunaos.System", branch = "stable", remote = "flatpark" }` to `[flatpak_preinstall] common` and run `python3 scripts/config.py generate-flatpak-policy`. Every desktop image then preinstalls it. | `tunaos.toml`, `build_scripts/desktop/flatpak-preinstall.tsv` | Change 1 |
| 3 | Install the helper. Add `build_scripts/install-tuna-system.sh`, in the style of `install-remora.sh`: a pinned release and a pinned SHA-256 per architecture, checked by `scripts/check-download-checksums.py`. Call it where `install-remora.sh` runs: `26-packages-post.sh` for the dnf bases, and `Containerfile.arch`, `.debian`, `.ubuntu`, `.gentoo`, `.opensuse` and `.wolfi`. Icefish (Nix) needs its own package. The release tarball comes from `scripts/package-helper.sh` in `tuna-system`. It holds a static helper, the D-Bus service and policy files, the polkit policy and the unit. | `build_scripts/`, the Containerfiles | Owner: a tagged release of `tuna-system`. Then run `python3 scripts/check-download-checksums.py --fix --only tuna-system`. |
| 4 | Show the build on the KDE About page: `ShowBuild=true` in `/etc/xdg/kcm-about-distrorc`. Pull request [#5202](https://github.com/tuna-os/tunaOS/pull/5202). | `build_scripts/desktop/kde-set-look-and-feel.sh` | Nothing |
| 5 | Check for a polkit agent on XFCE. | `[desktops.xfce]` package lists | A look at a built XFCE image |

Change 2 is the draft pull request [#5203](https://github.com/tuna-os/tunaOS/pull/5203), until change 1 exists. Change 3 is a draft too. Its checksums need a release.

## Evidence and limits

- The data layer has unit tests over `bootc status` documents. `not-booted.json`
  is real output of `bootc 1.17.1` from a container. The other fixtures follow
  bootc's stable JSON schema, and a test checks each one against that schema.
- The helper has unit tests over a fake polkit and a fake `bootc`. A denied call
  never reaches `bootc`. The arguments never change. One call runs at a time.
- CI draws every page on a virtual display. It keeps the pictures as an artifact.
- **One test by hand on a booted system, 2026-12-22.** The app (Flatpak) and the
  helper ran together in a virtual machine from the published `yellowfin:gnome`
  images of 2026-12-20 and 2026-12-21, with bootc 1.17.5 and SELinux enforcing.
  - These worked: status, the check, an update to the newer image, the restart
    into it, going back, *Undo*, and the restart into the older image.
  - A person without administrator rights was asked for an administrator's
    password. Without it, nothing changed.
  - With the network cut in the download, `bootc` gave up after 3 minutes.
    Nothing was staged, and a later update worked.
  - The test found that an update with a new SELinux type always failed. The helper
    unit now runs in a context that can write such a label
    ([tuna-system#30](https://github.com/tuna-os/tuna-system/pull/30)).
- **Not tested:** any other base or desktop, `aarch64`, and real hardware. No CI job
  boots an image with the helper.

[guide]: https://tunaos.org/docs/install-guide/updates-and-undo#look-at-your-system
