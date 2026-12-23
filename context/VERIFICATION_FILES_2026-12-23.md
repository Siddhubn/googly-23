# File manifest verification — 2026-12-23

Status: PASS for local manifest construction, canonicalization, and validation only. This is not file-transfer conformance.

- Source revision before this slice: `7fd44ed` (`Merge RPC and capability milestone`).
- Environment: Linux x86_64, Python 3.12.3, Node v24.15.0, npm 11.12.1.
- Exact command: `/tmp/googly23-release-venv/bin/python scripts/test_all.py`.
- Result: PASS. Repository context checks passed. TypeScript build and 7 Node tests passed. Python discovery, manifest, wire, and interoperability suites passed (10 unittest cases). The interop matrix exercised Python↔Python, Node↔Node and both Python/Node directions over loopback TLS.
- Shared fixture: `protocol/test-vectors/files.json`, canonical SHA-256 `7b60d8d8fcc79528f0d1d49262d6cfe23173c5928b8b992da1473da55dc4dd2d`.
- Manifest cases: empty and multi-chunk files, nested Unicode path, shared deterministic bytes/digest, invalid chunk geometry, path traversal and platform-dangerous names, normalization, case-collision rejection, and symlink rejection.
- Not run: actual transfer, resume, receiver staging, quotas, disk-full behavior, cancellation, atomic commit, Windows/macOS filesystem tests, local race testing, fuzzing, performance, or independent review.

The alpha registry artifacts predate this source slice. This work has not been published to PyPI or npm.
