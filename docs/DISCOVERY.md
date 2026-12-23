# LAN discovery

DNS-SD discovery uses IPv4 multicast on 224.0.0.251:5353 and the
`_googly-23._tcp.local.` service. Advertisements contain protocol version 1,
the public peer ID and a private IPv4 endpoint. No key material or message
payload is sent through mDNS.

Discovery is off by default. Bind only to an explicitly chosen private IPv4
interface with LAN mode enabled. DNS-SD results are untrusted hints. Pair and
verify the full certificate fingerprint independently before messaging. A
hint cannot grant trust. The library verifies TLS 1.3 and the exact certificate
pin before application data.

```python
async with Mesh("./profile", host="192.168.1.10", lan=True) as mesh:
    peers = await mesh.discover(timeout=2, trusted_only=True)
```

```ts
const mesh = await Mesh.create({
  directory: "./profile",
  host: "192.168.1.10",
  lan: true
});
try {
  await mesh.start();
  const peers = await mesh.discover({ timeoutMs: 2000, trustedOnly: true });
} finally {
  await mesh.close();
}
```

From a Node installation, the foreground CLI can perform the same bounded
lookup with an explicitly selected private interface:

```sh
googly-23 --profile ./profile discover --lan --bind 192.168.1.10 --timeout-ms 2000 --trusted-only
```

Multicast can be unavailable on guest Wi-Fi, isolated networks and restricted
interfaces. Manual endpoints remain supported. Current DNS-SD support is IPv4
only. Real LAN, operating-system and interface-change validation is pending.
