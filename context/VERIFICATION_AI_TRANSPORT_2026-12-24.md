# Optional local AI transport verification — 2026-12-24

Environment: Linux loopback, Python 3.12.3, cryptography 41.0.7, Node 24.15.0.
The provider in this test is an explicitly registered deterministic text echo
callback. It is an adapter transport test, not a model inference benchmark.

| Command | Result |
|---|---|
| `npm test` in `packages/typescript` | Pass: TypeScript build and 3 Node test files |
| `PYTHONPATH=packages/python/src python3 -m unittest tests.interop.test_mesh.Interop.test_local_ai_provider_transport -v` | Pass: 1 cross-language test |
| `python3 scripts/test_all.py` | Pass: pack/site checks, both quickstarts, npm tests, 15 Python interoperability tests |
| `npm_config_cache=/tmp/googly23-npm-cache npm pack --pack-destination /tmp` | Pass: local npm tarball with 17 files and AI subpath build |

Both directions listed a model, generated text and streamed deltas over mutual
TLS. Wrong-model and missing AI grant paths returned typed errors. External
local model servers, platform adapters, model routing, embeddings, voice,
multimodal results, cancellation of external inference and installation from
the generated package artifact remain untested. The first `npm pack` attempt
was blocked by a read-only default npm cache; retry with a writable `/tmp`
cache passed. No registry upload occurred.
