# Final assembly chunk verification — 2026-12-30

Host: Linux x86_64, Python 3.12.3, Node 24.15.0. Local filesystem and
loopback mutual-TLS tests.

Both receivers now reopen staged chunks through a pinned staging-directory
handle during final assembly. They reject links and FIFOs, check exact size,
bound reads to one expected chunk plus one byte, and verify each chunk hash
against the manifest before writing it. Node also handles partial output
writes. A deterministic test replaces a valid chunk with a symlink after the
resume scan and before assembly; each SDK rejects commit with
`INTEGRITY_FAILED`, leaves the outside file unchanged and does not publish
the target directory.

Commands and results:

- `PYTHONPATH=packages/python/src python3 -m unittest tests.interop.test_file_storage`: 3 passed.
- `npm run build` and `node --test tests/file_storage.test.mjs`: passed.
- `python3 scripts/test_all.py` with loopback-socket permission: 24 Node tests and 60 Python tests passed; two Python tests skipped (optional heartbeat and private interface without an assigned address).
- `PYTHONPATH=/tmp/googly23-build-tooling python3 scripts/build_release.py`: repeated the full gate and built local wheel, sdist and npm tarball in `artifacts/release/0.1.0-alpha.2/`.
- `sha256sum -c SHA256SUMS` in that artifact directory: all three passed.

No package was published in this change.

This verifies the staged chunk read, not all final publication races. The
output tree and inbox root still use path-based operations, and atomic
no-overwrite directory publication under a concurrent same-user writer is
unproven. Physical two-device LAN and alternate-platform behavior were not
tested here.
