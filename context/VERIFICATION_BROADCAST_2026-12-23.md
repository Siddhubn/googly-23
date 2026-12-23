# Broadcast fanout verification — 2026-12-23

Status: verified on Linux loopback source checkouts.

- Python and Node SDKs implement local fanout over their existing authenticated `MESSAGE` operation. One call accepts at most 32 distinct peers and runs at most eight sends concurrently.
- `PYTHONPATH=packages/python/src /tmp/googly23-release-venv/bin/python -m unittest tests.interop.test_mesh -v` passed. The matrix includes Python→Python/Node fanout, Node→Python/Node fanout, a partial failure caused by a wrong pinned endpoint, and duplicate peer ID rejection.
- `npm test` in `packages/typescript` passed TypeScript compilation and the existing unit test files.
- `/tmp/googly23-release-venv/bin/python scripts/test_all.py` passed. It ran the site/context checks, seven Node subtests, both 13-step quickstarts, and ten Python tests including the expanded interoperability matrix.
- The test fixture used temporary P-256 identities and explicit bilateral pairing. No hosted service was contacted.
- Untested: real LAN, Windows/macOS, large groups across network interfaces, durable message processing. One peer's failure does not roll back the others.
