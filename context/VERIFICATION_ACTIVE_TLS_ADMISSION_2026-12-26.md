# Active TLS admission verification — 2026-12-26

Host: Linux x86_64, Python 3.12.3, Node 24.15.0. Loopback only.

Both SDK listeners now cap connections with incomplete TLS handshakes at
eight. Python pauses the accepted stream before reading and upgrades it to
server-side TLS; Node counts raw connections before its secure callback.
Both retain the five-second TLS handshake timeout and existing mutual TLS,
ALPN, certificate-pin and grant checks. The Node pending-slot fallback is
5.5 seconds. Both SDKs close stalled pending sockets during shutdown.

Real-socket adversarial tests open 40 raw TCP clients without TLS and assert
no more than eight pending handshakes. After those clients close and pending
slots recover, a trusted peer completes TLS and opens a session. The tests
also hold a new handshake open during listener shutdown and check bounded
cleanup. These are process-local loopback tests, not physical LAN results.

`python3 scripts/test_all.py` passed Node 21/21 and Python 53 tests with two
environment skips. The Python listener test passed separately after the
shutdown assertion; `npm test` passed 21/21 after the Node shutdown assertion.
The skips are the optional 45-second heartbeat and private-interface test.

`PYTHONPATH=/tmp/googly23-build-tooling python3 scripts/build_release.py`
repeated that gate and built the wheel, sdist and npm tarball in
`artifacts/release/0.1.0-alpha.2/`. `sha256sum -c SHA256SUMS` passed all
three. These are local artifacts with the existing prerelease numbers; none
was published.

Fresh temporary Python virtual environments installed the wheel and sdist
with `pip --no-index --no-deps`; both imported `Mesh` and ran CLI help.
The sdist used locally cached build tooling. A temporary npm project with a
copy of the existing installed dependency tree installed the local tarball
with `npm install --offline --ignore-scripts --no-audit --no-fund`, then
imported `Mesh` and ran CLI help. A completely dependency-closed air-gap
installation was not tested.

The kernel may queue TCP connections beyond the application cap. A failed
Node TLS attempt can retain a pending slot until its fallback timer, which
delays a new client but does not exceed eight active handshakes. Per-source
rate limiting, physical two-device LAN and other OS validation remain open.
