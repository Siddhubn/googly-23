# googly-23

Offline-first peer communication for Python and TypeScript. Exchange messages
between explicitly paired peers using mutual TLS 1.3.

[Documentation site (after deployment)](https://siddhubn.github.io/googly-23/) ·
[Quick start](#quick-start) · [Security](SECURITY.md) ·
[Roadmap](context/ROADMAP.md) · [Contributing](CONTRIBUTING.md)

> **Development alpha.** Manual endpoints, certificate pairing, message
> acknowledgements and request/reply are implemented. The current source adds
> partial opt-in IPv4 DNS-SD discovery and non-streaming RPC/capabilities. Published package versions predate that
> addition. Persistent sessions, file transfer and advanced modules remain in development.
> Review the [limitations](context/LIMITATIONS.md) before deployment.

The PyPI 0.1.0a1 and npm 0.1.0-alpha.2 prereleases contain the basic
manual-endpoint messaging slice. DNS-SD is currently source-only and has not
yet been released as a package update.

## Requirements

- Python 3.11+ and cryptography 41+
- Node 22+ and npm for the TypeScript SDK
- A reachable TCP endpoint. Loopback is the default.

## Quick start

From the repository root, install the Python SDK into a virtual environment.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install googly-23
# For development, use: python -m pip install -e packages/python
python examples/local_pair.py
```

The example creates two temporary identities, pairs them in process and sends
a message. It prints `accepted True {'hello': 'world'}`. For real peers,
verify each certificate fingerprint independently before importing it.

Install the TypeScript/Node SDK from npm.

```sh
npm install googly-23
```

Both packages are development alphas. Python imports use `googly_23` and Node imports use `googly-23`.

These installation steps may require network access to obtain dependencies.
Once dependencies are provisioned, the SDKs operate without hosted services.

## Pairing

Create separate private profile directories. Export a public invitation for each
peer and verify its full `cert_sha256` through a trusted channel.

```sh
googly-23 --profile ./private-a init > a.json
googly-23 --profile ./private-b init > b.json
googly-23 --profile ./private-a pair b.json --fingerprint VERIFIED_B_HASH --grant message.receive
googly-23 --profile ./private-b pair a.json --fingerprint VERIFIED_A_HASH --grant message.receive
googly-23 --profile ./private-b serve --port 8765
```

In another terminal, substitute the peer ID from `b.json`.

```sh
googly-23 --profile ./private-a send PEER_ID 127.0.0.1 8765 hello
```

Stop peers before modifying their profiles. Never share `identity.pem`.
Use `googly-23 --profile ./private-a block PEER_ID` to deny a paired peer while
retaining its local record, or `untrust PEER_ID` to remove its certificate and
grants. Re-pairing requires fingerprint verification again.
See [security architecture](context/SECURITY.md) and the
[threat model](context/THREAT_MODEL.md).

## SDKs and documentation

- [Try the 13-feature local quickstart](docs/GETTING_STARTED.md) using either Python or Node.
- [Send to several trusted peers](docs/MESSAGING.md) using bounded broadcast fanout in either SDK.
- [Keep an authenticated message session open](docs/SESSIONS.md) and reconnect explicitly.
- [Subscribe to local topic events](docs/EVENTS.md) over authenticated Python or Node peers.
- [Advertise and list trusted capabilities](docs/CAPABILITIES.md) in either SDK.
- [Use JSON streaming RPC](docs/STREAMING_RPC.md) with bounded credits and cancellation in current source.
- [Register an optional local text provider](docs/LOCAL_AI.md) without a hosted AI dependency.
- [Delegate a registered agent task](docs/AGENT_TASKS.md) with tracked status and scoped grants.
- [Watch the 29-second source feature tour](docs/demo.mp4).
- [Optional video-generation prompt](docs/VIDEO_GENERATION_PROMPT.md) for a narrated version.
- [Watch the 15-second plain-language demo](docs/everyday-demo-15s.mp4) and use the [prompt for everyone](docs/VIDEO_PROMPT_FOR_EVERYONE.md) for a narrated, translatable explainer.
- [Python API contract](context/SDK_PYTHON.md) and [Python package](packages/python/README.md)
- [TypeScript API contract](context/SDK_TYPESCRIPT.md) and [TypeScript package](packages/typescript/README.md)
- [LAN discovery](docs/DISCOVERY.md)
- [Resumable Linux file transfer and current limitations](docs/FILES.md)
- [Wire protocol](protocol/SPEC.md) and [shared test vectors](protocol/test-vectors/frames.json)
- [Current implementation status](context/STATUS.md) and [verification evidence](context/VERIFICATION_2026-12-23.md)
- [Product requirements](PRD.md) and [architecture](context/ARCHITECTURE.md)

API contracts include planned features. The status and limitations documents
identify what is implemented today.

## Development and tests

For a source checkout, install the Python package in editable mode and run
`npm ci && npm test` in `packages/typescript`. Then run from the root

```sh
python3 scripts/test_all.py
```

The interoperability tests require local TCP socket permission. They exercise
Python and Node peers in all four language directions. Build and release
instructions are in [publishing](context/PUBLISHING.md). The Python alpha is
available on [PyPI](https://pypi.org/project/googly-23/) and the Node alpha on [npm](https://www.npmjs.com/package/googly-23).

## Documentation site

Preview locally with `python3 -m http.server --directory docs 8000`.
The [Pages deployment guide](docs/DEPLOYMENT.md) explains how to enable the
GitHub Actions workflow. The site is static and uses local assets.

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md), the [code of conduct](CODE_OF_CONDUCT.md)
and [security reporting guidance](SECURITY.md). See [governance](GOVERNANCE.md)
for project decisions.

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
