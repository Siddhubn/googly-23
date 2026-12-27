# Maintained sessions (development source)

An opt-in maintained session reconnects after a connection loss and
resubscribes to the exact topics you name. Pair both devices and verify
fingerprints first. The subscriber must grant the publisher
`event.receive:<topic>`, and the publisher must grant the subscriber
`event.subscribe:<topic>`.

Python:

```python
events = asyncio.Queue()
handle = mesh.maintain(peer_id, endpoint=("192.168.1.20", 4242),
    topics=["orders.created"], on_event=events.put_nowait)
try:
    await handle.wait_ready(timeout=10)
    event = await events.get()
finally:
    await handle.close()
```

Node:

```ts
const handle = mesh.maintain(peerId, {
  endpoint: {host: "192.168.1.20", port: 4242},
  topics: ["orders.created"],
  onEvent: event => console.log(event),
});
try {
  await handle.waitReady(10000);
} finally {
  await handle.close();
}
```

Each recovery performs a new mutual TLS, exact pin, ALPN and protocol
handshake. An in-flight message or RPC fails on disconnect; the maintenance
loop never replays it. Topic subscriptions are best effort and events during
the outage are not retained. The callback receives events only after the new
subscription is acknowledged. A revoked peer or denied subscription stops
maintenance. Call `close()` to stop background attempts and close the
maintained session. A callback error stops maintenance. Failed reconnect
cycles use capped exponential backoff with jitter. Node stops waiting when
the handle closes; a connection attempt already in progress can finish by
its deadline, and any late session is closed without subscribing.

This API is present in current source builds. The public development alphas
predate it. Physical two-device LAN and alternate-platform validation remain
open; see [engineering status](../context/STATUS.md).
