# Task cancel acknowledgement race verification — 2026-12-25

Branch: `fix/task-cancel-snapshot`, based on merged heartbeat PR #32. Host:
Linux x86_64, Python 3.12.3, Node 24.15.0. No physical LAN was tested.

Command: `python3 scripts/test_all.py`, output at
`/tmp/googly23-task-cancel-race.log`. Result: exit 0. Node 14/14 tests
passed; Python 39 tests passed with 2 environment skips. Pack validation,
site check, TypeScript build and both quickstarts passed.

Focused task journal tests in both SDKs simulate a worker completing before
the owner receives a cancel acknowledgement, without any completion callback
or prior owner poll. The owner then checks worker status and preserves the
completed result rather than recording a false `CANCELLED` state. If status
cannot be reached, the snapshot remains unchanged until a later update.
Callback/heartbeat grants, journal portability and lease tests continue to
pass. Public alpha packages predate this source.
