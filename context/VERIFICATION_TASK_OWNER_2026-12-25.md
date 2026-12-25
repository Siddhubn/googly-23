# Task owner journal verification — 2026-12-25

Source branch: `feature/task-owner-journal`, based on `main` at `63f5b6b`.
Host: Linux x86_64, Python 3.12.3, Node 24.15.0. Local loopback sockets were
available; no physical LAN or alternate OS was used. No registry publication.

Command: `python3 scripts/test_all.py` from the repository root, with output
captured at `/tmp/googly23-owner-journal-final.log`. Result: exit 0. Pack
validation passed (32 required files, 25 fixtures, 18 IDs), site checks passed
(29 links, 3 copy targets), TypeScript build passed, Node test runner passed
11/11, and Python interoperability runner passed 36 tests with 2 environment
skips. The runner also executed both language quickstarts. The skipped cases
require a physical/private interface not supplied to this run.

Focused command: `PYTHONPATH=packages/python/src python3 -m unittest discover
-s tests/interop -p test_task_journal.py -v`. Result: 6/6 passed. Tests write
owner journals through each SDK and load them in the other SDK. They verify
completed results, conservative uncertain recovery, malformed progress
rejection, immutable terminal snapshots, and preservation of lease expiry
when a Python handler raises during cancellation.

Limits: one generation per task, no callback reconciliation or approved
retry, and no concurrent processes sharing a journal. The alpha registry
packages do not include these source changes.
