"""File manifest safety and shared canonicalization tests."""
import json
import os
from pathlib import Path
import tempfile
import unittest

from googly_23.files import build_manifest, canonical_json, manifest_digest, validate_manifest, validate_path

ROOT = Path(__file__).resolve().parents[2]

class FileManifestTests(unittest.TestCase):
    def test_shared_golden_vector(self):
        fixture = json.loads((ROOT / "protocol/test-vectors/files.json").read_text())
        self.assertEqual(canonical_json(fixture["manifest"]).hex(), fixture["canonical_hex"])
        self.assertEqual(manifest_digest(fixture["manifest"]), fixture["sha256"])
        validate_manifest(fixture["manifest"])

    def test_build_empty_single_unicode_and_chunks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "folder").mkdir()
            (root / "zero.txt").write_bytes(b"")
            (root / "folder" / "ನಮಸ್ಕಾರ.txt").write_bytes(b"x" * 65536 + b"y")
            manifest = build_manifest(root)
            self.assertEqual([x["path"] for x in manifest["entries"]], ["folder", "folder/ನಮಸ್ಕಾರ.txt", "zero.txt"])
            file = manifest["entries"][1]
            self.assertEqual(file["size"], 65537)
            self.assertEqual(len(file["chunks"]), 2)
            self.assertEqual(manifest["entries"][2]["chunks"], [])
            validate_manifest(manifest)

    def test_rejects_path_attacks_and_collisions(self):
        for path in ["../x", "/tmp/x", "C:/x", "a:b", "a\\b", "a//b", "a/./b", "a/CON.txt", "bad. ", "bad\x00name", "bad\x85", "bad\ud800", "e\u0301.txt"]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                validate_path(path)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "Readme").write_text("a")
            (root / "README").write_text("b")
            with self.assertRaises(ValueError):
                build_manifest(root)

    @unittest.skipUnless(hasattr(os, "symlink"), "symlinks unavailable")
    def test_rejects_symlinks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "inside").write_text("x")
            (root / "link").symlink_to(root / "inside")
            with self.assertRaises(ValueError):
                build_manifest(root)

    def test_rejects_tampering_and_incorrect_chunk_count(self):
        m = {"version": 1, "entries": [{"kind": "file", "path": "x", "size": 1,
             "sha256": "0" * 64, "chunks": []}]}
        with self.assertRaises(ValueError):
            validate_manifest(m)

if __name__ == "__main__":
    unittest.main()
