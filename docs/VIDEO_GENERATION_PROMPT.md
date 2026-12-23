# Optional prompt for a polished generated video

The repository includes a generated 29-second feature-tour MP4 at
[`demo.mp4`](demo.mp4). This prompt can be pasted into a video generator for a
fresh version with narration. It stays within the features verified by the
local demos and test suite.

```text
Create a 35-second, 16:9, 1920×1080 product explainer for the open-source
project “googly-23”. Use a premium, restrained red, white, and near-black
visual identity. The style should feel like an elegant developer-tool launch
film: crisp vector network diagrams, careful typography, realistic terminal
windows, subtle camera movement, smooth cuts, high contrast, no people, no
cloud imagery, and no logos or interfaces copied from other products. Use a
calm, clear narrator and quiet, minimal electronic ambience. Keep the narration
and captions synchronized. Do not invent UI elements, product claims, metrics,
platform support, or features.

The subject is a source-checkout demo of a local-first Python and Node peer
communication SDK. It runs on loopback in the demonstrated quickstarts. It has
no hosted service requirement. The following thirteen capabilities are
verified in both local SDK quickstarts: local peer identity creation; public
certificate invitations; fingerprint-based pairing; scoped per-peer grants;
mutually authenticated TLS 1.3; JSON message sending and acknowledgement;
authenticated message receipt; binary sending and acknowledgement; binary
receipt; request/reply; authenticated capability listing; invoking a
registered permission-scoped RPC; and local file manifest creation and SHA-256
hashing.

Scene plan and exact narration:
0–4 seconds — Open on two distinct device nodes connecting across a clean dark
local network diagram. Title card: “googly-23” and subtitle “Connect locally.
Verify explicitly.” Narration: “googly-23 connects local applications with
explicit trust and encrypted peer communication.”
4–9 seconds — Show two local identity cards and public invitation files. Show
full fingerprints being compared, then scoped grant chips. Narration: “Create
peer identities, exchange public invitations, verify full fingerprints, and
grant only the actions each peer needs.”
9–14 seconds — Show a clear TLS 1.3 lock connecting the two local nodes. Then
show a compact JSON message and an “ACK accepted” indicator. Narration:
“Mutual TLS protects the connection. JSON messages return acknowledgements.”
14–19 seconds — Show a binary payload moving between peers and arriving with
the same byte count. Narration: “Binary messages, request and response are
available through both SDKs.”
19–25 seconds — Show a registered method named “demo.echo”, a capability-list
result, and a permission check before the response. Narration: “Applications
can list authenticated capabilities and call explicitly registered,
granted RPC handlers.”
25–30 seconds — Show a directory manifest with per-file and per-chunk SHA-256
checks, plus a clearly visible caption “Manifest hashing only — file transfer
is still in development.” Narration: “The source can hash safe local file
manifests. Resumable file transfer is still in development.”
30–35 seconds — End card with “Try the local quickstart” and exact commands
“python examples/quickstart.py” and “node examples/quickstart.mjs”. Include
“Source checkout • Python + Node • loopback demo”. Narration: “Run the
quickstart from the repository and inspect every step yourself.”

Important truth and safety constraints: present this as a source-checkout demo,
not as a production-ready or stable release. Never imply that LAN discovery is
verified on a real LAN. Never imply events, streaming RPC, file transfer,
resume, AI, agents, MCP, relay, browser support, or mobile support currently
work. Do not display real private keys, tokens, personal data, or real network
addresses. Show only loopback or abstract local nodes. Keep all essential
meaning in captions so the video works muted. Use accurate, readable captions
and avoid small or distorted text.
```
