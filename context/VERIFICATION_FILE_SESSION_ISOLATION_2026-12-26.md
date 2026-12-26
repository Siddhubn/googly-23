# File transfer and persistent-session isolation — 2026-12-26

Host: Linux x86_64, Python 3.12.3, Node 24.15.0, loopback mutual TLS.
Command: `PYTHONPATH=packages/python/src python3 -m unittest
tests.interop.test_mesh.Interop.test_file_offer_does_not_block_persistent_session -v`.
Result: exit 0, 1 test passed in 0.351 seconds.

Python and Node paired with explicit file, message and RPC grants. Both
directions established persistent sessions. Node opened a dedicated file
transfer to Python; the Python receiver paused its acceptance callback after
receiving FILE_OFFER. While approval was pending, Python invoked Node RPC,
sent an acknowledged message and exchanged PING/PONG on the session. Approval
then completed; the verified file matched source bytes. A reverse
Python-to-Node transfer also completed while the sessions remained available,
and a subsequent RPC succeeded.

`python3 scripts/test_all.py` passed Node 21/21 and Python 51 tests with two
environment skips after this test was added. The SDK source is unchanged from
the preceding locally built artifact milestone.

This verifies coexistence of dedicated file and session connections locally.
It does not prove file multiplexing on one socket, physical LAN throughput,
all file races, or another OS platform.
