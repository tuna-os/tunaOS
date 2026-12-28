#!/usr/bin/python3
"""Make Aurora's Stage 2 updater read a bootc system correctly (ostree or composefs).

ADR 0020. Aurora's bootchain.py composes <ESP>/m1n1/boot.bin and holds every
safety check: DT ABI generation, aura and U-Boot downgrades, the one-shot
trial and atomic replacement. It reads kernels from the running /usr and from
the BLS `version` field. On ostree that field is a deployment number, and the
other deployments' kernels are outside /usr, so it refuses every run.

This file does not copy or relax one of those checks. It subclasses the updater
and changes what it reads: one kernel per bootc deployment, the booted one as
the source of the Stage 2. Then it adds checks that only make bootc stricter.
It runs Aurora's own command line, so every update-aura mode works.

The two bootc backends keep deployments differently. ostree has one directory
per deployment. composefs has one EROFS image per deployment, which this file
mounts read-only for the run. On any other system, Aurora's updater runs
unchanged.
"""
import atexit
import functools
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

AURORA_DIR = Path(os.environ.get('AURORA_BOOTCHAIN_DIR', '/usr/libexec/aurora'))
OSTREE_HINT = ('remove that deployment (`sudo ostree admin undeploy INDEX`, see `ostree admin status`), '
               'or let the next upgrade replace it')
# bootc has no command that removes one composefs deployment.
COMPOSEFS_HINT = 'let the next `bootc upgrade` or `bootc switch` replace that deployment (see `bootc status`)'
# composefs=<digest> or composefs.digest=v<1|2>-sha512-<n>:<digest>; `?` means fs-verity is optional.
KARG = re.compile(r'(?:^|\s)composefs(?:\.digest=(\??)v[12]-sha512-\d+:|=(\??))([0-9a-f]{128})(?=\s|$)')
DIGEST = re.compile(r'[0-9a-f]{128}')


def load(name):
    path = AURORA_DIR / f'{name}.py'
    spec = importlib.util.spec_from_file_location(f'aurora_{name}', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def is_aurora(deployment, release):
    """Arch's release says "ARCH"; its pkgbase file names the linux-aurora package."""
    pkgbase = deployment / f'usr/lib/modules/{release}/pkgbase'
    return 'aurora' in release or (pkgbase.is_file() and pkgbase.read_text().strip() == 'linux-aurora')


def composefs_karg(root):
    cmdline = root / 'proc/cmdline'
    return cmdline.is_file() and re.search(r'(?:^|\s)composefs(\.digest)?=', cmdline.read_text()) is not None


def ostree_deployments(bc, root):
    """[(name, directory)] of every ostree deployment, the booted one first."""
    found = sorted(p.resolve() for p in (root / 'sysroot/ostree/deploy').glob('*/deploy/*')
                   if p.is_dir() and not p.is_symlink())
    karg = re.search(r'(?:^|\s)ostree=(/ostree/\S+)', (root / 'proc/cmdline').read_text())
    if not karg:
        raise bc.Refused('the kernel command line names no ostree deployment')
    booted = (root / 'sysroot' / karg[1].lstrip('/')).resolve()
    if booted not in found:
        raise bc.Refused(f'cannot find the booted deployment {karg[1]} in /sysroot/ostree/deploy')
    return [(p.name, p) for p in [booted] + [p for p in found if p != booted]]


def root_source(root):
    """The mount source of /, from the last mount on it."""
    source = None
    for line in (root / 'proc/self/mountinfo').read_text().splitlines():
        mount, _, filesystem = line.partition(' - ')
        if mount.split()[4] == '/':
            source = filesystem.split()[1]
    return source


def composefs_booted(bc, root):
    """(digest of the booted deployment, whether its fs-verity is optional).

    The mount source of / names the image that is running. The command line must
    name the same one: after a soft reboot it does not, and then the running
    kernel is not the booted deployment's, so this refuses.
    """
    source = root_source(root) or ''
    mounted = re.fullmatch(r'(?:composefs:|transient:composefs=)([0-9a-f]{128})', source)
    if not mounted:
        raise bc.Refused(f'/ is not a composefs deployment (its mount source is {source!r})')
    named = {digest: bool(a or b) for a, b, digest in KARG.findall((root / 'proc/cmdline').read_text())}
    if mounted[1] not in named:
        raise bc.Refused('the kernel command line does not name the running deployment '
                         '(a soft reboot does this); reboot the machine')
    return mounted[1], named[mounted[1]]


def composefs_states(bc, root, booted):
    """Every deployment digest in /sysroot/state/deploy, the booted one first.

    bootc keeps one directory there for each deployment, staged and rollback
    ones too, named after its EROFS image in /sysroot/composefs/images.
    """
    state = root / 'sysroot/state/deploy'
    if not state.is_dir():
        raise bc.Refused('no /sysroot/state/deploy; this is not a bootc composefs system')
    found = []
    for entry in sorted(state.iterdir()):
        name = entry.name
        if not (DIGEST.fullmatch(name) and not entry.is_symlink() and (entry / f'{name}.origin').is_file()
                and (root / 'sysroot/composefs/images' / name).is_file()):
            raise bc.Refused(f'/sysroot/state/deploy/{name} is not a complete deployment, so it cannot be '
                             'checked; finish or clean up with `bootc upgrade`')
        found.append(name)
    if booted not in found:
        raise bc.Refused('the booted deployment has no directory in /sysroot/state/deploy')
    staged = root / 'run/composefs/staged-deployment'
    if staged.is_file():
        try:
            waiting = json.loads(staged.read_text())['depl_id']
        except (ValueError, KeyError, TypeError):
            raise bc.Refused(f'cannot read {staged}') from None
        if waiting not in found:
            raise bc.Refused(f'the staged deployment {waiting[:8]} has no directory in /sysroot/state/deploy')
    return [booted] + [name for name in found if name != booted]


class Images:
    """Read-only mounts of composefs deployment images, removed when the run ends."""

    def __init__(self, bc, root):
        self.bc = bc
        self.root = root
        self.base = None
        self.mounted = []
        atexit.register(self.close)

    def mount(self, digest, optional_verity):
        """The files of one deployment, the way the initramfs mounts them."""
        if self.base is None:
            self.base = Path(tempfile.mkdtemp(prefix='aurora-images.', dir=self.root / 'run'))
        lower, tree = self.base / f'{digest[:16]}.erofs', self.base / digest[:16]
        image = (self.root / 'sysroot/composefs/images' / digest).resolve()
        objects = self.root / 'sysroot/composefs/objects'
        options = f'ro,nosuid,nodev,metacopy=on,redirect_dir=on,lowerdir={lower}::{objects}'
        if not optional_verity:
            options += ',verity=require'
        for command in (['mount', '-t', 'erofs', '-o', 'ro,nosuid,nodev', str(image), str(lower)],
                        ['mount', '-t', 'overlay', 'composefs-check', '-o', options, str(tree)]):
            target = Path(command[-1])
            target.mkdir()
            result = subprocess.run(command, capture_output=True, text=True, check=False)
            if result.returncode:
                raise self.bc.Refused(f'cannot mount the deployment {digest[:8]}: {result.stderr.strip()}')
            self.mounted.append(target)
        return tree

    def close(self):
        while self.mounted:
            target = self.mounted.pop()
            if subprocess.run(['umount', str(target)], check=False).returncode:
                subprocess.run(['umount', '--lazy', str(target)], check=False)
        if self.base is not None:
            # rmdir only: nothing here may recurse into a mounted deployment.
            for path in [*self.base.iterdir(), self.base]:
                try:
                    path.rmdir()
                except OSError:
                    pass
            self.base = None


def bootc_class(bc, base, composefs):
    """`base` (Aurora's Update, or its Debian or Arch subclass), reading bootc deployments."""
    drop_hint = COMPOSEFS_HINT if composefs else OSTREE_HINT

    class BootcUpdate(base):
        _deployments = None
        _scratch = None
        _committing = False

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            # path() sends the text "/boot" to a scratch directory, for the DTB
            # copies. An ESP mounted there must still be the real one, so give
            # it a spelling that path() does not match.
            if self.env.get('ESP_ROOT') == '/boot':
                self.env['ESP_ROOT'] = '/boot/.'

        def commit(self):
            self._committing = True
            try:
                return super().commit()
            finally:
                self._committing = False

        def verify_stage2(self, payload, offset):
            super().verify_stage2(payload, offset)
            if not self._committing:
                return
            # A deployment can be staged after the trial was armed, and plan()
            # does not run here. Aurora's commit refuses only older kernels.
            generation = json.loads(self.trial_paths()[2].read_text())['generation']
            other = {key: found for key in self.deployments() if (found := self.generation(key)) != generation}
            if other:
                listed = ', '.join(f'{key} (generation {value})' for key, value in other.items())
                raise bc.Refused(f'the trial Stage 2 is for DT ABI generation {generation}, but these deployments '
                                 f'need another: {listed}. The previous Stage 2 is kept; {drop_hint}')

        def directories(self):
            """[(name, directory)] of every deployment, the booted one first."""
            root = self.root.resolve()
            if not composefs:
                return ostree_deployments(bc, root)
            booted, optional_verity = composefs_booted(bc, root)
            images = Images(bc, root)
            return [(digest, images.mount(digest, optional_verity))
                    for digest in composefs_states(bc, root, booted)]

        def deployments(self):
            """{kernel key: (deployment directory, kernel release)}, the booted kernel first.

            Every deployment counts, a staged or pinned one too. The booted
            kernel keeps its release as its key, which the trial commit
            compares with the running kernel.
            """
            if self._deployments is not None:
                return self._deployments
            images = {}
            booted = None
            for index, (name, deployment) in enumerate(self.directories()):
                booted = booted or deployment
                releases = sorted(p.parent.name for p in (deployment / 'usr/lib/modules').glob('*/vmlinuz'))
                if not releases:
                    raise bc.Refused(f'deployment {name[:16]} has no kernel in /usr/lib/modules, '
                                     f'so it cannot be checked; {drop_hint}')
                for release in releases:
                    self.validate_version(release)
                    if not is_aurora(deployment, release):
                        raise bc.Refused(f'deployment {name[:16]} has the kernel {release}, which is not '
                                         f"an Aurora kernel, so Aurora's device trees cannot be shown to suit it; "
                                         f'{drop_hint}')
                    key = release if index == 0 else f'{release}+{index}.{name[:8]}'
                    images[key] = (deployment, release)
            if sum(deployment == booted for deployment, _ in images.values()) != 1:
                raise bc.Refused('the booted deployment has more than one kernel')
            self._deployments = images
            return images

        def path(self, path):
            text = str(path)
            modules = re.fullmatch(r'/usr/lib/modules/([^/*]+)(/.*)?', text)
            if modules and modules[1] in self.deployments():
                deployment, release = self.deployments()[modules[1]]
                return deployment / f'usr/lib/modules/{release}{modules[2] or ""}'
            # No bootloader takes a device tree from /boot here (ostree mounts
            # it read-only), so the updater's /boot/dtb copies go to a directory that this
            # run deletes. One kernel release can also carry other trees in a
            # later image, which a kept /boot/dtb-<release> would refuse.
            if text == '/boot' or text.startswith('/boot/dtb'):
                if self._scratch is None:
                    self._scratch = Path(tempfile.mkdtemp(prefix='aurora-bootbin.'))
                    atexit.register(shutil.rmtree, self._scratch, ignore_errors=True)
                return self._scratch / text.removeprefix('/boot').lstrip('/')
            return super().path(path)

        def kernel_images(self):
            return {key: deployment / f'usr/lib/modules/{release}/vmlinuz'
                    for key, (deployment, release) in self.deployments().items()}

        def boot_menu(self, images):
            return [(key, key, '') for key in images]

        def select_kernel(self, images, menu):
            # Only a deployment that has booted writes the boot chain.
            return next(iter(self.deployments()))

        def plan(self):
            # One boot.bin serves every deployment. Aurora refuses a kernel of
            # an older DT ABI generation than the selected one. A newer one
            # here is the deployment that `bootc rollback` or the next boot
            # returns to, so refuse that too.
            generations = {key: self.generation(key) for key in self.deployments()}
            if len(set(generations.values())) > 1:
                listed = ', '.join(f'{key} (generation {value})' for key, value in generations.items())
                raise bc.Refused(f'the deployments need different DT ABI generations: {listed}. '
                                 f'Stage 2 is kept; to update it, {drop_hint}')
            try:
                return super().plan()
            except bc.Refused as error:
                # Aurora's advice names package commands, which bootc lacks.
                raise bc.Refused(f'{error}\nOn this ostree system, {drop_hint}') from None

        def apply(self):
            target = self.target()
            if target.is_symlink() or not target.is_file():
                raise bc.Refused(f'no boot.bin at {target} to replace; only the Aurora installer creates one')
            if bc.aura_tag(target.read_bytes()) is None:
                raise bc.Refused(f'{target} was not built from aura. This is an Asahi Linux installation, '
                                 'and converting its boot chain is not supported; it is left as it is')
            if bc.aura_tag(self.aura_path().read_bytes()) is None:
                raise bc.Refused(f'{self.aura_path()} carries no aura version, so it cannot be verified')
            return super().apply()

        def sanity(self):
            # On a composefs root, findmnt names no block device for /. The
            # physical root is mounted at /sysroot.
            real = bc.subprocess.check_output

            def physical_root(args, **kwargs):
                if list(args) == ['findmnt', '-nro', 'SOURCE', '--target', '/']:
                    args = [*args[:-1], '/sysroot']
                return real(args, **kwargs)

            bc.subprocess.check_output = physical_root
            try:
                return super().sanity()
            finally:
                bc.subprocess.check_output = real

    return BootcUpdate


def main(argv=None, root=Path('/'), env=None):
    argv = sys.argv[1:] if argv is None else argv
    root = Path(root)
    # Debian, Ubuntu and Arch each have an adapter with its own command line.
    adapter = name = None
    for module, subclass in (('bootchain_debian', 'DebianUpdate'), ('bootchain_arch', 'ArchUpdate')):
        if (AURORA_DIR / f'{module}.py').is_file():
            adapter, name = load(module), subclass
    bc = adapter.bootchain if adapter else load('bootchain')
    base = getattr(adapter, name) if adapter else bc.Update
    ostree = (root / 'run/ostree-booted').exists()
    composefs = not ostree and composefs_karg(root)
    chosen = bootc_class(bc, base, composefs) if ostree or composefs else base
    if adapter:
        setattr(adapter, name, functools.partial(chosen, root=root, env=env))
        saved, sys.argv = sys.argv, [sys.argv[0], *argv]
        try:
            return adapter.main()
        finally:
            sys.argv = saved
    bc.Update = chosen
    return bc.main(argv, root=root, env=env)


if __name__ == '__main__':
    sys.exit(main())
