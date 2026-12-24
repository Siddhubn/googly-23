# File transfer lifecycle verification — 2026-12-24

Environment: Linux loopback, Python 3.12.3, Node 24.15.0, mutual TLS.

| Command | Result |
|---|---|
| `npm run build` in `packages/typescript` | Pass: `FileTransfer` handle compiles |
| `PYTHONPATH=packages/python/src python3 -m unittest tests.interop.test_mesh.Interop.test_file_cancel_progress_and_resume -v` | Pass: 1 cross-language lifecycle test |
| `python3 scripts/test_all.py` | Pass: pack/site checks, quickstarts, npm tests and 23 Python interoperability tests (1 explicit private-interface test skipped without its environment variable) |

The test cancels Python→Node and Node→Python transfers through handles,
checks that no final destination appears, resumes each with the same transfer
ID, verifies completed byte progress in both SDKs, and checks that both inbox
setups remove a UUID staging directory aged beyond 24 hours.

Not yet run: cancellation under packet loss or disk-full, concurrent quota
contention, progress under very large manifests, physical LAN, Windows/macOS,
and a background expiry service.
