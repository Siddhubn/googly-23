# Agent task foundation verification — 2026-12-24

Environment: Linux loopback, Python 3.12.3, Node 24.15.0, mutual TLS.
The local handlers returned their typed input; no external model or shell ran.

| Command | Result |
|---|---|
| `npm run build` in `packages/typescript` | Pass: optional `tasks` and `agents` modules compile |
| `PYTHONPATH=packages/python/src python3 -m unittest tests.interop.test_mesh.Interop.test_agent_task_delegation -v` | Pass: 1 cross-language test |
| `python3 scripts/test_all.py` | Pass: pack/site checks, both quickstarts, npm tests and 22 Python interoperability tests (1 private-interface test skipped without its environment variable) |
| `python3 -m pip wheel --no-index --no-deps --no-build-isolation packages/python -w /tmp/googly23-agent-artifacts` and fresh venv install/import | Pass: local wheel includes `Tasks` and `Agents`, installed without registry access using preprovisioned system cryptography |
| `npm_config_cache=/tmp/googly23-npm-cache npm pack --pack-destination /tmp/googly23-agent-artifacts` | Pass: tarball includes `dist/tasks.js`, `dist/agents.js` and declarations; no `.env` path |

The test registers matching agent cards and two task types in Python and Node.
It exercises Python→Node and Node→Python delegation, task status/result,
cooperative cancellation in both directions, invalid input schema, a reused
task/idempotency key with changed payload, and removal of an agent grant.

Not yet run: crash/restart recovery, lease heartbeat, stale generation fencing,
retry/reassignment, callback loss, real local model agent, long task slot
pressure, external side effects, approval tokens, fresh npm tarball dependency
installation and alternate platforms.
