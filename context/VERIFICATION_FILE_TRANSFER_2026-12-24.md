# Resumable file transfer verification — 2026-12-24

Environment: Linux x86-64, Python 3.12.3, Node 24.15.0, loopback mutual TLS.
Receiver inboxes and sender profiles were temporary mode-0700 directories.

| Command | Result |
|---|---|
| `PYTHONPATH=packages/python/src python3 -m unittest tests.interop.test_mesh.Interop.test_file_transfer_python -v` | Pass: empty file, Unicode directory and multi-chunk binary file |
| `PYTHONPATH=packages/python/src python3 -m unittest tests.interop.test_mesh.Interop.test_file_transfer_node -v` | Pass: Node→Node |
| `PYTHONPATH=packages/python/src python3 -m unittest tests.interop.test_mesh.Interop.test_file_transfer_cross_language -v` | Pass: Python→Node, Node→Python and grant denial |
| `PYTHONPATH=packages/python/src python3 -m unittest tests.interop.test_mesh.Interop.test_file_resume_after_receiver_restart tests.interop.test_mesh.Interop.test_file_resume_python_receiver_node_owner -v` | Pass: partial chunk retained across Node and Python receiver restarts, then opposite SDK resumed; corrupt chunk rejected with correlated INTEGRITY_FAILED; different paired owner denied same transfer ID with CONFLICT |
| `python3 scripts/test_all.py` | Pass: pack/site checks, both quickstarts, npm tests and 21 Python interoperability tests (1 private-interface test skipped without its explicit environment variable) |
| `python3 -m pip wheel --no-index --no-deps --no-build-isolation packages/python -w /tmp/googly23-file-artifacts` | Pass: local source wheel |
| `/tmp/googly23-file-venv/bin/pip install --no-index --no-deps /tmp/googly23-file-artifacts/googly_23-0.1.0a1-py3-none-any.whl` and import smoke | Pass: `Mesh`, `LocalAI` and `send_file` import in a fresh venv with system cryptography available |
| `npm_config_cache=/tmp/googly23-npm-cache npm pack --pack-destination /tmp/googly23-file-artifacts` | Pass: local tarball; `dist/ai.js` and `dist/file_transfer.js` plus declarations included; no `.env` path in archive |

The interruption tests send an authenticated offer and one verified chunk,
then close the connection before commit. They restart the receiver and resume
with the original owner and transfer ID. The Node-owner partial leg uses the
Node identity certificate through a test-only Python TLS client, then resumes
with the Node SDK. This is a real wire exchange, not an in-memory simulation.

Not yet run: physical LAN, Windows/macOS, disk-full, same-user staging race,
large manifest pagination, quota contention, cleanup expiry, wire cancellation,
progress handle, fresh tarball dependency installation and throughput measurement. Published package alphas predate
this code. No registry publication occurred.
