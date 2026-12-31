# NixOS base: upstream gaps

This page lists the open gaps for [#5245](https://github.com/tuna-os/tunaos/issues/5245), part of
the NixOS base epic [#5246](https://github.com/tuna-os/tunaos/issues/5246).
A NixOS base is a sealed bootc image on the composefs backend. It depends on
upstream work that is incomplete. Do not ship the image to users before the
first two gaps close.

Status date: 2026-12-31. Since 2026-12-02, tunaOS builds this base as
Icefish ([`icefish/`](../icefish/README.md), `build-icefish.yml`) and pushes
experimental tags to `ghcr.io/tuna-os/icefish`. Its installer medium cell is not
promoted yet ([installer path](NIXOS-INSTALLER-PATH.md)). The
gaps below still apply to those images.

## Gaps

| Gap | Where | Why it matters | Blocks shipping |
|---|---|---|---|
| No boot counting or automatic rollback with the composefs backend | bootc ([bootc#2793](https://github.com/bootc-dev/bootc/pull/2793), open); nixos-bootc roadmap | A bad update does not fall back by itself. TunaOS promises easy rollbacks. | Yes |
| Secure Boot: enrol Microsoft certificates with the db cert | nixos-bootc roadmap | Without them, enrolling our keys can stop GPU option ROMs from loading. | Yes |
| Immutable `/etc` (`system.etc.overlay`) | nixos-bootc roadmap | Today `/etc` is rebuilt on every boot in the transient root. User changes to `/etc` are lost. | Decide |
| Lints for composefs-native images | [bootc#2500](https://github.com/bootc-dev/bootc/pull/2500) | Fixed upstream: merged 2026-10-02, in bootc 1.17.0 and later. `bootc container lint` no longer needs ostree parts when the image has `/usr/lib/composefs/setup-root-conf.toml`. Icefish pins a nixos-bootc that builds bootc 1.17.5. | No |
| `bootctl --root` dereferences `/nix/store` in foreign roots | [nixpkgs#510074](https://github.com/NixOS/nixpkgs/issues/510074) | Can break installing from a non-NixOS host. | No |
| nixos-bootc is experimental, single maintainer | [yeetypete/nixos-bootc](https://github.com/yeetypete/nixos-bootc) | We depend on it. Decide: pin and contribute, or fork. | Decide |

## Decisions

Machine ID: Icefish keeps it in a file under `/var`,
`/var/lib/icefish/machine-id`, and `/etc/machine-id` links to that file. The
initrd creates the file when it is missing
([`icefish-base.nix`](../icefish/modules/icefish-base.nix)). Icefish does not use
`systemd.machine_id=firmware`, because many boards ship duplicate or empty
product UUIDs
([maintainer decision](https://github.com/tuna-os/tunaOS/issues/5245#issuecomment-7630981689)).

## Review

Check each row at least monthly. Update the status date above and the row
when upstream changes.

### 2026-12-31

- Boot counting and rollback: changed, still open.
  [bootc#2793](https://github.com/bootc-dev/bootc/pull/2793) proposes boot
  counting and is not merged. The
  [nixos-bootc roadmap](https://github.com/yeetypete/nixos-bootc#roadmap) still
  lists automatic rollback as not done.
- Secure Boot with Microsoft certificates: unchanged. Not done in the
  [nixos-bootc roadmap](https://github.com/yeetypete/nixos-bootc#roadmap).
- Immutable `/etc`: unchanged upstream. Not done in the
  [nixos-bootc roadmap](https://github.com/yeetypete/nixos-bootc#roadmap).
  Icefish itself keeps a persistent `/etc` with a bind mount
  ([`icefish-base.nix`](../icefish/modules/icefish-base.nix)), so the loss of
  user changes in the row describes the nixos-bootc default.
- Composefs-native lints: changed.
  [bootc#2500](https://github.com/bootc-dev/bootc/pull/2500) is merged. This
  review did not run the lint on an Icefish image.
- `bootctl --root`: unchanged.
  [nixpkgs#510074](https://github.com/NixOS/nixpkgs/issues/510074) is open.
- nixos-bootc: unchanged. The
  [repository](https://github.com/yeetypete/nixos-bootc) still says it is
  experimental. It is active, with one main author
  ([contributors](https://github.com/yeetypete/nixos-bootc/graphs/contributors)).
  [`flake.lock`](../flake.lock) pins `2e4f1a4`, which is 6 commits behind.
