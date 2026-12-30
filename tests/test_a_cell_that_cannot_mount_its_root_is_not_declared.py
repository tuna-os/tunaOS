"""The EL10 `gnome-nvidia-hwe` cells build again, and the reason stays with them.

albacore, yellowfin and skipjack built this flavor, signed it, passed its
desktop contract and then booted into an emergency shell:

    mount: /sysroot: unknown filesystem type 'xfs'
    Dependency failed for ostree-prepare-root.service - OSTree Prepare OS/.

albacore run 34745445506 at 10.6s, yellowfin run 34738897386 at 10.3s, on a
root that really is XFS, so the cells were turned off (tunaOS#2518).

`-hwe` installs a Fedora kernel from the coreos-stable akmods bundle into an
EL10 userspace. The kernel could not load xfs for itself: its
CONFIG_MODPROBE_PATH is /usr/bin/modprobe and EL10 only has
/usr/sbin/modprobe. 20-nvidia.sh now links that path and verify-nvidia.sh fails
the build without it. tests/bats/test_nvidia_overlay.bats covers both, so this
file does not repeat it.

albacore's Gate boot passed (run 52773504100), so all three cells build.
yellowfin and skipjack have not had their own Gate boot. A cell that fails
sysroot.mount goes back to `build_image = false`; drop it from these tests in
the same change.
"""

import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / ".github/build-config.yml"
EL10_FAMILY = ("albacore", "yellowfin", "skipjack")


def _variants():
    return {v["id"]: v for v in yaml.safe_load(CONFIG.read_text())["variants"]}


class TheEl10HweNvidiaCellsBuild(unittest.TestCase):
    def test_every_el10_variant_builds_it(self):
        variants = _variants()
        for variant in EL10_FAMILY:
            with self.subTest(variant=variant):
                flavor = next(f for f in variants[variant]["flavors"]
                              if f["id"] == "gnome-nvidia-hwe")
                self.assertTrue(flavor.get("build_image"))
                # The akmods-nvidia-open kmods are x86_64 only.
                self.assertEqual(flavor["platforms"], ["linux/amd64"])

    def test_the_history_stays_beside_the_flag(self):
        # The way back to `build_image = false` needs the symptom and the issue.
        text = (ROOT / "tunaos.toml").read_text()
        self.assertIn("unknown filesystem type 'xfs'", text)
        self.assertIn("tunaOS#2518", text)


if __name__ == "__main__":
    unittest.main()
