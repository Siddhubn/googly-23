# RPC deadline and admission evidence — 2026-12-23

Environment: Linux, Python 3.12, Node 22, four temporary mutually authenticated
loopback peers. Command:

```sh
PYTHONPATH=packages/python/src /tmp/googly23-release-venv/bin/python -m unittest tests.interop.test_mesh -v
/tmp/googly23-release-venv/bin/python scripts/test_all.py
```

Result: the interoperability matrix and wire vectors passed. A Python caller
sent `test.slow` to Python and Node receivers with a 50 ms wire deadline; both
returned `TIMEOUT`. Eight simultaneous handlers occupied the receiver slots;
the ninth returned `BUSY` in both runtimes. Existing messaging, events,
capability and RPC matrix checks still passed. The negative wrong-endpoint
test emitted the expected TLS certificate rejection log.
The full source suite also passed: context/site checks, eight Node subtests,
both 13-step local quickstarts, and ten Python tests.

Untested: noncooperative handler recovery, high-load fairness, wire CANCEL,
streaming RPC and real LAN behavior.
