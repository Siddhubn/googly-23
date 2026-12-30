"""Adversarial local staging tests for receiver chunk storage."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from googly_23.file_transfer import _store_chunk
from googly_23.mesh import MeshError


class ChunkStorage(unittest.TestCase):
    def test_duplicate_symlink_and_stage_swap_are_rejected(self):
        data=b"verified chunk"
        digest=hashlib.sha256(data).hexdigest()
        manifest={"entries":[{"kind":"file","path":"x","size":len(data),
            "sha256":digest,"chunks":[digest]}]}
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            stage=root/"stage"
            stage.mkdir()
            self.assertEqual(_store_chunk(stage,manifest,"x",0,data,digest),"accepted")
            self.assertEqual(_store_chunk(stage,manifest,"x",0,data,digest),"duplicate")
            outside=root/"outside"
            outside.write_bytes(data)
            (stage/"0-0").unlink()
            (stage/"0-0").symlink_to(outside)
            with self.assertRaises(MeshError) as symlink:
                _store_chunk(stage,manifest,"x",0,data,digest)
            self.assertEqual(symlink.exception.code,"INTEGRITY_FAILED")
            stage.rename(root/"old-stage")
            stage.symlink_to(root/"old-stage",target_is_directory=True)
            with self.assertRaises(MeshError) as swapped:
                _store_chunk(stage,manifest,"x",0,data,digest)
            self.assertEqual(swapped.exception.code,"INTEGRITY_FAILED")
            self.assertEqual(outside.read_bytes(),data)
