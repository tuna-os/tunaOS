#!/usr/bin/python3
"""Make Aurora's Stage 2 updater read an ostree (bootc) system correctly.

ADR 0020. Aurora's bootchain.py composes <ESP>/m1n1/boot.bin and holds every
safety check: DT ABI generation, aura and U-Boot downgrades, the one-shot
trial and atomic replacement. It reads kernels from the running /usr and from
the BLS `version` field. On ostree that field is a deployment number, and the
other deployments' kernels are outside /usr, so it refuses every run.

This file does not copy or relax one of those checks. It subclasses the updater
and changes what it reads: one kernel per ostree deployment, the booted one as
the source of the Stage 2. Then it adds checks that only make ostree stricter.
It runs Aurora's own command line, so every update-aura mode works.

On a system that ostree did not boot, Aurora's updater runs unchanged.
"""
import atexit
import functools
import importlib.util
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

AURORA_DIR = Path(os.environ.get('AURORA_BOOTCHAIN_DIR', '/usr/libexec/aurora'))
DROP_HINT = ('remove that deployment (`sudo ostree admin undeploy INDEX`, see `ostree admin status`), '
             'or let the next upgrade replace it')


def load(name):
    path = AURORA_DIR / f'{name}.py'
    spec = importlib.util.spec_from_file_location(f'aurora_{name}', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def ostree_class(bc, base):
    """`base` (Aurora's Update, or its Debian subclass), reading ostree deployments."""

    class OstreeUpdate(base):
        _deployments = None
        _scratch = None

        def deployments(self):
            """{kernel key: (deployment directory, kernel release)}, the booted kernel first.

            Every deployment directory counts, a staged or pinned one too. The
            booted kernel keeps its release as its key, which the trial commit
            compares with the running kernel.
            """
            if self._deployments is not None:
                return self._deployments
            root = self.root.resolve()
            found = sorted(p.resolve() for p in (root / 'sysroot/ostree/deploy').glob('*/deploy/*')
                           if p.is_dir() and not p.is_symlink())
            karg = re.search(r'(?:^|\s)ostree=(/ostree/\S+)', (root / 'proc/cmdline').read_text())
            if not karg:
                raise bc.Refused('the kernel command line names no ostree deployment')
            booted = (root / 'sysroot' / karg[1].lstrip('/')).resolve()
            if booted not in found:
                raise bc.Refused(f'cannot find the booted deployment {karg[1]} in /sysroot/ostree/deploy')
            images = {}
            for index, deployment in enumerate([booted] + [p for p in found if p != booted]):
                releases = sorted(p.parent.name for p in (deployment / 'usr/lib/modules').glob('*/vmlinuz'))
                if not releases:
                    raise bc.Refused(f'deployment {deployment.name} has no kernel in /usr/lib/modules, '
                                     f'so it cannot be checked; {DROP_HINT}')
                for release in releases:
                    self.validate_version(release)
                    if 'aurora' not in release:
                        raise bc.Refused(f'deployment {deployment.name} has the kernel {release}, which is not '
                                         f"an Aurora kernel, so Aurora's device trees cannot be shown to suit it; "
                                         f'{DROP_HINT}')
                    key = release if index == 0 else f'{release}+{index}.{deployment.name[:8]}'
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
            # ostree mounts /boot read-only and GRUB takes no device tree from
            # it, so the updater's /boot/dtb copies go to a directory that this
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
                                 f'Stage 2 is kept; to update it, {DROP_HINT}')
            try:
                return super().plan()
            except bc.Refused as error:
                # Aurora's advice names package commands, which ostree lacks.
                raise bc.Refused(f'{error}\nOn this ostree system, {DROP_HINT}') from None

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

    return OstreeUpdate


def main(argv=None, root=Path('/'), env=None):
    argv = sys.argv[1:] if argv is None else argv
    root = Path(root)
    debian = load('bootchain_debian') if (AURORA_DIR / 'bootchain_debian.py').is_file() else None
    bc = debian.bootchain if debian else load('bootchain')
    base = debian.DebianUpdate if debian else bc.Update
    ostree = (root / 'run/ostree-booted').exists()
    cmdline = root / 'proc/cmdline'
    if not ostree and cmdline.is_file() and 'composefs=' in cmdline.read_text():
        print('update-aura: a composefs system without ostree is not supported; Stage 2 is left as it is',
              file=sys.stderr)
        return 1
    chosen = ostree_class(bc, base) if ostree else base
    if debian:
        debian.DebianUpdate = functools.partial(chosen, root=root, env=env)
        saved, sys.argv = sys.argv, [sys.argv[0], *argv]
        try:
            return debian.main()
        finally:
            sys.argv = saved
    bc.Update = chosen
    return bc.main(argv, root=root, env=env)


if __name__ == '__main__':
    sys.exit(main())
