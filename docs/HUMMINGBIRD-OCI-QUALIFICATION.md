# Hummingbird OCI package repo qualification

**Status:** two verdicts, from
[run 52887037765](https://github.com/tuna-os/tunaos/actions/runs/52887037765):

- [#5928](https://github.com/tuna-os/tunaos/issues/5928) (one run keeps the
  digest, Cosign output, deny proof, package diff and boot result): **proven**
  for `gnome`.
- [#5926](https://github.com/tuna-os/tunaos/issues/5926) (the qualification):
  **did NOT pass**. `tuna` failed to build from the OCI repository, and `cosmic`
  and `gnome` built with a different package set.

See [Result](#result-run-52887037765).

[#5926](https://github.com/tuna-os/tunaos/issues/5926) asks whether a fresh
consumer can build the Hummingbird x86_64 desktops from the signed repository
`ghcr.io/tuna-os/tunaos-packages:hummingbird-x86_64`. Image builds do not read
it today: they read `tunaos-repo/hummingbird-20251124-x86_64` through
[the GHCR shim](adr/0019-packages-from-ghcr.md). This harness changes neither
`tunaos.toml`, the Containerfiles nor any image pin.

## Run it

```bash
gh workflow run qualify-hummingbird-oci.yml --ref <branch>
# one flavor, one exact digest
gh workflow run qualify-hummingbird-oci.yml --ref <branch> \
  -f flavors='["gnome"]' -f digest=sha256:<digest>
```

It pushes, signs and publishes nothing.

## What it does

The live tag is resolved to a digest once. Each flavor (`cosmic`, `gnome`,
`tuna`) is then built twice from the same commit, on two runners with no layer
cache:

| Arm | `hummingbird/20251124-x86_64/` is read from |
|---|---|
| control | the `tunaos-repo` mirror on GHCR, as production builds do |
| candidate | the OCI repository, verified and then served by `ghcr-repo-shim.py --local` |

The issue asks for a comparison with "the current R2-backed build". The R2
bucket was deleted on 2026-12-19, so the control arm replaces it.

Before the candidate builds, these must all pass, with no unsigned fallback:

1. `cosign verify` for the identity
   `tuna-os/tunaos-packages/.github/workflows/publish-build-chain-rpms.yml@refs/heads/main`.
2. The producer's transport tool, pinned by commit and SHA-256.
3. `repomd.xml.asc` and every RPM signature against
   `experiences/tuna/tideforge-public.gpg`.

The candidate also fails if its shim log shows a read of the mirror, or if it
built without `repodata/repomd.xml.asc` served from the override. Its build sets
`repo_gpgcheck=1` and `gpgcheck=1` on `tunaos-hummingbird`. Production builds
keep `repo_gpgcheck=0`.

The signing key is the committed one, not one from the artifact: the artifact
holds RPMs and `repodata/` only. Check 3 proves that this key signed them.

## R2 deny (#5928)

Before the candidate build, iptables drops every DNS question from the runner and
its containers for `repo.tunaos.org`, `download.tunaos.org`, `r2.dev` and
`r2.cloudflarestorage.com`, with their subdomains. One control lookup per name
runs on the runner and one in a container of the base image, on the network and
resolver of the build. The runner's must be counted in `OUTPUT` and the
container's in `PREROUTING` (`deny-control.txt`), then the counters are reset.
After the build, any counted packet fails the arm; `deny-proof.txt` holds the
counters.
The deny is by name, so it does not see a connection to a literal IP address.
[Run 52887037765](#result-run-52887037765) is the first recorded run with the
deny and `repo_gpgcheck=1`.

The transport pin is newer than the one in `rpm_rehearsal.json`. The live tag
has two layers (repodata, then the whole tree), and the older tool accepts one.

## Boot evidence

After a good build and package inventory, the `gnome` and `tuna` candidate
images are booted on the same runner with `scripts/corral-boot-gate.sh` (ext4;
`tuna` also gets the GDM login check). The candidate artifact holds `boot/`:
`serial.log`, screenshots, `timelapse.webm`, `corral/result.json` and
`corral/diagnostics/`, also when the boot fails. Control images are not booted.

In run 52887037765 the `gnome` boot is **proven** and the `tuna` boot is **not
run**, because its build failed.

`cosmic` is **not booted**, because hosted runners have no DRM render node. Its
boot result is `not-run`, never a pass.

## Read the result

| Verdict | Meaning |
|---|---|
| `same-package-set` | Both arms built; `rpm -qa` (name, EVR, arch) is equal |
| `package-set-differs` | Both arms built; the lists are in the comparison artifact |
| `candidate-only-failure` | The candidate build failed and the control built |
| `control-only-failure` | The control build failed and the candidate built |
| `both-arms-failed` | Neither built, so the candidate repository is not isolated as the cause |
| `harness-error` | Verification, isolation or evidence collection failed |

`comparison.json` also has `boot` (`passed`, `failed` or `not-run` per arm) and
`overall`:

| `overall` | Meaning |
|---|---|
| `pass` | `same-package-set`, and the `gnome` or `tuna` candidate booted |
| `boot-not-run` | `same-package-set` on `cosmic`; the job is green, but boot is unproven |
| `fail` | Any other verdict, or a failed or missing `gnome` or `tuna` candidate boot |

Of the verdicts, only `same-package-set` can pass. Both arms also read live upstream repositories,
so a difference in a package that TunaOS does not build can be upstream drift.

Artifacts (30 days): the digest, Cosign output, deny files, shim logs, build log,
`rpm-qa.tsv` and `status.json` of each arm, `boot/` of the booted candidates,
and `comparison.json` per flavor.

## Result: run 52887037765

Package repository, the same digest in all six arms (`digest.txt`):
`ghcr.io/tuna-os/tunaos-packages@sha256:2b17863ab1fbbe6eb9b6556d146afe09a320642fd065f6211d73e79621a49a76`.
The control arms read the mirror `tunaos-repo/hummingbird-20251124-x86_64` at
`sha256:18b47d24b13445394171df279f3d33cd9e982947f87b9ab52da43e19a16ff6ce`. The control arm stands in for
the R2-backed build, because the R2 bucket was deleted.

In all three candidate arms:

- **Cosign:** `cosign verify` **proven**, for the certificate identity
  `https://github.com/tuna-os/tunaos-packages/.github/workflows/publish-build-chain-rpms.yml@refs/heads/main`
  (issuer `https://token.actions.githubusercontent.com`). `cosign-verify.txt`
  lists the checks; the identity is the one the harness passes to Cosign.
- **Signatures:** `repomd.xml.asc` and every RPM signature verified
  (`verify.log`). The key is the committed
  `experiences/tuna/tideforge-public.gpg`, because the artifact holds none.
- **R2 deny:** **proven**. `deny-control.txt` counts every control lookup, for
  each of the four names: 2 packets in `OUTPUT` and 4 in `PREROUTING`, IPv4 and
  IPv6 together. `deny-proof.txt` shows 0 packets on all 32 rules after the
  build.
- **Shim isolation:** passed. No shim log shows a read of the mirror.

| Flavor | Control | Candidate | Verdict | Control only / candidate only | Candidate boot |
|---|---|---|---|---|---|
| `cosmic` | built | built | `package-set-differs` | 255 / 187 | not run |
| `gnome` | built | built | `package-set-differs` | 7 / 7 | **proven** |
| `tuna` | built | **failed** | `candidate-only-failure` | not compared | not run |

`comparison.json` has `overall: fail` for all three flavors.

### gnome boot

The candidate image
(`sha256:1dd2a1bf02e2ffbc6194c0698724d578830c95a1d9292aadc946455526ac5be6`) booted
under QEMU through `corral-boot-gate.sh`. `boot/corral/result.json` says
`passed`. The serial log has `TUNAOS_DESKTOP_CONTRACT_OK desktop=gnome` and
`TUNAOS_INSTALL_CHECKS_RESULT pass=16 fail=0`. `boot/10-ready.png` shows the
GNOME Initial Setup welcome screen. SSH did not answer within 1 minute, so
readiness comes from the console marker. No user logged in.

### Package differences

Each of the 7 `gnome` rows is one package at two versions. The candidate has
the newer version or the `.bfin1` build:

| Package | Control | Candidate |
|---|---|---|
| `desktop-backgrounds-gnome` | `0:45.0.0-1.fc43` | `0:45.0.0-1.bfin1` |
| `f45-backgrounds-base` | `0:45.0.3-1.fc43` | `0:45.0.4-1.bfin1` |
| `f45-backgrounds-gnome` | `0:45.0.3-1.fc43` | `0:45.0.4-1.bfin1` |
| `f45-backgrounds-gnome-time-of-day` | `0:45.0.3-1.fc43` | `0:45.0.4-1.bfin1` |
| `fzf` | `0:0.74.3-1.bfin1` | `0:0.76.0-1.bfin1` |
| `just` | `0:1.57.0-1.fc43` | `0:1.60.0-1.bfin1` |
| `xfsprogs` | `0:7.1.1-1.1.fc43` | `0:7.3.0-1.1.bfin1` |

`cosmic` has 187 packages at another version and 68 that only the control has.
The package names and versions, for `cosmic` and `gnome`, are the same as in
[run 51924833259](#result-run-51924833259). That run's lists and classes follow.
The repository indexes of the two new digests were not read.

### tuna

The candidate build could not resolve its desktop package:
`No match for argument: tuna-desktop-1.0.0~beta.3-1.bfin1`. There is no `tuna`
package list to compare and no `tuna` boot. The control arm built, with that
version installed.

## Result: run 51924833259

Package repository, the same digest in all six arms:
`ghcr.io/tuna-os/tunaos-packages@sha256:8c0812d77dcdca35d9d19a82cb1a34b2f34496a2f3f33934375266f99ef70790`.
The control arms read the mirror `tunaos-repo/hummingbird-20251124-x86_64` at
`sha256:7d98d7adbb9cbad257b842be57718695a6be96f88de475fd514b131a9c3eb843`.

In all three candidate arms, `cosign verify` passed and so did the native check
(`repomd.xml.asc` and every RPM signature). The isolation check passed too.

| Flavor | Control | Candidate | Verdict | Control only / candidate only |
|---|---|---|---|---|
| `cosmic` | built | built | `package-set-differs` | 255 / 187 |
| `gnome` | built | built | `package-set-differs` | 7 / 7 |
| `tuna` | built | **failed** | `candidate-only-failure` | not compared |

No failure or difference was traced to the harness, so the harness is unchanged.

### tuna

The candidate build log ends each of its 3 attempts in `install-desktop.sh tuna`
with `No match for argument: tuna-desktop-1.0.0~beta.3-1.bfin1`, with
`utah-packages`, `tunaos-hummingbird` and `public-hummingbird-x86_64-rpms`
loaded. The control arm built. The logs do not say why the name did not match.

The repository indexes do. They are not part of the run artifacts: they were
read from GHCR on 2026-12-26, at the two digests above. The OCI repository holds
only `tuna-desktop-1.0.0~beta.4-1.bfin1`. The mirror holds beta.1, beta.2 and
beta.3, and the `tuna` profile in `tunaos.toml` requires beta.3.

### cosmic and gnome

No package installed in both arms from an upstream repository (`utah-packages` or
the public Hummingbird repository) changed version. Upstream drift is not shown
for any row. It is not ruled out for class H or for the three `utah-packages` rows
in class G (`double-conversion`, `glx-utils`, `tslib`): those 16 packages are in
the control from an upstream repository and absent from the candidate, and why is
**undetermined**. Source repositories come from the dnf tables in `build.log`.
"In the mirror" and "in the OCI repo" come from the two indexes above.

| Class | What it is | cosmic | gnome |
|---|---|---|---|
| A | TunaOS build **missing** in the OCI repo: control installed `.fc43`, candidate `.bfin1` of the same package. The mirror has both and dnf ranks `fc43` higher; the OCI repo lacks the `.fc43` build | 97 | 1 |
| B | The OCI repo has a **newer** TunaOS build that the mirror does not have | 70 | 6 |
| D | The OCI repo has a package the mirror does not have, and it **replaces** the `utah-packages` one (priority 5 against 6). `orca` and `liblouis*` / `python3-louis` go **backwards** | 12 | 0 |
| E | Candidate took a newer `utah-packages` build although the OCI repo has the control's exact version: **undetermined** | 7 | 0 |
| F | Control only, and the OCI repo has that exact version, so it is not missing. Why the candidate did not install it is **undetermined** | 34 | 0 |
| G | The OCI repo has the name but **not the control's version**. `hwinfo-libs` came from `utah-packages` instead; the other 21 were not installed, and why is **undetermined** | 22 | 0 |
| H | Control only, from `utah-packages` or the upstream repository, and not in the OCI repo. Not a TunaOS build; which dependency chain dropped it is **undetermined** | 13 | 0 |

For class F, one lead: `cosmic-settings-daemon` (the same version in both arms)
recommends `qt6ct`. The control installed it as a weak dependency and the
candidate did not, although the OCI index lists it.

Columns: class, package, control EVR, candidate EVR (`-` = not installed). The
source is `T` (`tunaos-hummingbird`: mirror or OCI repo), `U` (`utah-packages`)
or `P` (`public-hummingbird-x86_64-rpms`).

<details><summary><code>gnome</code> package differences</summary>

```text
A  desktop-backgrounds-gnome          0:45.0.0-1.fc43 (T)   0:45.0.0-1.bfin1 (T)
B  f45-backgrounds-base               0:45.0.3-1.fc43 (T)   0:45.0.4-1.bfin1 (T)
B  f45-backgrounds-gnome              0:45.0.3-1.fc43 (T)   0:45.0.4-1.bfin1 (T)
B  f45-backgrounds-gnome-time-of-day  0:45.0.3-1.fc43 (T)   0:45.0.4-1.bfin1 (T)
B  fzf                                0:0.74.3-1.bfin1 (T)  0:0.76.0-1.bfin1 (T)
B  just                               0:1.57.0-1.fc43 (T)   0:1.60.0-1.bfin1 (T)
B  xfsprogs                           0:7.1.1-1.1.fc43 (T)  0:7.3.0-1.1.bfin1 (T)
```

</details>

<details><summary><code>cosmic</code> package differences</summary>

```text
A  ModemManager-glib                     0:1.24.2-1.fc43 (T)                      0:1.24.2-1.bfin1 (T)
A  accountsservice                       0:26.27.3-1.fc43 (T)                     0:26.27.3-1.bfin1 (T)
A  accountsservice-libs                  0:26.27.3-1.fc43 (T)                     0:26.27.3-1.bfin1 (T)
A  acpid                                 0:2.0.34-18.1.fc43 (T)                   0:2.0.34-18.1.bfin1 (T)
A  adwaita-icon-theme-legacy             0:46.2-1.fc43 (T)                        0:46.2-1.bfin1 (T)
A  aribb24                               0:1.0.3^20160216git5e9be27-6.1.fc43 (T)  0:1.0.3^20160216git5e9be27-6.1.bfin1 (T)
A  cdparanoia-libs                       0:10.2-51.1.fc43 (T)                     0:10.2-51.1.bfin1 (T)
A  cjson                                 0:1.7.19-1.fc43 (T)                      0:1.7.19-1.bfin1 (T)
A  colord-libs                           0:1.4.8-1.fc43 (T)                       0:1.4.8-1.bfin1 (T)
A  cosmic-config-fedora                  0:0~git.20241103.1.d35e087-6.1.fc43 (T)  0:0~git.20241103.1.d35e087-6.1.bfin1 (T)
A  desktop-backgrounds-compat            0:45.0.0-1.fc43 (T)                      0:45.0.0-1.bfin1 (T)
A  dmidecode                             1:3.7-2.1.fc43 (T)                       1:3.7-2.1.bfin1 (T)
A  fdk-aac-free                          0:2.0.3-3.1.fc43 (T)                     0:2.0.3-3.1.bfin1 (T)
A  flac-libs                             0:1.5.0-9.1.fc43 (T)                     0:1.5.0-9.1.bfin1 (T)
A  geoclue2                              0:2.8.2-1.fc43 (T)                       0:2.8.2-1.bfin1 (T)
A  graphene                              0:1.10.8-1.fc43 (T)                      0:1.10.8-1.bfin1 (T)
A  greetd                                0:0.10.3-1.fc43 (T)                      0:0.10.3-1.bfin1 (T)
A  greetd-selinux                        0:0.10.3-1.fc43 (T)                      0:0.10.3-1.bfin1 (T)
A  gsm                                   0:1.0.24-1.fc43 (T)                      0:1.0.24-1.bfin1 (T)
A  gtk-update-icon-cache                 0:3.24.52-1.fc43 (T)                     0:3.24.52-1.bfin1 (T)
A  gtk3                                  0:3.24.52-1.fc43 (T)                     0:3.24.52-1.bfin1 (T)
A  hdparm                                0:9.65-11.1.fc43 (T)                     0:9.65-11.1.bfin1 (T)
A  hicolor-icon-theme                    0:0.18-1.fc43 (T)                        0:0.18-1.bfin1 (T)
A  highway                               0:1.3.0-1.fc43 (T)                       0:1.3.0-1.bfin1 (T)
A  iso-codes                             0:4.20.1-4.1.fc43 (T)                    0:4.20.1-4.1.bfin1 (T)
A  json-glib                             0:1.10.8-1.fc43 (T)                      0:1.10.8-1.bfin1 (T)
A  libXcursor                            0:1.2.3-5.fc43 (T)                       0:1.2.3-5.bfin1 (T)
A  libXdamage                            0:1.1.6-8.1.fc43 (T)                     0:1.1.6-8.1.bfin1 (T)
A  libXdmcp                              0:1.1.5-6.1.fc43 (T)                     0:1.1.5-6.1.bfin1 (T)
A  libXfixes                             0:6.0.1-8.fc43 (T)                       0:6.0.1-8.bfin1 (T)
A  libXinerama                           0:1.1.5-11.fc43 (T)                      0:1.1.5-11.bfin1 (T)
A  libXrandr                             0:1.5.4-8.fc43 (T)                       0:1.5.4-8.bfin1 (T)
A  libXv                                 0:1.0.13-5.fc43 (T)                      0:1.0.13-5.bfin1 (T)
A  libXxf86vm                            0:1.1.6-5.fc43 (T)                       0:1.1.6-5.bfin1 (T)
A  libaribcaption                        0:1.1.1-5.1.fc43 (T)                     0:1.1.1-5.1.bfin1 (T)
A  libasyncns                            0:0.8-35.1.fc43 (T)                      0:0.8-35.1.bfin1 (T)
A  libatasmart                           0:0.19-33.1.fc43 (T)                     0:0.19-33.1.bfin1 (T)
A  libbytesize                           0:2.12-5.1.fc43 (T)                      0:2.12-5.1.bfin1 (T)
A  libdatrie                             0:0.2.14-3.1.fc43 (T)                    0:0.2.14-3.1.bfin1 (T)
A  libdrm                                0:2.4.134-2.1.fc43 (T)                   0:2.4.134-2.1.bfin1 (T)
A  libdvdnav                             0:7.0.0-2.1.fc43 (T)                     0:7.0.0-2.1.bfin1 (T)
A  libdvdread                            0:7.1.1-1.1.fc43 (T)                     0:7.1.1-1.1.bfin1 (T)
A  libebur128                            0:1.2.6-15.fc43 (T)                      0:1.2.6-15.bfin1 (T)
A  libei                                 0:1.5.0-3.fc43 (T)                       0:1.5.0-3.bfin1 (T)
A  libepoxy                              0:1.5.10-13.1.fc43 (T)                   0:1.5.10-13.1.bfin1 (T)
A  libfprint                             0:1.94.8-1.fc43 (T)                      0:1.94.8-1.bfin1 (T)
A  libglvnd                              1:1.7.0-10.1.fc43 (T)                    1:1.7.0-10.1.bfin1 (T)
A  libglvnd-egl                          1:1.7.0-10.1.fc43 (T)                    1:1.7.0-10.1.bfin1 (T)
A  libglvnd-gles                         1:1.7.0-10.1.fc43 (T)                    1:1.7.0-10.1.bfin1 (T)
A  libglvnd-glx                          1:1.7.0-10.1.fc43 (T)                    1:1.7.0-10.1.bfin1 (T)
A  libgudev                              0:238-10.1.fc43 (T)                      0:238-10.1.bfin1 (T)
A  libgusb                               0:0.4.9-1.fc43 (T)                       0:0.4.9-1.bfin1 (T)
A  liblc3                                0:1.1.3-9.1.fc43 (T)                     0:1.1.3-9.1.bfin1 (T)
A  liboeffis                             0:1.5.0-3.fc43 (T)                       0:1.5.0-3.bfin1 (T)
A  libogg                                2:1.3.6-4.1.fc43 (T)                     2:1.3.6-4.1.bfin1 (T)
A  libpciaccess                          0:0.19-1.1.fc43 (T)                      0:0.19-1.1.bfin1 (T)
A  libproxy                              0:0.5.12-3.1.fc43 (T)                    0:0.5.12-3.1.bfin1 (T)
A  libqalculate                          0:5.11.0-1.fc43 (T)                      0:5.11.0-1.bfin1 (T)
A  libseat                               0:0.9.3-2.1.fc43 (T)                     0:0.9.3-2.1.bfin1 (T)
A  libtdb                                0:1.4.15-1.fc43 (T)                      0:1.4.15-1.bfin1 (T)
A  libvdpau                              0:1.5-12.1.fc43 (T)                      0:1.5-12.1.bfin1 (T)
A  libvisual                             1:0.4.2-4.1.fc43 (T)                     1:0.4.2-4.1.bfin1 (T)
A  libvpl                                1:2.17.0-1.fc43 (T)                      1:2.17.0-1.bfin1 (T)
A  libvpx                                0:1.17.0-1.1.fc43 (T)                    0:1.17.0-1.1.bfin1 (T)
A  libxcvt                               0:0.1.2-11.fc43 (T)                      0:0.1.2-11.bfin1 (T)
A  libxkbfile                            0:1.1.3-6.1.fc43 (T)                     0:1.1.3-6.1.bfin1 (T)
A  libxshmfence                          0:1.3.2-9.1.fc43 (T)                     0:1.3.2-9.1.bfin1 (T)
A  lm_sensors-libs                       0:3.6.0-25.1.fc43 (T)                    0:3.6.0-25.1.bfin1 (T)
A  lpcnetfreedv                          0:0.5-11.1.fc43 (T)                      0:0.5-11.1.bfin1 (T)
A  mtdev                                 0:1.1.6-13.fc43 (T)                      0:1.1.6-13.bfin1 (T)
A  noopenh264                            0:2.6.0-1.fc43 (T)                       0:2.6.0-1.bfin1 (T)
A  open-sans-fonts                       0:1.10-26.1.fc43 (T)                     0:1.10-26.1.bfin1 (T)
A  opencore-amr                          0:0.1.6-11.1.fc43 (T)                    0:0.1.6-11.1.bfin1 (T)
A  opus                                  0:1.6-1.fc43 (T)                         0:1.6-1.bfin1 (T)
A  orc                                   0:0.4.41-4.1.fc43 (T)                    0:0.4.41-4.1.bfin1 (T)
A  pixman                                0:0.46.4-1.fc43 (T)                      0:0.46.4-1.bfin1 (T)
A  playerctl                             0:2.4.1-13.1.fc43 (T)                    0:2.4.1-13.1.bfin1 (T)
A  playerctl-libs                        0:2.4.1-13.1.fc43 (T)                    0:2.4.1-13.1.bfin1 (T)
A  pop-icon-theme                        0:3.5.0-1.fc43 (T)                       0:3.5.0-1.bfin1 (T)
A  python3-cairo                         0:1.28.0-1.fc43 (T)                      0:1.28.0-1.bfin1 (T)
A  python3-pyinotify                     0:0.9.6-1.fc43 (T)                       0:0.9.6-1.bfin1 (T)
A  qalculate                             0:5.11.0-1.fc43 (T)                      0:5.11.0-1.bfin1 (T)
A  rtkit                                 0:0.14-1.fc43 (T)                        0:0.14-1.bfin1 (T)
A  shared-mime-info                      0:2.5.1-1.fc43 (T)                       0:2.5.1-1.bfin1 (T)
A  sound-theme-freedesktop               0:0.8-1.fc43 (T)                         0:0.8-1.bfin1 (T)
A  speex                                 0:1.2.0-22.1.fc43 (T)                    0:1.2.0-22.1.bfin1 (T)
A  srt-libs                              0:1.5.7-1.1.fc43 (T)                     0:1.5.7-1.1.bfin1 (T)
A  vid.stab                              0:1.1.1-9.1.fc43 (T)                     0:1.1.1-9.1.bfin1 (T)
A  vo-amrwbenc                           0:0.1.3-25.1.fc43 (T)                    0:0.1.3-25.1.bfin1 (T)
A  volume_key-libs                       0:0.3.12-33.1.fc43 (T)                   0:0.3.12-33.1.bfin1 (T)
A  wsdd                                  0:0.8-7.1.fc43 (T)                       0:0.8-7.1.bfin1 (T)
A  xdg-user-dirs                         0:0.20-1.fc43 (T)                        0:0.20-1.bfin1 (T)
A  xdg-utils                             0:1.2.1-6.1.fc43 (T)                     0:1.2.1-6.1.bfin1 (T)
A  xkbcomp                               0:1.5.0-3.1.fc43 (T)                     0:1.5.0-3.1.bfin1 (T)
A  xprop                                 0:1.2.8-1.fc43 (T)                       0:1.2.8-1.bfin1 (T)
A  xvidcore                              0:1.3.7-20.1.fc43 (T)                    0:1.3.7-20.1.bfin1 (T)
A  zimg                                  0:3.0.6-1.fc43 (T)                       0:3.0.6-1.bfin1 (T)
B  adw-gtk3-theme                        0:6.4-1.fc43 (T)                         0:6.5-1.bfin1 (T)
B  at-spi2-atk                           0:2.62.0.1-1.bfin1 (T)                   0:2.62.2-1.bfin1 (T)
B  at-spi2-core                          0:2.62.0.1-1.bfin1 (T)                   0:2.62.2-1.bfin1 (T)
B  atk                                   0:2.62.0.1-1.bfin1 (T)                   0:2.62.2-1.bfin1 (T)
B  bluez-libs                            0:5.87+1.git8750129efca8-1.1.bfin1 (T)   0:5.88-2.1.bfin1 (T)
B  cosmic-app-library                    0:1.10.0-1.bfin1 (T)                     0:1.12.0-1.bfin1 (T)
B  cosmic-bg                             0:1.10.0-1.bfin1 (T)                     0:1.12.0-1.bfin1 (T)
B  cosmic-comp                           0:1.4.0-1.fc43 (T)                       0:1.9.0-1.bfin1 (T)
B  cosmic-files                          0:1.10.0-1.bfin1 (T)                     0:1.12.0-1.bfin1 (T)
B  cosmic-icon-theme                     0:1.10.0-1.bfin1 (T)                     0:1.12.0-1.bfin1 (T)
B  cosmic-idle                           0:1.10.0-1.bfin1 (T)                     0:1.12.0-1.bfin1 (T)
B  cosmic-launcher                       0:1.10.0-1.bfin1 (T)                     0:1.12.0-1.bfin1 (T)
B  cosmic-notifications                  0:1.10.0-1.bfin1 (T)                     0:1.12.0-1.bfin1 (T)
B  cosmic-panel                          0:1.10.0-1.bfin1 (T)                     0:1.12.0-1.bfin1 (T)
B  cosmic-randr                          0:1.10.0-1.bfin1 (T)                     0:1.12.0-1.bfin1 (T)
B  cosmic-screenshot                     0:1.10.0-1.bfin1 (T)                     0:1.12.0-1.bfin1 (T)
B  cosmic-settings                       0:1.4.0-1.fc43 (T)                       0:1.9.0-1.bfin1 (T)
B  cosmic-term                           0:1.10.0-1.bfin1 (T)                     0:1.12.0-1.bfin1 (T)
B  cosmic-wallpapers                     0:1.10.0-1.bfin1 (T)                     0:1.12.0-1.bfin1 (T)
B  cosmic-workspaces                     0:1.10.0-1.bfin1 (T)                     0:1.12.0-1.bfin1 (T)
B  desktop-file-utils                    0:0.28-1.fc43 (T)                        0:0.29-1.bfin1 (T)
B  ethtool                               2:7.1-1.1.fc43 (T)                       2:7.2-2.1.bfin1 (T)
B  f45-backgrounds-base                  0:45.0.3-1.fc43 (T)                      0:45.0.4-1.bfin1 (T)
B  fd-find                               0:10.4.2-1.fc43 (T)                      0:10.5.2-1.bfin1 (T)
B  fribidi                               0:1.0.17-1.bfin1 (T)                     0:1.0.18-1.bfin1 (T)
B  fzf                                   0:0.74.3-1.bfin1 (T)                     0:0.76.0-1.bfin1 (T)
B  gdk-pixbuf2                           0:2.44.5-4.fc43 (T)                      0:2.44.5-5.bfin1 (T)
B  glib-networking                       0:2.90.0-1.bfin1 (T)                     0:2.90.1-1.bfin1 (T)
B  gsettings-desktop-schemas             0:51~beta-1.fc43 (T)                     0:51.0-1.bfin1 (T)
B  gstreamer1                            0:1.28.8-1.1.bfin1 (T)                   0:1.28.10-1.1.bfin1 (T)
B  hwdata                                0:0.412-1.1.bfin1 (T)                    0:0.414-1.1.bfin1 (T)
B  inih                                  0:62-3.1.fc43 (T)                        0:63-1.1.bfin1 (T)
B  just                                  0:1.57.0-1.fc43 (T)                      0:1.60.0-1.bfin1 (T)
B  libXfont2                             0:2.0.9-1.1.fc43 (T)                     0:2.0.10-1.1.bfin1 (T)
B  libcdio-paranoia                      0:10.2+2.0.2-8.1.fc43 (T)                0:10.2+2.0.2-9.1.bfin1 (T)
B  libcloudproviders                     0:0.4.1-1.bfin1 (T)                      0:0.4.2-1.bfin1 (T)
B  libdisplay-info                       0:0.3.0-2.1.fc43 (T)                     0:0.3.0-3.1.bfin1 (T)
B  libfyaml                              0:0.8-10.1.fc43 (T)                      0:0.9.6-1.1.bfin1 (T)
B  libmodplug                            1:0.8.9.0-1.fc43 (T)                     1:0.8.9.2-1.bfin1 (T)
B  libnotify                             0:0.8.8-1.fc43 (T)                       0:0.8.9-1.bfin1 (T)
B  libnvme                               0:1.16.2-1.1.fc43 (T)                    0:1.16.2-2.1.bfin1 (T)
B  librsvg2                              0:2.63.2-1.bfin1 (T)                     0:2.63.4-1.bfin1 (T)
B  libstemmer                            0:3.1.1-1.fc43 (T)                       0:3.2.1-1.bfin1 (T)
B  libtevent                             0:0.17.2-1.fc43 (T)                      0:0.17.4-1.bfin1 (T)
B  libwacom                              0:2.20.0-1.1.bfin1 (T)                   0:2.20.1-1.1.bfin1 (T)
B  libwacom-data                         0:2.20.0-1.1.bfin1 (T)                   0:2.20.1-1.1.bfin1 (T)
B  libwayland-client                     0:1.26.0-3.1.bfin1 (T)                   0:1.26.0-4.1.bfin1 (T)
B  libwayland-cursor                     0:1.26.0-3.1.bfin1 (T)                   0:1.26.0-4.1.bfin1 (T)
B  libwayland-egl                        0:1.26.0-3.1.bfin1 (T)                   0:1.26.0-4.1.bfin1 (T)
B  libwayland-server                     0:1.26.0-3.1.bfin1 (T)                   0:1.26.0-4.1.bfin1 (T)
B  libxmlb                               0:0.3.29-1.fc43 (T)                      0:0.3.30-1.bfin1 (T)
B  lttng-ust                             0:2.16.0-1.1.bfin1 (T)                   0:2.16.0-2.1.bfin1 (T)
B  mdadm                                 0:4.6-2.1.fc43 (T)                       0:4.6-5.1.bfin1 (T)
B  ntfs-3g                               2:2026.9.28-2.1.bfin1 (T)                2:2026.11.30-1.1.bfin1 (T)
B  ntfs-3g-libs                          2:2026.9.28-2.1.bfin1 (T)                2:2026.11.30-1.1.bfin1 (T)
B  ntfsprogs                             2:2026.9.28-2.1.bfin1 (T)                2:2026.11.30-1.1.bfin1 (T)
B  pop-launcher                          1:1.10.0-1.bfin1 (T)                     1:1.12.0-1.bfin1 (T)
B  python3-dasbus                        0:1.7-16.1.bfin1 (T)                     0:1.7-17.1.bfin1 (T)
B  python3-linux-procfs                  0:0.7.4-5.1.fc43 (T)                     0:0.7.4-6.1.bfin1 (T)
B  soxr                                  0:0.1.3-22.1.fc43 (T)                    0:0.1.3-23.1.bfin1 (T)
B  tuned                                 0:2.28.0-1.bfin1 (T)                     0:2.29.0-1.bfin1 (T)
B  tuned-ppd                             0:2.28.0-1.bfin1 (T)                     0:2.29.0-1.bfin1 (T)
B  virt-what                             0:1.27-6.1.fc43 (T)                      0:1.27-7.1.bfin1 (T)
B  wireplumber                           0:0.5.18-1.1.bfin1 (T)                   0:0.5.19-1.1.bfin1 (T)
B  wireplumber-libs                      0:0.5.18-1.1.bfin1 (T)                   0:0.5.19-1.1.bfin1 (T)
B  xdg-desktop-portal-cosmic             0:1.4.0-1.fc43 (T)                       0:1.9.0-1.bfin1 (T)
B  xevd-libs                             0:0.7.0-1.fc43 (T)                       0:0.8.0-1.bfin1 (T)
B  xeve-libs                             0:0.7.0-1.fc43 (T)                       0:0.7.1-1.bfin1 (T)
B  xfsprogs                              0:7.1.1-1.1.fc43 (T)                     0:7.3.0-1.1.bfin1 (T)
B  zvbi                                  0:0.2.45-1.1.bfin1 (T)                   0:0.2.46-1.1.bfin1 (T)
D  alsa-sof-firmware                     0:2026.09.2-1.hum1.bfin (U)              0:2026.09.2-1.bfin1 (T)
D  dotconf                               0:1.4.1-1.hum1.bfin (U)                  0:1.4.1-1.bfin1 (T)
D  fprintd                               0:1.94.5-1.hum1.bfin (U)                 0:1.94.5-1.bfin1 (T)
D  fprintd-pam                           0:1.94.5-1.hum1.bfin (U)                 0:1.94.5-1.bfin1 (T)
D  iw                                    0:6.17-1.hum1.bfin (U)                   0:6.17-1.bfin1 (T)
D  liblouis                              0:3.39.0-1.hum1.bfin (U)                 0:3.33.0-9.1.bfin1 (T)
D  liblouis-tables                       0:3.39.0-1.hum1.bfin (U)                 0:3.33.0-9.1.bfin1 (T)
D  openpgm                               0:5.3.128-1.hum1.bfin (U)                0:5.3.128-1.bfin1 (T)
D  orca                                  0:51.2-1.hum1.bfin (U)                   0:51.0-1.bfin1 (T)
D  python3-louis                         0:3.39.0-1.hum1.bfin (U)                 0:3.33.0-9.1.bfin1 (T)
D  rpm-ostree                            0:2026.3-1.hum1.bfin (U)                 0:2026.3-1.bfin1 (T)
D  rpm-ostree-libs                       0:2026.3-1.hum1.bfin (U)                 0:2026.3-1.bfin1 (T)
E  gvfs                                  0:1.61.91-1.fc43 (T)                     0:1.62.0-1.hum1.bfin (U)
E  gvfs-client                           0:1.61.91-1.fc43 (T)                     0:1.62.0-1.hum1.bfin (U)
E  gvfs-fuse                             0:1.61.91-1.fc43 (T)                     0:1.62.0-1.hum1.bfin (U)
E  gvfs-nfs                              0:1.61.91-1.fc43 (T)                     0:1.62.0-1.hum1.bfin (U)
E  gvfs-smb                              0:1.61.91-1.fc43 (T)                     0:1.62.0-1.hum1.bfin (U)
E  libcdio                               0:2.3.0-2.1.fc43 (T)                     0:2.4.0-1.hum1.bfin (U)
E  libnfs                                0:7.0.2-1.1.bfin1 (T)                    0:8.0.1-1.hum1.bfin (U)
F  adobe-mappings-cmap                   0:20231115-6.1.fc43 (T)                  -
F  adobe-mappings-cmap-deprecated        0:20231115-6.1.fc43 (T)                  -
F  adobe-mappings-pdf                    0:20190401-13.1.fc43 (T)                 -
F  ghostscript                           0:10.07.1-2.1.fc43 (T)                   -
F  ghostscript-tools-fontutils           0:10.07.1-2.1.fc43 (T)                   -
F  ghostscript-tools-printing            0:10.07.1-2.1.fc43 (T)                   -
F  google-droid-sans-fonts               0:20200215-25.1.fc43 (T)                 -
F  jbig2dec-libs                         0:0.20-1.fc43 (T)                        -
F  kf6-breeze-icons                      0:6.30.0-1.1.bfin1 (T)                   -
F  kf6-karchive                          0:6.29.0-1.1.fc43 (T)                    -
F  kf6-kcolorscheme                      0:6.29.0-1.1.fc43 (T)                    -
F  kf6-kconfig                           0:6.30.0-1.1.bfin1 (T)                   -
F  kf6-kguiaddons                        0:6.29.0-1.1.fc43 (T)                    -
F  kf6-ki18n                             0:6.30.0-1.1.bfin1 (T)                   -
F  kf6-kiconthemes                       0:6.29.0-1.1.fc43 (T)                    -
F  kf6-kimageformats                     0:6.30.0-2.1.bfin1 (T)                   -
F  kf6-kwidgetsaddons                    0:6.29.0-1.1.fc43 (T)                    -
F  libbluray                             0:1.5.0-1.1.fc43 (T)                     -
F  libgs                                 0:10.07.1-2.1.fc43 (T)                   -
F  libijs                                0:0.35-27.1.fc43 (T)                     -
F  libpaper                              1:2.1.1-11.1.fc43 (T)                    -
F  qt6ct                                 0:0.11-1.fc43 (T)                        -
F  urw-base35-bookman-fonts              0:20200910-29.1.fc43 (T)                 -
F  urw-base35-c059-fonts                 0:20200910-29.1.fc43 (T)                 -
F  urw-base35-d050000l-fonts             0:20200910-29.1.fc43 (T)                 -
F  urw-base35-fonts                      0:20200910-29.1.fc43 (T)                 -
F  urw-base35-fonts-common               0:20200910-29.1.fc43 (T)                 -
F  urw-base35-gothic-fonts               0:20200910-29.1.fc43 (T)                 -
F  urw-base35-nimbus-mono-ps-fonts       0:20200910-29.1.fc43 (T)                 -
F  urw-base35-nimbus-roman-fonts         0:20200910-29.1.fc43 (T)                 -
F  urw-base35-nimbus-sans-fonts          0:20200910-29.1.fc43 (T)                 -
F  urw-base35-p052-fonts                 0:20200910-29.1.fc43 (T)                 -
F  urw-base35-standard-symbols-ps-fonts  0:20200910-29.1.fc43 (T)                 -
F  urw-base35-z003-fonts                 0:20200910-29.1.fc43 (T)                 -
G  LibRaw                                0:0.22.2-1.1.fc43 (T)                    -
G  double-conversion                     0:3.4.0-4.hum1.bfin (U)                  -
G  glx-utils                             0:9.0.0-12.hum1.bfin (U)                 -
G  hwinfo-libs                           0:25.5-1.bfin1 (T)                       0:25.5-1.hum1.bfin (U)
G  imath                                 0:3.1.12-9.1.fc43 (T)                    -
G  kde-filesystem                        0:5-8.1.fc43 (T)                         -
G  kf6-filesystem                        0:6.31.0-1.1.bfin1 (T)                   -
G  libICE                                0:1.1.2-5.1.fc43 (T)                     -
G  libSM                                 0:1.2.5-5.1.fc43 (T)                     -
G  libXt                                 0:1.3.1-5.fc43 (T)                       -
G  libdeflate                            0:1.26-1.fc43 (T)                        -
G  libglvnd-opengl                       1:1.7.0-10.1.fc43 (T)                    -
G  libudfread                            0:1.2.0-4.1.fc43 (T)                     -
G  openexr-libs                          0:3.4.13-2.1.fc43 (T)                    -
G  qt6-qtdeclarative                     0:6.11.1-4.1.fc43 (T)                    -
G  tslib                                 0:1.24-3.hum1.bfin (U)                   -
G  xcb-util                              0:0.4.1-10.1.fc43 (T)                    -
G  xcb-util-cursor                       0:0.1.6-1.fc43 (T)                       -
G  xcb-util-image                        0:0.4.1-10.1.fc43 (T)                    -
G  xcb-util-keysyms                      0:0.4.1-10.1.fc43 (T)                    -
G  xcb-util-renderutil                   0:0.3.10-10.1.fc43 (T)                   -
G  xcb-util-wm                           0:0.4.2-10.1.fc43 (T)                    -
H  jbigkit-libs                          0:2.2-1.hum1 (P)                         -
H  libavif                               0:1.3.0-7.1.hum1 (P)                     -
H  libb2                                 0:0.98.1-16.1.hum1 (P)                   -
H  liblerc                               0:4.3.1-1.hum1 (P)                       -
H  libtiff                               0:4.7.2-4.hum1 (P)                       -
H  libxkbcommon-x11                      0:1.13.3-0.1.hum1 (P)                    -
H  pcre2-utf16                           0:10.50-1.hum1 (P)                       -
H  qt6-filesystem                        0:6.12.1-1.hum1 (P)                      -
H  qt6-qtbase                            0:6.11.1-5.hum1 (P)                      -
H  qt6-qtbase-common                     0:6.11.1-5.hum1 (P)                      -
H  qt6-qtbase-gui                        0:6.11.1-5.hum1 (P)                      -
H  qt6-qtsvg                             0:6.11.1-2.hum1 (P)                      -
H  qt6-qttranslations                    0:6.12.0-1.hum1.bfin (U)                 -
```

</details>

## Still required by #5926

The #5926 qualification does not pass while any flavor differs or fails.

- Fix the package repository in tuna-os/tunaos-packages: publish
  `tuna-desktop-1.0.0~beta.3-1.bfin1` (or move the pin in a separate change), and
  settle classes A, D, E and G.
- Investigate class F (34 packages) and class H (13 packages), both `cosmic`
  only and **undetermined**. Run 52887037765 still shows them. They may follow
  from the class G gaps.
- Decide class B (the OCI repo has newer TunaOS builds): align the OCI repo to
  the mirror, or accept the newer builds. **Not decided.**
- Then a **new run**, recorded here. Only `same-package-set` passes the harness.
  A run that keeps the class B builds reports `package-set-differs`, and a
  maintainer has to accept that explained difference.
- Boot evidence: `gnome` is **proven** for the run 52887037765 image. `tuna` is
  **not run** until it builds. `cosmic` is **not run** and needs a runner with a
  DRM render node.
