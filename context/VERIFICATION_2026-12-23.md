# Verification evidence

Environment: Linux x86-64, Python 3.12.3, cryptography 41.0.7,
OpenSSL 3.0.13, Node 24.15.0, TypeScript 5.9.3. Working tree uncommitted.
Executed 2026-12-23 UTC. No WAN access was required by runtime tests.

| Command | Result |
|---|---|
| `python3 scripts/verify_pack.py` | PASS, 32 design files, 16 structural vectors, 18 IDs |
| `cd packages/typescript && npm test` | PASS, TypeScript build and shared wire vectors |
| `PYTHONPATH=packages/python/src python3 -m unittest discover -s tests/interop -v` | PASS, 2 tests, 12 directed peer pairs covering Python/Python, Python/Node, Node/Python, Node/Node; JSON ACK and request/reply, binary round trips, wrong pin, denied grant and revocation |
| `python3 -m pip wheel --no-index --no-deps --no-build-isolation packages/python -w artifacts/python` | PASS |
| setuptools `build_sdist` from packages/python | PASS |
| `cd packages/typescript && npm pack --offline --pack-destination ../../artifacts/npm` | PASS |
| Wheel install in fresh venv with system site packages, `pip install --no-index --no-deps` | PASS, import and CLI help |
| npm tarball install in empty project using local npm cache, `npm install --offline --ignore-scripts` | PASS, ESM import and CLI help |

Loopback tests require permission to bind TCP sockets. The default sandbox
returned EPERM. The successful run used approved local socket access. An expected
TLS verification error was logged by asyncio for the revoked peer. The first
run exposed an incompatible cryptography datetime property and a test worker
shutdown issue, both corrected before the passing run.

Artifacts are in ignored `artifacts/python/` and `artifacts/npm/`. The Python
install reused system cryptography and build tooling. Fully isolated dependency
installation, real LAN, Windows, macOS, ARM64, performance, sustained load,
independent audit and WAN-isolation instrumentation remain unverified.

Final `python3 scripts/test_all.py` passed after atomic identity creation
changes. The sdist also installed successfully using the same offline venv
and imported Mesh. Installed npm dependency metadata lists MIT, BSD-3-Clause,
0BSD and Apache-2.0 licenses. This is a metadata inspection, not a legal audit.

## Documentation site

- `python3 scripts/check_site.py` passed, including 22 local and external link
  references and three copy targets. External URLs were not checked by this script.
- `node --check docs/site.js` passed.
- Obscura loaded the site from a temporary loopback HTTP server and returned
  the expected title and page content.
- `PYTHONPATH=packages/python/src python3 examples/local_pair.py` passed.
- GitHub Pages deployment has not run. This checkout has no Git remote.

## Public release verification

- PyPI 0.1.0a1: public index lists the wheel and normalized source archive.
  A fresh venv ran `pip install googly-23`, imported Mesh and ran CLI help.
- npm 0.1.0-alpha.2: staged, approved with account 2FA, and verified as
  the latest tag. A fresh project ran `npm install googly-23` and imported Mesh.
- The initial npm alpha.1 submission also became public after a delay.
- The first PyPI source upload was rejected due to legacy naming. A normalized
  source archive built with current setuptools was accepted. Release builds
  now require setuptools 77 or newer.


## DNS-SD implementation slice

`/tmp/googly23-release-venv/bin/python scripts/test_all.py` passed after the
DNS-SD codec, SDK API and CLI changes. TypeScript includes two DNS-SD tests.
Python discovery tests cover the shared vectors, pointer bounds, cache expiry
and trusted-peer filtering. A local multicast probe observed Python discover a
Node advertisement on loopback. Loopback is excluded by the Node LAN safety
filter, so the reverse direction did not pass and is not counted as LAN
interoperability. No private LAN interface was present. Real LAN and
cross-platform discovery remain unverified.
