# Non-loopback private interface verification — 2026-12-24

Host: Linux x86-64, Python 3.12.3, Node 24.15.0. `ip -brief address` showed
private container bridge `br-540f899c5b2c` at `10.0.1.1/24`. The active Wi-Fi
interface had `22.0.0.109/22`, which is not a private bind address under the
project policy. No second physical LAN device or other OS was available.

Exact test command:

```sh
GOOGLY23_PRIVATE_IFACE=10.0.1.1 PYTHONPATH=packages/python/src \
  python3 -m unittest tests.interop.test_mesh.Interop.test_private_interface_transport -v
```

Result: PASS, 1 test in 4.346 seconds. Separate Python and Node processes
bound the bridge interface, paired with exact certificate pins, exchanged
acknowledged messages in both directions, and discovered each other's IDs via
DNS-SD. The first run exposed a bug: both response parsers rejected queries
before the listener could answer them, so Node did not see a late Python hint.
After exact-query recognition and a one-response-per-source-per-second bound,
the bidirectional discovery test passed. The original failure log remains at
`/tmp/googly23-private-iface.log` only until the local temporary files expire;
the current log contains the passing run.

This proves a non-loopback local bridge path on one Linux host. It does not
prove multicast behavior across a physical switch or Wi-Fi, firewall rules,
client isolation, Windows/macOS, ARM, or mobile platforms. Those remain NOT RUN.
