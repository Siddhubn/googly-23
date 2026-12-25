# Explicit task owner reconciliation verification — 2026-12-25

Branch: `feature/task-owner-reconciliation`, based on merged session-stream
PR #35. Host: Linux x86_64, Python 3.12.3, Node 24.15.0. Local mutual TLS
loopback and in-process task meshes were used. Public alphas predate source.

Command: `python3 scripts/test_all.py`, output captured at
`/tmp/googly23-task-reconcile-full.log`. Result: exit 0. Node 16/16 tests,
Python 42 tests with 2 environment skips. Pack validation, site check,
TypeScript build and both quickstarts passed.

Focused commands: `PYTHONPATH=packages/python/src python3 -m unittest
discover -s tests/interop -p test_task_journal.py -v` (11/11 passed) and
`timeout 30s env PYTHONPATH=packages/python/src python3 -m unittest discover
-s tests/interop -p test_mesh.py -k test_agent_task_delegation -v` (1/1
passed). Python and Node tests restart both owner and worker journals,
confirm a terminal result without rerunning its handler, reject task-status
grant denial and malformed snapshots, and show that a running snapshot does
not extend the worker lease. Python↔Node mutual TLS tests invoke the new
snapshot RPC in both directions.

The owner keeps a recovered attempt uncertain if the worker is still running,
also uncertain, unreachable or too old to retain its record. This is an
explicit query, not automatic retry, callback replay or generation fencing.
The new method requires `rpc.invoke:googly-23.tasks.snapshot` and
`tasks.status:<type>` grants.
