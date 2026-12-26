# TCP admission limit verification — 2026-12-26

Host: Linux x86_64, Python 3.12.3, Node 24.15.0. Both listeners request an
eight-entry TCP backlog. Node sets `TLSServer.maxConnections=32` before
listening; the existing five-second handshake timeout remains.

`npm test` passed 21/21. Its new test opened 40 raw local TCP clients without
completing TLS, then observed fewer than 40 retained connections and no more
than 32 on the Node server. The Node test uses actual sockets, not a mock.
`PYTHONPATH=/tmp/googly23-build-tooling python3 scripts/build_release.py`
passed Node 21/21 and Python 50 tests with two environment skips, then built
wheel, sdist and npm tarball under `artifacts/release/0.1.0-alpha.2/`.
`sha256sum -c SHA256SUMS` passed. Fresh local wheel and sdist environments
installed with pip `--no-index --no-deps` (sdist using cached build tooling),
and a fresh npm project installed the tarball with `--offline`. Installed
`Mesh` imports passed in all three. These local artifacts were not published.

The OS may queue or reject excess TCP connects in different orders. This
evidence does not establish a strict eight-active-TLS-handshake limit. Python
still checks its 32-connection cap after TLS, and neither implementation has
a per-source connection rate limiter. Physical LAN and other OS behavior
remain NOT RUN.
