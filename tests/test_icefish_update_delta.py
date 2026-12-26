"""icefish/ci/update_delta.py: what an update downloads, by layer scheme (#5241)."""

import importlib.util
import io
import os
import tarfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "icefish" / "ci" / "update_delta.py"
spec = importlib.util.spec_from_file_location("update_delta", SCRIPT)
update_delta = importlib.util.module_from_spec(spec)
spec.loader.exec_module(update_delta)


def layer(tmp_path, name, files):
    path = tmp_path / name
    with tarfile.open(path, "w:gz") as tar:
        for member, data in files.items():
            info = tarfile.TarInfo(member)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return path


def test_store_path_of_a_member():
    store_path = update_delta.store_path
    assert store_path("/nix/store/abc-foo/bin/foo") == "abc-foo"
    assert store_path("./nix/store/abc-foo") == "abc-foo"
    assert store_path("nix/store/") is None
    assert store_path("boot/EFI/Linux/x.efi") is None


def test_one_layer_per_path_skips_the_paths_the_old_image_has(tmp_path):
    kept, fresh = os.urandom(200_000), os.urandom(10_000)
    old = layer(tmp_path, "old", {"nix/store/a-kept/f": kept})
    new = layer(
        tmp_path,
        "new",
        {"nix/store/a-kept/f": kept, "nix/store/b-new/f": fresh},
    )

    delta = update_delta.per_path_bytes([old], [new])

    # Only b-new: incompressible, so about its own size.
    assert len(fresh) <= delta < len(fresh) + 2_000


def test_files_outside_the_store_are_downloaded_in_both_schemes(tmp_path):
    uki = os.urandom(50_000)
    old = layer(tmp_path, "old", {"boot/a.efi": os.urandom(50_000)})
    new = layer(tmp_path, "new", {"boot/b.efi": uki})

    assert update_delta.per_path_bytes([old], [new]) >= len(uki)


def test_changed_layers_are_the_digests_the_other_image_lacks():
    old = {"layers": [{"digest": "s", "size": 1}, {"digest": "o", "size": 2}]}
    new = {"layers": [{"digest": "s", "size": 1}, {"digest": "n", "size": 3}]}

    removed, added = update_delta.changed_layers(old, new)

    assert [x["digest"] for x in removed] == ["o"]
    assert [x["digest"] for x in added] == ["n"]
