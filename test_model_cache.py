"""Model cache: symlinks in sub-folders (the Odia model's or/) are replaced, and Cancel clears itself."""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vaani.engine import model_manager as m  # noqa: E402


def test_symlinks_in_subfolders_are_replaced():
    if os.name != "nt":
        return
    root = Path(tempfile.mkdtemp())
    blob = root / "blobs" / "abc"
    blob.parent.mkdir()
    blob.write_bytes(b"x" * 1024)
    sub = root / "snapshots" / "rev" / "or"
    sub.mkdir(parents=True)
    link = sub / "model.onnx"
    try:
        os.symlink(os.path.relpath(blob, sub), link)
    except OSError:
        return  # this account may not create symlinks (no Developer Mode): nothing to test
    m.sanitize_cache_symlinks(root)
    assert not link.is_symlink() and link.read_bytes() == b"x" * 1024


def test_cancel_request_is_cleared():
    m.request_cancel()
    assert m._cancel_requested()
    m._clear_cancel()
    assert not m._cancel_requested()


if __name__ == "__main__":
    test_symlinks_in_subfolders_are_replaced()
    test_cancel_request_is_cleared()
    print("ok")
