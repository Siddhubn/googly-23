# Authenticated capabilities

Each peer may advertise up to 128 local capabilities. A remote peer can list
them only when the advertising peer grants it `capability.list`. Listing uses
mutual TLS and exact certificate pins. Discovery hints do not carry trusted
capability data.

Python:

```python
mesh.advertise({
    "name": "sensor.temperature", "version": "1.0", "streaming": False,
    "available": True, "metadata": {"unit": "celsius"}
})
items = await mesh.capabilities(peer_id, endpoint=(host, port), filter="sensor.")
```

TypeScript:

```ts
mesh.advertise({
  name: "sensor.temperature", version: "1.0", streaming: false,
  available: true, metadata: {unit: "celsius"}
});
const items = await mesh.capabilities(peerId, {host, port}, "sensor.");
```

Names use lowercase ASCII dot-separated segments and are at most 128
characters. Version is a nonempty ASCII string. Metadata is limited to 16 KiB;
the full listing is limited to 512 KiB. Re-advertising a standalone name
replaces its local metadata and availability. A registered RPC appears in the
same list. Advertising a name alone does not create an RPC handler or grant a
caller permission to invoke one. Registry alphas predate this source feature.
