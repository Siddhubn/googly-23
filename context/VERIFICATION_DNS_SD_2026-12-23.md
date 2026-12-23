# Verification evidence — DNS-SD milestone

Environment: Linux x86-64, Python 3.12.3, cryptography 41.0.7, Node 24.15.0.
Changes are local and not yet published as package versions.

- `/tmp/googly23-release-venv/bin/python scripts/test_all.py`: PASS. Includes
  TypeScript build and tests, shared framing and DNS-SD vectors, Python packet
  parser/cache tests, and the 4-pair-direction mutual TLS messaging suite.
- `PYTHONPATH=packages/python/src python -m googly_23 discover --help`: PASS.
- `node packages/typescript/dist/cli.js --help`: PASS.
- A temporary loopback multicast probe observed Python receive and parse a Node
  DNS-SD announcement. Node intentionally filters loopback as a LAN endpoint,
  so full bidirectional discovery was not demonstrated.
- No non-loopback private interface was available in this environment. Real LAN,
  Windows, macOS, interface changes and multicast-unavailable fallback remain
  unverified. Discovery stays disabled by default.
- The existing wrong-certificate adversarial test emits an expected asyncio TLS
  verification diagnostic. It rejects the untrusted certificate.

## Capability and non-streaming RPC slice

The same `/tmp/googly23-release-venv/bin/python scripts/test_all.py` command
passed after adding CAP_LIST and non-streaming RPC. The Python/Node matrix now
covers capability discovery and `test.echo` invocation in every direction.
The RPC implementation is partial. Input/output schema validation, streaming,
cancellation, idempotency handling and persistent sessions remain pending.
