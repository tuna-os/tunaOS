# Public lookup trust material

`debian-trixie.pgp` is the public Debian archive keyring from the exact flounder
base image in `config/package-observations/flounder-amd64.json`. Its SHA-256 is
`506b815cbb32d9b6066b4a2aa524071e071761e7e7f68c3ac74f3061ba852017`.
The observation records the verified OCI index, amd64 manifest, layer digest,
source files and keyring bytes. No image code was run to collect these files.

The catalog permits only the declared primary fingerprints, including valid
signing subkeys. Other certificates in this archive keyring do not become lookup
trust roots. Search never installs the file into system trust or imports it into
a user keyring. A key change needs a separate review; a failed signature does not
trigger key retrieval.

`tailscale-trixie.gpg` is the public package signing key served by the exact
source URL configured in `build_scripts/20-packages.sh`:
`https://pkgs.tailscale.com/stable/debian/trixie.noarmor.gpg`. Its SHA-256 is
`3e03dacf222698c60b8e2f990b809ca1b3e104de127767864284e6c228f1fb39`;
the allowed primary fingerprint is
`2596A99EAAB33821893C0A79458CA832957F5868`. The reviewed target observation
binds that source claim to the source-configuration files. The key remains
lookup-only and is never installed or imported. The collector fetches the
declared URL only to require byte identity with these reviewed bytes before
trusting metadata.

`ubuntu-resolute.gpg` is `usr/share/keyrings/ubuntu-archive-keyring.gpg` from
the exact grouper base image in `config/package-observations/grouper-amd64.json`.
Its SHA-256 is
`80a36b0a6de2f69f49d2df75ef473ccde121e9e190b9ea01d20a4f63778d5c31`; the allowed
primary fingerprint is `F6ECB3762474EDA9D21B7022871920D1991BC93C`. The
`ubuntu-keyring` copyright file states that the keys do not fall under any
copyright.

The Grouper catalog reuses `tailscale-trixie.gpg`:
`https://pkgs.tailscale.com/stable/ubuntu/noble.noarmor.gpg` served the same
bytes on 2027-01-01.

The Tailscale InRelease fixture under `tests/fixtures/package-catalog` was
retrieved from
`https://pkgs.tailscale.com/stable/debian/dists/trixie/InRelease` on
2026-10-24. Its SHA-256 is
`65b731b93c7cdbdd84d90bdc665b0162d34affda38e59b24423277b8b31a17b9`.
It is deterministic signature/format evidence, not a current freshness claim.

Debian's `debian-archive-keyring` copyright file states that the keys themselves
are not copyrighted. No GPL package support scripts are included here.
GnuPG is a separately installed native verifier; this repository does not vendor
or install it. Debian archive authentication and key provenance are described at:

- https://ftp-master.debian.org/keys.html
- https://manpages.debian.org/trixie/apt/apt-secure.8.en.html
- https://sources.debian.org/src/debian-archive-keyring/

The public InRelease fixture under `tests/fixtures/package-catalog` is the frozen
Debian trixie signed metadata with SHA-256
`0584fba32e13e0ab8285fb16c27adea1ec03a73669c18702821094fd6ca86675`.
It contains archive identity and checksum facts, not package payloads. Tests use
it for real signature/tamper checks without network access. It is not a freshness
claim: dynamic updates/security metadata must pass current signed expiry checks.

## Image-build repository keys

`opensuse-virtualization-containers.asc` is the OBS `Virtualization:/containers`
signing key from
`https://download.opensuse.org/repositories/Virtualization:/containers/openSUSE_Tumbleweed/repodata/repomd.xml.key`.
Its SHA-256 is
`391771f2f708b53ec9fd458f60ffab5ceec4dc142a5fb556d413cecf95e712db`, and its
primary fingerprint is `55A0B34D49501BB7CA474F5AA193FBB572174FC2`.
`Containerfile.opensuse` imports this file before adding the repository.

`packman.asc` is the PackMan Project signing key from
`https://ftp.gwdg.de/pub/linux/misc/packman/suse/openSUSE_Tumbleweed/Essentials/repodata/repomd.xml.key`.
Its SHA-256 is
`2ce15be80b0c25de408aca9d9a552d0e5291cac92db0c1532b5a957bd0340418`, and its
primary fingerprint is `F8875B880D518B6B8C530D1345A1D0671ABD1AFB`.
`Containerfile.opensuse` imports this file before adding `packman-essentials`.

This copy expires on 2027-03-31. PackMan moves that date on the same key, so
before then, download the URL above again, check that the primary fingerprint is
the same, and update this file and the SHA-256 here and in the test.

`cachyos.asc` is the CachyOS signing key (`CachyOS <admin@cachyos.org>`) with
primary fingerprint `882DCFE48E2051D48E2562ABF3B607488DB35A47` and SHA-256
`5a6d85ea666bca391d85827ff5e2016406c77e7b6e055690dbd76c2bac089a8c`.
`build_scripts/overlay/cachyos.sh` adds and signs this key before verifying the
pinned CachyOS bootstrap packages.
