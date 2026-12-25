# Task progress heartbeat verification — 2026-12-25

Branch: `feature/task-progress-heartbeat`, based on merged callback PR #31.
Host: Linux x86_64, Python 3.12.3, Node 24.15.0. Tests used loopback mutual
TLS and in-process fake meshes. No physical LAN or alternate OS was tested.

Command: `python3 scripts/test_all.py`, captured at
`/tmp/googly23-task-heartbeat-final.log`. Result: exit 0. Pack validation,
site check, TypeScript build and both quickstarts passed; Node 13/13 tests
passed; Python 38 tests passed with 2 environment skips for unavailable
private-interface cases.

Focused command: `PYTHONPATH=packages/python/src python3 -m unittest discover
-s tests/interop -p test_mesh.py -k test_agent_task_delegation -v` with loopback
socket access. Result: 1/1 passed. The test runs two-second registered
handlers with a 500 ms lease in both Python-owner/Node-worker and
Node-owner/Python-worker directions. Each owner observes RUNNING after 800 ms
and COMPLETED after 2.2 seconds without polling status. Unit tests also
cover progress, stale attempts, grant denial and terminal nonrenewal.

Limitations: reverse connectivity and explicit heartbeat method/task grants
are required. The callback rate is capped at ten per second, so sub-300 ms
leases can expire before renewal. No durable heartbeat replay, generation
increment, reassignment or cross-process journal sharing is implemented. The
public alpha packages predate these changes.
