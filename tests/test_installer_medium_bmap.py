"""make-bmap.sh reports the sparse ratio from the bmap bmaptool writes (tunaOS#5088)."""

import os
import stat
import subprocess
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "installer-medium/publish/make-bmap.sh"
WORKFLOW = ROOT / ".github/workflows/image-installer.yml"

FAKE = textwrap.dedent("""\
    #!/usr/bin/env bash
    # fake bmaptool create --output OUT IMAGE
    cat > "$3" <<XML
    <bmap version="2.0">
      <ImageSize> 4000000 </ImageSize>
      <BlockSize> 4096 </BlockSize>
      <MappedBlocksCount> 250 </MappedBlocksCount>
    </bmap>
    XML
    """)


def test_reports_sparse_ratio(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake = bindir / "bmaptool"
    fake.write_text(FAKE)
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    iso = tmp_path / "medium.iso"
    iso.write_bytes(b"x")
    summary = tmp_path / "summary.md"
    env = {**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}"}
    out = subprocess.run(
        ["bash", str(SCRIPT), str(iso), str(tmp_path / "medium.bmap"), str(summary)],
        env=env, capture_output=True, text=True, check=True,
    ).stdout
    assert "mapped 0.00 GB (25.6%" in out or "(25.6% " in out
    assert "Block map" in summary.read_text()
    assert (tmp_path / "medium.bmap").is_file()


def test_missing_image_fails(tmp_path):
    r = subprocess.run(["bash", str(SCRIPT), str(tmp_path / "none"), str(tmp_path / "o")],
                       capture_output=True, text=True)
    assert r.returncode != 0


def test_workflow_publishes_bmap_with_receipt():
    text = WORKFLOW.read_text()
    assert "make-bmap.sh" in text
    assert "${{ env.WORK }}/medium.bmap" in text
