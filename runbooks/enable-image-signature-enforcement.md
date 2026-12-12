# Enable signature enforcement for TunaOS images on installed systems

Issue: [tuna-os/tunaOS#4695](https://github.com/tuna-os/tunaOS/issues/4695).
Owner decision: option B, staged.

## Scope

An installed TunaOS system checks a container signature only where its
`/etc/containers/policy.json` has a scope for the image. The policy comes from
projectbluefin/common and has no `ghcr.io/tuna-os` scope. Its catch-all
`"": insecureAcceptAnything` therefore decides every `bootc upgrade` and every
`bootc switch --enforce-container-sigpolicy` to a TunaOS image. Any image pushed
to `ghcr.io/tuna-os/<variant>` is accepted, signed or not.

The keyless CI signature cannot fix this. containers/image matches a Fulcio
certificate only by `subjectEmail`, and a GitHub Actions certificate has a URI
SAN and no email. So CI also signs with a project key. The image carries the
public key, and its policy requires that key for its own namespace.

The parts that are in the repository:

| Part | File |
|---|---|
| Flag: devices enforce (1) or not (0) | `build_scripts/bootc/cosign-image-policy.env` |
| Public key the images ship | `build_scripts/bootc/cosign-image-policy.pub` (added in step 2) |
| Policy scope and `registries.d` entry, written when the flag is 1 | `build_scripts/bootc/tunaos-sigpolicy.sh`, run by `90-image-info.sh` |
| Check of the final image on every build | `build_scripts/checks/verify-sigpolicy.sh`, step `Container signature policy` |
| Key signature in the legacy `.sig` format | `.github/scripts/cosign-key-sign.sh`, steps `Key-sign images` (Sign) and `Key-sign the promoted index` (Promote) |

CODEOWNERS (`cosign*`) puts the flag and the public key under human review.

Not covered: Snapper (`build-snapper.yml`) and Icefish (`build-icefish.yml`).
They publish and sign through their own workflows and write their own policy.
`SECURITY.md` names them.

## 1. Generate the key where a backup can be kept

Once the flag is 1 on shipped images, a lost private key means no installed
system accepts another update. An Actions secret cannot be read back, so a key
that exists only as a secret is a key that can be lost.

```bash
# On a machine you trust, with cosign 3.x:
cosign generate-key-pair --output-key-prefix tunaos-images
# tunaos-images.key  (encrypted with the password you enter)
# tunaos-images.pub
```

Store `tunaos-images.key` and its password offline: for example, two copies in
a password manager vault and on removable media. Do not commit the private key.

## 2. Publish the public key and set the secrets

1. Open a PR that adds `tunaos-images.pub` as
   `build_scripts/bootc/cosign-image-policy.pub`. Leave the flag at 0.
2. In the repository settings, set the Actions secrets `COSIGN_PRIVATE_KEY`
   (the content of `tunaos-images.key`) and `COSIGN_PASSWORD`. If builds use
   the `publish` environment (`vars.TUNAOS_PUBLISH_SCOPE`), set them there too.

From the next nightly, `Key-sign images` and `Key-sign the promoted index`
sign and verify every digest. Before the secret and the key are both present,
they print a notice and sign nothing. If the secret does not match the public
key, the verify fails the job.

## 3. Confirm the signatures exist in the format devices read

```bash
digest=$(skopeo inspect docker://ghcr.io/tuna-os/yellowfin:gnome | jq -r .Digest)
cosign verify --key build_scripts/bootc/cosign-image-policy.pub \
  --new-bundle-format=false "ghcr.io/tuna-os/yellowfin@${digest}"
```

`--new-bundle-format=false` reads only the `sha256-<digest>.sig` tag, which
containers/image reads. Without the flag, cosign also accepts a bundle that a
device cannot find.

## 4. Test in a VM

Build an image with the flag at 1 locally (`just build yellowfin gnome` after
changing the flag in a local checkout), install it in a VM, then on that VM:

| Command | Target | Expected |
|---|---|---|
| `jq '.transports.docker["ghcr.io/tuna-os"]' /etc/containers/policy.json` | – | `sigstoreSigned`, `keyPath` `/usr/lib/pki/containers/tuna-os.pub` |
| `sudo bootc switch --enforce-container-sigpolicy ghcr.io/tuna-os/yellowfin:gnome` | key-signed image (after step 2) | switches |
| `sudo bootc upgrade` | key-signed image | stages the update |
| `sudo bootc switch --enforce-container-sigpolicy <unsigned image under ghcr.io/tuna-os>` | an image pushed without the key signature, for example a tag from a run before step 2 | fails with `A signature was required, but no signature exists` |
| `sudo bootc upgrade` after an unsigned image is pushed to the test tag the VM follows | unsigned | fails the same way |

Record the outputs in the PR that flips the flag.

## 5. Turn it on

Open a PR that sets `TUNAOS_SIGPOLICY_ENFORCE=1` in
`build_scripts/bootc/cosign-image-policy.env` and updates the flag assertion in
`tests/bats/test_tunaos_sigpolicy.bats`. From then on:

- every build adds the scope, and `Container signature policy` fails a build
  whose final image does not require the key;
- `Key-sign images` and `Key-sign the promoted index` fail when the secret or the
  public key is missing, so nothing is promoted that devices would reject.

## Key rotation and loss

- **Rotation:** the policy names one key (`keyPath`; the plural `keyPaths`
  needs containers/image 5.28, which Ubuntu noble's skopeo 1.13 does not have).
  So rotate by signing with both keys for a while: make
  `cosign-key-sign.sh` sign with the old and the new key, ship images whose
  policy names the new key, and stop the old signature only after installed
  systems have updated to those images.
- **Lost private key with the flag at 1:** installed systems reject every new
  image. Restore the key from the backup from step 1. Without a backup, each
  user must delete the `ghcr.io/tuna-os` scope from their
  `/etc/containers/policy.json` (`/etc` is writable on a bootc system) before
  `bootc upgrade` accepts an image signed with a new key.
