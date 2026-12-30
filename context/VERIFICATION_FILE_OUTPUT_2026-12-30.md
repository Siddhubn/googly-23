# Pinned file output construction — 2026-12-30

Host: Linux x86_64, Python 3.12.3, Node 24.15.0. Local filesystem and
loopback mutual-TLS tests.

Both Linux receivers construct the temporary output tree through pinned
staging and output directory handles. Manifest path components are opened as
directories without following symlinks; files are created exclusively relative
to their parent handles. Normal nested directory commits passed. A
deterministic test replaced the output directory with a symlink after it was
opened and before manifest traversal; both SDKs rejected publication with
`INTEGRITY_FAILED`, left the outside directory untouched, and published no
target tree. Another deterministic test substituted a symlink for an
intermediate manifest directory before its file was created; both SDKs
rejected it. The output inode is checked again before rename.

Commands and results:

- `PYTHONPATH=packages/python/src python3 -m unittest tests.interop.test_file_storage`: 6 passed.
- `npm run build` and `node --test tests/file_storage.test.mjs`: passed.
- `python3 scripts/test_all.py` with loopback-socket permission: 28 Node tests and 63 Python tests ran; two Python tests skipped (optional heartbeat and private interface without an assigned address).
- `PYTHONPATH=/tmp/googly23-build-tooling python3 scripts/build_release.py`: repeated the full gate and built local wheel, sdist and npm tarball in `artifacts/release/0.1.0-alpha.2/`.
- `sha256sum -c SHA256SUMS` in that artifact directory: all three passed.
- A temporary Python virtual environment installed the wheel with `pip --no-index --no-deps` and imported `Mesh` and the file-transfer module using the host's existing `cryptography` dependency.
- A temporary npm project with a copy of the existing local dependency tree installed the tarball using `npm install --offline --ignore-scripts --no-audit --no-fund` and imported `Mesh`.

No package was published in this change.
These were offline artifact smokes with existing open-source dependencies, not
a dependency-closed air-gap installation. A fresh Python environment without
`cryptography` could install the wheel with `--no-deps` but could not import
it, as expected. The first npm smoke hit the sandbox's read-only default npm
cache; a writable temporary cache and existing dependency tree passed.

The destination absence and output inode checks precede rename and do not
establish atomic no-overwrite if a same-user process changes the destination
in between. Staging cleanup and other file-management paths still need
concurrent-mutation review. Physical two-device LAN, macOS, Windows and
ARM64 were not tested here.
