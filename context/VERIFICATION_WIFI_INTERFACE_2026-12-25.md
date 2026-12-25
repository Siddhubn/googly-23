# Private Wi-Fi interface validation — 2026-12-25

Host: Linux x86_64, Python 3.12.3, Node 24.15.0. Read-only `ip -brief addr`
showed `wlp0s20f3` UP at `10.50.0.175/24`. No network settings were changed.

Command: `timeout 20s env GOOGLY23_PRIVATE_IFACE=10.50.0.175
PYTHONPATH=packages/python/src python3 -m unittest
tests.interop.test_mesh.Interop.test_private_interface_transport -v`.
Result: exit 0, 1 test passed in 4.263 seconds. Separate Python and Node
processes bound the Wi-Fi address, paired with certificate fingerprints,
exchanged acknowledged messages in both directions and discovered each
other's peer IDs through DNS-SD.

Both processes ran on one Linux host. The packets did not need to traverse
the physical Wi-Fi medium. A second device, macOS, Windows, ARM64, firewall
and client-isolation behavior remain NOT RUN. This is interface validation,
not a physical two-device LAN claim.
