"""Safe, deterministic file manifest primitives for the files:1 extension.

This module does not transfer or install files. It only inspects regular files
and creates/validates the bounded manifest used by the future transfer layer.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
from pathlib import Path

CHUNK_SIZE = 65_536
MAX_ENTRIES = 4096
MAX_MANIFEST_BYTES = 512 * 1024
_DRIVE = re.compile(r"^[A-Za-z]:")
_RESERVED = re.compile(r"(?i)^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?$")


def validate_path(path: str) -> str:
    """Return a normalized relative POSIX path or reject unsafe names."""
    if not isinstance(path, str) or not path or "\x00" in path:
        raise ValueError("invalid path")
    if unicodedata.normalize("NFC", path) != path:
        raise ValueError("path must be NFC")
    if path.startswith("/") or "\\" in path or _DRIVE.match(path):
        raise ValueError("path must be relative POSIX")
    parts = path.split("/")
    for part in parts:
        if part in ("", ".", "..") or part.endswith((" ", ".")) or _RESERVED.fullmatch(part):
            raise ValueError("unsafe path component")
        if any(unicodedata.category(c) == "Cc" or 0xD800 <= ord(c) <= 0xDFFF for c in part):
            raise ValueError("control character in path")
        if ":" in part:
            raise ValueError("colon in path component")
    return path


def _sort_key(value: str) -> bytes:
    # RFC 8785 orders object property names by UTF-16 code units.
    return value.encode("utf-16-be", "strict")


def canonical_json(value: object) -> bytes:
    """Canonicalize the manifest's restricted JSON value domain."""
    def emit(v: object) -> str:
        if v is None or isinstance(v, (bool, str)):
            return json.dumps(v, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        if type(v) is int and abs(v) <= 9_007_199_254_740_991:
            return str(v)
        if isinstance(v, list):
            return "[" + ",".join(emit(x) for x in v) + "]"
        if isinstance(v, dict) and all(isinstance(k, str) for k in v):
            return "{" + ",".join(json.dumps(k, ensure_ascii=False) + ":" + emit(v[k])
                                    for k in sorted(v, key=_sort_key)) + "}"
        raise ValueError("unsupported canonical JSON value")
    return emit(value).encode("utf-8", "strict")


def build_manifest(root: str | Path) -> dict:
    """Hash a directory tree without following symlinks or special files."""
    supplied = Path(root).absolute()
    if supplied.is_symlink():
        raise ValueError("root must not be a symlink")
    base = supplied.resolve(strict=True)
    if not base.is_dir():
        raise ValueError("root must be a directory")
    entries: list[dict] = []
    folded: set[str] = set()

    def visit(directory: Path, prefix: str = "") -> None:
        with os.scandir(directory) as scan:
            children = sorted(scan, key=lambda e: _sort_key(e.name))
        for child in children:
            rel = validate_path(f"{prefix}/{child.name}" if prefix else child.name)
            folded_key = unicodedata.normalize("NFC", rel).lower()
            if folded_key in folded:
                raise ValueError("case-insensitive path collision")
            folded.add(folded_key)
            if child.is_symlink():
                raise ValueError("symlink is not supported")
            if child.is_dir(follow_symlinks=False):
                entries.append({"kind": "dir", "path": rel})
                visit(Path(child.path), rel)
            elif child.is_file(follow_symlinks=False):
                chunks: list[str] = []
                whole = hashlib.sha256()
                size = 0
                # O_NOFOLLOW protects the final component against replacement.
                flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                fd = os.open(child.path, flags)
                try:
                    with os.fdopen(fd, "rb", closefd=False) as stream:
                        while block := stream.read(CHUNK_SIZE):
                            whole.update(block)
                            chunks.append(hashlib.sha256(block).hexdigest())
                            size += len(block)
                finally:
                    os.close(fd)
                entries.append({"chunks": chunks, "kind": "file", "path": rel,
                                "sha256": whole.hexdigest(), "size": size})
            else:
                raise ValueError("special file is not supported")
            if len(entries) > MAX_ENTRIES:
                raise ValueError("manifest entry limit")

    visit(base)
    entries.sort(key=lambda e: _sort_key(e["path"]))
    manifest = {"entries": entries, "version": 1}
    if len(canonical_json(manifest)) > MAX_MANIFEST_BYTES:
        raise ValueError("manifest exceeds bounded single-page limit")
    return manifest


def manifest_digest(manifest: dict) -> str:
    validate_manifest(manifest)
    return hashlib.sha256(canonical_json(manifest)).hexdigest()


def validate_manifest(manifest: dict) -> None:
    if not isinstance(manifest, dict) or set(manifest) != {"entries", "version"} or type(manifest["version"]) is not int or manifest["version"] != 1:
        raise ValueError("manifest shape")
    entries = manifest["entries"]
    if not isinstance(entries, list) or len(entries) > MAX_ENTRIES:
        raise ValueError("manifest entry limit")
    paths: set[str] = set()
    folded: set[str] = set()
    previous: bytes | None = None
    for item in entries:
        if not isinstance(item, dict):
            raise ValueError("entry shape")
        path = validate_path(item.get("path"))
        key = _sort_key(path)
        if previous is not None and key <= previous:
            raise ValueError("entries must be uniquely sorted")
        previous = key
        fkey = unicodedata.normalize("NFC", path).lower()
        if path in paths or fkey in folded:
            raise ValueError("path collision")
        paths.add(path); folded.add(fkey)
        if item.get("kind") == "dir":
            if set(item) != {"kind", "path"}:
                raise ValueError("directory entry shape")
        elif item.get("kind") == "file":
            if set(item) != {"chunks", "kind", "path", "sha256", "size"}:
                raise ValueError("file entry shape")
            size, chunks = item["size"], item["chunks"]
            if type(size) is not int or size < 0 or size > 9_007_199_254_740_991:
                raise ValueError("file size")
            if not isinstance(chunks, list) or len(chunks) != (size + CHUNK_SIZE - 1) // CHUNK_SIZE:
                raise ValueError("chunk list")
            if not all(isinstance(h, str) and re.fullmatch(r"[0-9a-f]{64}", h) for h in chunks):
                raise ValueError("chunk digest")
            if not isinstance(item["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", item["sha256"]):
                raise ValueError("file digest")
        else:
            raise ValueError("entry kind")
    if len(canonical_json(manifest)) > MAX_MANIFEST_BYTES:
        raise ValueError("manifest exceeds bounded single-page limit")
    for path in paths:
        parent = path.rpartition("/")[0]
        while parent:
            if parent in paths and not any(e.get("path") == parent and e.get("kind") == "dir" for e in entries):
                raise ValueError("file cannot be a parent path")
            parent = parent.rpartition("/")[0]
