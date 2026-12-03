---
tags: [variants, build]
---

# variant

A base-distro line of TunaOS images, named after a fish. The id is the image name (`ghcr.io/tuna-os/<variant>`). A `[variants.<id>]` table in `tunaos.toml` defines each variant, and the generated `.github/build-config.yml` copies it to `variants[]`.

yellowfin = AlmaLinux Kitten 10; albacore = AlmaLinux 10; skipjack = CentOS Stream 10; wahoo = Fedora ELN (EL11 preview); bonito = Fedora 44; bonito-rawhide = Fedora Rawhide; hummingbird = Project Hummingbird (hardened Rawhide fork, no desktop by design; see `docs/HUMMINGBIRD.md`); sailfin = openSUSE Tumbleweed; guppy = Gentoo; gurnard = Ubuntu 24.04 + Pantheon; grouper = Ubuntu 26.04; stingray = Ubuntu's current interim (non-LTS) release, tracked through `ubuntu:rolling`; marlin = Arch (CachyOS kernel overlay); flounder = Debian 13; flounder-sid = Debian Sid; wolffish = Wolfi (apk; boot stack and desktops from tunaos-packages `wolfi/`, tunaOS#5345).
