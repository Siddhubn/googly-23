# Local topic events (source SDKs)

Both source SDKs support exact-topic subscriptions over a dedicated mutual-TLS
connection. The subscriber must grant the publisher `event.receive:<topic>`.
The publisher must grant the subscriber `event.subscribe:<topic>`. Pairing and
fingerprint verification are required in both directions before subscribing.
Topics are lowercase ASCII segments separated by dots, up to 128 characters.
Wildcard subscriptions are not supported.

Python, after creating, pairing and starting `publisher` and `subscriber`:

```python
publisher.grant(subscriber.id, ["event.subscribe:orders.created"])
subscriber.grant(publisher.id, ["event.receive:orders.created"])
async with await subscriber.subscribe(
    publisher.id, "orders.created", endpoint=(publisher.host, publisher.port)
) as events:
    await publisher.publish("orders.created", {"order": 42})
    event = await anext(events)
    print(event["peer"], event["data"])
```

Node, with similarly paired and started `publisher` and `subscriber`:

```ts
await publisher.grant(subscriber.id, ["event.subscribe:orders.created"]);
await subscriber.grant(publisher.id, ["event.receive:orders.created"]);
const events = await subscriber.subscribe(publisher.id, "orders.created", {
  host: publisher.host, port: publisher.port
});
try {
  await publisher.publish("orders.created", {order: 42});
  console.log((await events.next()).value);
} finally {
  await events.close();
}
```

`publish` returns per-subscriber outcomes. Delivery is best effort: a successful
write does not mean application consumption. Events have UUIDv4 IDs for
application deduplication. There is no retention, replay, global order or
automatic resubscribe. Each peer may hold one subscription per topic. Up to 32 active subscriptions are accepted per peer and
up to eight event writes run concurrently. A subscriber closes its iterator to
release its connection. Grant changes are checked again before each event
write and on the receiving side before yielding the event.

The current session layer does not implement heartbeat or reconnect. Recreate
the subscription after a disconnection. The published registry alphas predate
this source feature.
Calling `close()` sends an `UNSUBSCRIBE` frame and waits briefly for the
publisher's acknowledgement when no event read is active. If a read is active
or the connection has failed, it closes the socket directly. Both paths
release the publisher's in-memory subscription.
