# Task completion callback verification — 2026-12-25

Branch: `feature/task-completion-callback`, based on merged owner journal PR
#30. Host: Linux x86_64, Python 3.12.3, Node 24.15.0. No physical LAN or
alternate platform was used. The public alpha packages predate this source.

Command: `python3 scripts/test_all.py`, output in
`/tmp/googly23-task-callback-final.log`. Result: exit 0; Node 12/12 tests,
Python 37 tests with 2 environment skips. Pack validation, site check,
TypeScript build and both quickstarts passed. The skipped cases require a
private interface not supplied to this run.

Focused command: `PYTHONPATH=packages/python/src python3 -m unittest discover
-s tests/interop -p test_mesh.py -k test_agent_task_delegation -v` with loopback
socket access. Result: 1/1 passed. This test now establishes reverse
connectivity and grants, then checks owner-local completed snapshots before
any owner status poll in both Python-worker/Node-owner and
Node-worker/Python-owner directions. The connections use actual mutual TLS.
Task journal unit tests also check peer/attempt mismatch, grant denial,
idempotent callback ACK and conflicting result rejection.

Callbacks are best effort. They have no durable retry queue or progress
heartbeat, and require a reverse route or persistent session plus explicit
`rpc.invoke:googly-23.tasks.complete` and `tasks.callback:<type>` grants.
