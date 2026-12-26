# Bounded explicit session reconnect — 2026-12-26

Host: Linux x86_64, Python 3.12.3, Node 24.15.0, loopback mutual TLS.
Command: `PYTHONPATH=packages/python/src python3 -m unittest
tests.interop.test_mesh.Interop.test_bounded_reconnect_after_peer_restart_in_both_directions -v`.
Result: exit 0, 1 test passed in 2.035 seconds.

Two peers paired and established sessions in both directions. Node stopped;
Python began explicit reconnect to the same pinned identity and endpoint,
which initially refused connections. Node restarted from its existing
profile on the same port; Python reconnected and sent a new acknowledged
message. Python then stopped and restarted similarly while Node's explicit
reconnect was pending. Node reconnected and sent a new message. Both peer
IDs remained unchanged. Revoking the peer on each side made a subsequent
reconnect return `UNAUTHENTICATED` instead of retrying.

`PYTHONPATH=/tmp/googly23-build-tooling python3 scripts/build_release.py`
passed Node 21/21 and Python 52 tests with two environment skips and built
the local wheel, sdist and npm tarball under
`artifacts/release/0.1.0-alpha.2/`. Fresh temporary environments installed
all three offline with cached dependencies; installed `Mesh.reconnect`
imports passed. `sha256sum -c SHA256SUMS` passed. The artifacts were not
published.

The retry loop has at most five setup attempts and one overall timeout. It
does not replay application operations or automatically reconnect after a
session drop. Physical LAN interruption, interface changes, automatic
resubscription and alternate operating systems remain NOT RUN.
