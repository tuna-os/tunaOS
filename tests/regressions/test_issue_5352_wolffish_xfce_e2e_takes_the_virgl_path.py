"""tunaOS#5352: the wolffish:xfce e2e cell runs with virgl.

wolffish:xfce runs xfwl4 (smithay) under greetd, like brussels:xfce and the
EL10 XFCE cells. image-installer run 48299169860 gave it no GPU: xfwl4 logged
"failed to initialize gpu err=NoRenderNode" and "Failed to initialize primary
GPU node", exited, and greetd restarted the session until the unit failed.
Live boot found "no readiness stamp below $XDG_RUNTIME_DIR" on both lanes.

Falsification: drop wolffish:xfce from GPU_CELLS and both tests fail.
"""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _matrix():
    spec = importlib.util.spec_from_file_location("matrix", ROOT / "scripts/installer-e2e/matrix.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_gpu_for_gives_wolffish_xfce_the_virgl_path():
    assert _matrix().gpu_for("xfce", "wolffish:xfce")


def test_the_matrix_row_has_gpu_true():
    cell = {"cell": "wolffish:xfce", "desktop": "xfce", "filesystem": "ext4",
            "bootloader": "systemd-boot", "backend": "composefs", "arches": ["amd64"]}
    rows = _matrix().rows([cell], {"wolffish"}, frozenset())
    assert rows and rows[0]["gpu"] is True
