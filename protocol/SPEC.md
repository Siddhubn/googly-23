# googly-23 wire protocol v1 — normative design proposal
Status: freeze after interoperability spike in P0. MUST/SHOULD describe intended implementation, not existing behavior. Extensions negotiate independently.

## 1 Transport and identity
Direct TCP/TLS 1.3, ALPN googly-23/1, authenticated both ways, no 0-RTT/application data before verification. Both endpoints import exact peer cert through trusted out-of-band process; TLS chain, validity and exact DER SHA-256 pin checked before reading/writing frames. Peer ID = lowercase hex SHA-256 over DER SubjectPublicKeyInfo (64 chars). TLS client verifies expected peer ID; TLS server derives peer from cert and checks grant. No default public CA trust for mesh sessions. No plaintext fallback. TLS session resumption disabled initially. Discovery hints not authoritative.

## 2 Framing
Each frame = four-byte unsigned big-endian length N (number of following bytes), then N bytes strict UTF-8 JSON object. 1 <= N <= 1,048,576; reject zero/oversize before allocation, invalid UTF-8/BOM, duplicate keys at any depth, nonfinite numbers, >32 nested containers, unsafe integer magnitudes (> 2^53-1), trailing data, unpaired surrogates. Decoder supports split/coalesced reads and partial EOF. Never deserialize executable objects. JSON member order insignificant; no canonical JSON required for ordinary frames. For hashable manifests, use RFC 8785 JCS (verify library equivalence); hash raw file bytes for chunks. Base64 standard padded RFC 4648; reject noncanonical encodings. Binary chunks <= 65,536 decoded bytes. JSON controls max 64 KiB (whole encoded JSON frame); MESSAGE, REQUEST, RESPONSE, RPC_REQUEST, RPC_RESULT, EVENT, CAP_RESULT, STREAM_DATA, FILE_OFFER, FILE_ACCEPT and FILE_CHUNK may use full negotiated frame cap; additionally enforce config limits.

## 3 Envelope
```json
{"v":1,"id":"00000000-0000-4000-8000-000000000001","type":"MESSAGE","body":{"kind":"json","data":{"hello":"world"},"ack":true}}
```
Required: v integer 1, id lowercase canonical UUIDv4 new per logical frame, type enum, body object. Optional: reply_to UUIDv4 (references request frame id), stream UUIDv4, seq nonnegative safe int. Unknown top-level keys reject; unknown body keys ignore only when spec explicitly marks extensible metadata; otherwise reject. Sender/peer derived from TLS, not envelope. IDs from CSPRNG. Request correlation scoped to authenticated peer + session; dedup scoped to peer + id. Sent frame IDs reused only for explicit idempotent retries with identical operation body. Error response never includes stack traces. Payloads opaque JSON values (including null) or canonical base64, not a serialized language object.

## 4 Session state
TLS_VERIFIED → HELLO_SENT/RECEIVED → READY → CLOSING → CLOSED. Each side sends HELLO first within 5s of TLS, containing peer_id (must match cert), min_version:1,max_version:1, extensions (map name to integer version), max_frame (integer <= local hard max, >= 65536). Both send HELLO_ACK reply_to matching remote HELLO, body {version:1,extensions:{intersection exact versions},max_frame:min}. READY only after both HELLOs and both ACKs received/sent. No overlap -> ERROR UNSUPPORTED_VERSION then close. Unknown type after handshake -> ERROR UNSUPPORTED_OPERATION (close for malformed framing). Negotiated max limits outgoing frames; receiver always enforces own cap. Core types never require extension. Extensions use RPC methods under reserved googly-23.* namespaces and cannot bypass grants. PING {nonce:string} → PONG same nonce and reply_to; idle heartbeat every 15s, disconnect after 45s without valid inbound frames. CLOSE {reason:string} graceful, EOF otherwise. Disconnect resolves pending requests with UNAVAILABLE; do not silently replay.

## 5 Core frame table
Required fields are listed; empty object permitted where stated. UUIDs, bounded strings, safe integers, JSON values. All response frames have reply_to unless explicitly noted. ACK body {status:"accepted"|"duplicate"} (FILE_CHUNK ACK also includes credit_bytes as defined in FILES.md) signifies receiver accepted to bounded dispatch, not app processing or durable commit. ERROR {code,message,retryable} may reference request or be unsolicited terminal. CANCEL {target:UUID} requests cooperative cancellation (does not reverse effects). PING/PONG/CLOSE only session control.

| Type | Body | Rules |
|---|---|---|
| HELLO / HELLO_ACK | see section 4 | handshake |
| PING / PONG / CLOSE | see section 4 | control |
| MESSAGE | {kind:"json"|"binary",data:JSON or base64,ack:boolean} | grant message.receive; optional ACK |
| REQUEST | {kind,data,timeout_ms:int} | grant message.request; RESPONSE or ERROR |
| RESPONSE | {kind,data} | correlates REQUEST |
| ACK | {status} | correlation; no ack of ack |
| ERROR | {code,message,retryable} | correlation when available |
| CANCEL | {target} | same peer only; ACK |
| SUBSCRIBE | {topic:string} | publisher checks event.subscribe:topic; ACK |
| UNSUBSCRIBE | {topic} | remove remote subscription; ACK |
| EVENT | {topic,event_id:UUID,data:JSON} | receiver checks event.receive:topic; fire-and-forget |
| CAP_LIST | {filter?:string} | grant capability.list |
| CAP_RESULT | {items:[Capability]} | correlation |
| RPC_REQUEST | {method,params:JSON,timeout_ms:int,streaming:boolean,idempotency_key?:string} | grant rpc.invoke:method, validate schema |
| RPC_RESULT | {value:JSON} | nonstreaming terminal |
| STREAM_OPEN | {kind:"json"|"binary"} | reply_to RPC_REQUEST, stream required, no seq |
| STREAM_CREDIT | {bytes:int} | stream required, no reply_to; receiver grants incremental bytes |
| STREAM_DATA | {data:JSON or base64} | stream and seq required; seq starts 0 increments by 1 |
| STREAM_END | {status:"ok"|"error",error?:{code,message,retryable}} | stream required, seq = next expected; terminal |
| FILE_OFFER / FILE_PAGE / FILE_ACCEPT / FILE_CHUNK / FILE_COMMIT / FILE_RESULT | see context/FILES.md | negotiated files:1; file_pages:1 for bounded ordered manifest pages; authorized offers/chunks |

Capability = {name,version,description?,input_schema?,output_schema?,streaming:boolean,metadata?:object,available:boolean}. Names lowercase dot-separated segments, ASCII [a-z0-9_-], 1–128 chars, topic allows final .* subscription (optional; exact topic required baseline). Metadata <=16 KiB; CAP_RESULT paginate via later extension if too large, baseline cap 128 and frame limit; exclude private metadata by default. Reserved googly-23.* only for modules. Methods same grammar. Timeout_ms 1..120000 default 10000; receiver bounds independently.

## 6 Streams
Sender sends OPEN; receiver validates correlated pending request then sends initial CREDIT; sender waits. Credit measured as **entire encoded JSON frame length N**, excluding the four-byte prefix, using the original received bytes, never reserialization. No data if insufficient credit. Receiver replenishes only after application consumption; cumulative outstanding credit <= 262144 bytes by default, max one DATA frame <= window. Sequence strictly increasing; gap/duplicate abort stream; no automatic resume except file chunks. END no credit, bounded control frames; cancel via target request ID, terminal error if appropriate. Disconnect fails stream. Limit per-peer concurrent streams and queues. No unbounded buffering.

## 7 Semantics
send ack indicates validated enqueue; fire-and-forget best effort. Group/broadcast is local fanout over eligible trusted peers; return per-peer outcome. No atomic group delivery. Requests never automatically retry side-effect operations. If marked idempotent by handler, caller may reuse key; handler owns durable effect semantics. Keep bounded in-memory dedup for messages (5 min, <=4096 IDs per peer; eviction/restart permits duplicates); duplicate request replies only when safe/cached. Pub/sub subscription is per session; reconnect resubscribes; no retention baseline. EVENT IDs for app dedup; no global order. All deadline durations relative to receipt; not a shared wall clock.

## 8 Errors and limits
Stable codes: INVALID_ARGUMENT, INVALID_FRAME, UNSUPPORTED_VERSION, UNSUPPORTED_OPERATION, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, TIMEOUT, CANCELLED, BUSY, RESOURCE_EXHAUSTED, CONFLICT, INTEGRITY_FAILED, UNAVAILABLE, INTERNAL. Generic sanitized message max 512 chars. Retryable only when retry safe (BUSY/UNAVAILABLE may require idempotency). Framing/auth errors close connection; unauthorized operations may receive FORBIDDEN only authenticated; rate-limit violations close when persistent. Defaults in CLI_CONFIG.md. Avoid reflecting unknown data.

## 9 Extension contract
HELLO extensions examples: files:1, file_pages:1, ai:1, agents:1, tasks:1, sync:1, mcp:1, relay:1. Extensions invoke registered googly-23.<module>.* RPC methods; permission independent of extension negotiation. The current tasks:1 retry slice accepts generations 0–2 on one worker, with a new attempt ID, identical payload digest and idempotency key, and a locally idempotent handler; stale attempts are fenced. See `protocol/test-vectors/tasks.json`. Feature docs specify schemas and lifecycle; publish versioned machine schemas during implementation. Unknown extension ignored, not executed. Browser bridge maps authorized SDK calls, not raw wire access. Relay must have a separately reviewed profile before turning on.

## 10 Conformance
Envelope schema is structural only; runtime must apply type-specific, semantic, UTF-8, raw duplicate-key, limit and state checks. Frames fixture includes positive and negative samples, not a cryptographic test suite. Both implementations independently encode/decode fixtures, add per-frame golden fixtures for all types before P2. Test mTLS trust/auth explicitly across runtimes. Protocol edits require ADR, increment appropriate version, update docs, schemas, fixtures and both SDK tests.
