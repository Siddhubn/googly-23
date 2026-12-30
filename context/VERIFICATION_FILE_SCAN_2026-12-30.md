# Resume scan storage hardening — 2026-12-30

Host: Linux x86_64, Python 3.12.3, Node 24.15.0. Local filesystem and
loopback mutual-TLS tests. No physical second device was used.

Python and Node receivers now open each staging directory without following
symlinks, verify regular chunk files through directory-pinned no-follow
handles, and read no more than the expected chunk length plus one byte.
Invalid chunks are unlinked relative to the pinned directory. Nonblocking
opens prevent a substituted FIFO from stalling resume scanning or duplicate
chunk verification. Focused tests checked valid resume, symlinked and
oversized chunks, FIFO replacement, directory substitution, staging-directory
symlink replacement, and unchanged outside-file content.

Commands and results:

- `PYTHONPATH=packages/python/src python3 -m unittest tests.interop.test_file_storage`: 2 passed.
- `npm test` in `packages/typescript`: 24 passed.
- `python3 scripts/test_all.py`: 24 Node tests and 59 Python tests passed; two Python tests skipped (45-second optional heartbeat and private interface without an assigned address).
- `PYTHONPATH=/tmp/googly23-build-tooling python3 scripts/build_release.py`: repeated the full gate and built a local wheel, sdist and npm tarball in `artifacts/release/0.1.0-alpha.2/`.
- `sha256sum -c SHA256SUMS` in that artifact directory: all three passed.

The full gate required loopback-socket permission outside the workspace
sandbox. The initial sandboxed run stopped at Node's socket admission test;
the permitted rerun passed. No packages were published in this change.

Final commit still reopens paths by name, and Node directory rename lacks a
proven atomic no-overwrite operation under a concurrent same-user writer.
Physical two-device LAN, alternate platforms and disk-full behavior were not
tested here. These remain release limits, not passing gates.
