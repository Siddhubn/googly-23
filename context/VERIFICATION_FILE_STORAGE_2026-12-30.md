# Duplicate chunk storage hardening — 2026-12-30

Host: Linux x86_64, Python 3.12.3, Node 24.15.0. Local filesystem tests.

Both SDKs now open the staging directory without following symlinks and
verify duplicate chunk bytes through a no-follow file handle. Node bounds
the duplicate read to one chunk plus one byte. Actual local tests stored a
chunk, accepted a matching duplicate, then rejected a symlinked chunk and a
replaced symlink staging directory while leaving an outside file unchanged.

Focused commands: `PYTHONPATH=packages/python/src python3 -m unittest
tests.interop.test_file_storage` passed 1/1; `npm test` passed 23/23.
`python3 scripts/test_all.py` passed Node 23/23 and Python 58 tests with two
environment skips (optional heartbeat and private-interface tests).

`PYTHONPATH=/tmp/googly23-build-tooling python3 scripts/build_release.py`
repeated that gate and built local wheel, sdist and npm tarball artifacts in
`artifacts/release/0.1.0-alpha.2/`. `sha256sum -c SHA256SUMS` passed all
three. Separate temporary Python virtual environments installed wheel and
sdist with `pip --no-index --no-deps` (sdist using the local build-tool
cache) and imported the file-transfer module. A temporary npm project with
an existing local dependency tree installed the tarball using
`npm install --offline --ignore-scripts --no-audit --no-fund` and imported
`Mesh`. No package was published; a dependency-closed air-gap install was
not tested.

This tests the duplicate read path. It does not establish full resistance
against a process under the same OS user mutating directory paths during
manifest scanning or final commit. Physical LAN and non-Linux file transfer
remain NOT RUN.
