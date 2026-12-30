"""Adversarial local staging tests for receiver chunk storage."""
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from googly_23.file_transfer import _commit, _missing, _store_chunk
from googly_23.mesh import MeshError


class ChunkStorage(unittest.TestCase):
    def test_commit_rejects_intermediate_symlink(self):
        data=b"verified chunk"
        digest=hashlib.sha256(data).hexdigest()
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            stage=root/"stage"
            stage.mkdir()
            (stage/"1-0").write_bytes(data)
            outside=root/"outside"
            outside.mkdir()

            class SwappingEntries(list):
                passes=0

                def __iter__(self):
                    self.passes+=1
                    for index,entry in enumerate(super().__iter__()):
                        if self.passes==2 and index==1:
                            (stage/"output"/"sub").rmdir()
                            (stage/"output"/"sub").symlink_to(outside,target_is_directory=True)
                        yield entry

            entries=SwappingEntries([{"kind":"dir","path":"sub"},
                {"kind":"file","path":"sub/x","size":len(data),"sha256":digest,"chunks":[digest]}])
            with self.assertRaises(MeshError) as swapped:
                _commit(root,stage,{"entries":entries},"transfer")
            self.assertEqual(swapped.exception.code,"INTEGRITY_FAILED")
            self.assertFalse((outside/"x").exists())

    def test_commit_builds_nested_directory(self):
        data=b"verified chunk"
        digest=hashlib.sha256(data).hexdigest()
        manifest={"entries":[{"kind":"dir","path":"sub"},
            {"kind":"file","path":"sub/x","size":len(data),"sha256":digest,"chunks":[digest]}]}
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            stage=root/"stage"
            stage.mkdir()
            (stage/"1-0").write_bytes(data)
            _commit(root,stage,manifest,"transfer")
            self.assertEqual((root/"transfer"/"sub"/"x").read_bytes(),data)

    def test_commit_rejects_output_directory_swap(self):
        data=b"verified chunk"
        digest=hashlib.sha256(data).hexdigest()
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            stage=root/"stage"
            stage.mkdir()
            (stage/"0-0").write_bytes(data)
            outside=root/"outside"
            outside.mkdir()

            class SwappingManifest(dict):
                reads=0

                def __getitem__(self, key):
                    if key=="entries":
                        self.reads+=1
                        if self.reads==2:
                            (stage/"output").rename(stage/"displaced")
                            (stage/"output").symlink_to(outside,target_is_directory=True)
                    return super().__getitem__(key)

            manifest=SwappingManifest(entries=[{"kind":"file","path":"sub/x",
                "size":len(data),"sha256":digest,"chunks":[digest]}])
            with self.assertRaises(MeshError) as swapped:
                _commit(root,stage,manifest,"transfer")
            self.assertEqual(swapped.exception.code,"INTEGRITY_FAILED")
            self.assertFalse((outside/"sub").exists())
            self.assertFalse((root/"transfer").exists())

    def test_commit_rejects_chunk_swapped_after_resume_scan(self):
        data=b"verified chunk"
        digest=hashlib.sha256(data).hexdigest()
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            stage=root/"stage"
            stage.mkdir()
            chunk=stage/"0-0"
            chunk.write_bytes(data)
            outside=root/"outside"
            outside.write_bytes(data)

            class SwappingManifest(dict):
                reads=0

                def __getitem__(self, key):
                    if key=="entries":
                        self.reads+=1
                        if self.reads==2:
                            chunk.unlink()
                            chunk.symlink_to(outside)
                    return super().__getitem__(key)

            manifest=SwappingManifest(entries=[{"kind":"file","path":"x",
                "size":len(data),"sha256":digest,"chunks":[digest]}])
            with self.assertRaises(MeshError) as swapped:
                _commit(root,stage,manifest,"transfer")
            self.assertEqual(swapped.exception.code,"INTEGRITY_FAILED")
            self.assertEqual(outside.read_bytes(),data)
            self.assertFalse((root/"transfer").exists())

    def test_resume_scan_pins_stage_and_rejects_unsafe_chunks(self):
        data=b"verified chunk"
        digest=hashlib.sha256(data).hexdigest()
        manifest={"entries":[{"kind":"file","path":"x","size":len(data),
            "sha256":digest,"chunks":[digest]}]}
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            stage=root/"stage"
            stage.mkdir()
            chunk=stage/"0-0"
            chunk.write_bytes(data)
            self.assertEqual(_missing(stage,manifest),[])
            outside=root/"outside"
            outside.write_bytes(data)
            chunk.unlink()
            chunk.symlink_to(outside)
            self.assertEqual(_missing(stage,manifest),[{"path":"x","ranges":[[0,1]]}])
            self.assertFalse(chunk.exists())
            self.assertEqual(outside.read_bytes(),data)
            chunk.write_bytes(data+b"extra")
            self.assertEqual(_missing(stage,manifest),[{"path":"x","ranges":[[0,1]]}])
            self.assertFalse(chunk.exists())
            os.mkfifo(chunk)
            self.assertEqual(_missing(stage,manifest),[{"path":"x","ranges":[[0,1]]}])
            self.assertFalse(chunk.exists())
            chunk.mkdir()
            with self.assertRaises(MeshError) as directory:
                _missing(stage,manifest)
            self.assertEqual(directory.exception.code,"INTEGRITY_FAILED")
            chunk.rmdir()
            stage.rename(root/"old-stage")
            stage.symlink_to(root/"old-stage",target_is_directory=True)
            with self.assertRaises(MeshError) as swapped:
                _missing(stage,manifest)
            self.assertEqual(swapped.exception.code,"INTEGRITY_FAILED")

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
            (stage/"0-0").unlink()
            os.mkfifo(stage/"0-0")
            with self.assertRaises(MeshError) as fifo:
                _store_chunk(stage,manifest,"x",0,data,digest)
            self.assertEqual(fifo.exception.code,"INTEGRITY_FAILED")
            (stage/"0-0").unlink()
            stage.rename(root/"old-stage")
            stage.symlink_to(root/"old-stage",target_is_directory=True)
            with self.assertRaises(MeshError) as swapped:
                _store_chunk(stage,manifest,"x",0,data,digest)
            self.assertEqual(swapped.exception.code,"INTEGRITY_FAILED")
            self.assertEqual(outside.read_bytes(),data)
