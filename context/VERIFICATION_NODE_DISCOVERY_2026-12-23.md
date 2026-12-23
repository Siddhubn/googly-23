# Node discovery lifecycle evidence — 2026-12-23

Environment: Linux, Node 22, local source build. Commands:

```sh
cd packages/typescript && npm test
node packages/typescript/dist/cli.js --profile /tmp/googly23-node-discovery-cli discover
/tmp/googly23-release-venv/bin/python scripts/test_all.py
```

Result: TypeScript build and three test files passed. The new Mesh test checked
that discovery is absent by default, that a trusted hint is returned with its
expiry and cached endpoint, and that a revoked peer is filtered. The CLI
returned `[]` on a profile without LAN discovery. `Mesh.start()` now starts
the existing DNS-SD service after binding when LAN is explicitly selected,
and `close()` stops it. No protocol frame or dependency changed.
The full source suite passed: structural fixtures, site checks, eight Node
subtests, both 13-step quickstarts and ten Python tests. The expected
wrong-endpoint TLS rejection was logged during the negative test.

The SDK test used an injected discovery hint to exercise the lifecycle mapping.
The CLI test used a real loopback listener. No private interface was available
for an end-to-end LAN multicast test; Windows/macOS and interface change tests
remain pending. A DNS-SD hint is never authorization; the connection still
requires a paired certificate and exact pin.
