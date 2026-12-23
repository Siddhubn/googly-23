# Try googly-23 locally

This source-checkout demonstration uses two local peers over loopback TLS. It
does not require a hosted service, cloud API, public network, or registry
credentials. It creates temporary profiles and removes them when it exits.

## Python

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e packages/python
python examples/quickstart.py
```

## Node and TypeScript SDK

```sh
npm --prefix packages/typescript ci
npm --prefix packages/typescript run build
node examples/quickstart.mjs
```

Both scripts exercise these 13 source features:

1. Create separate local peer identities.
2. Export public certificate invitations.
3. Pair peers by full certificate fingerprints.
4. Grant scoped actions per peer.
5. Establish mutually authenticated TLS 1.3 connections.
6. Send JSON messages with acknowledgements.
7. Receive authenticated JSON messages.
8. Send binary messages with acknowledgements.
9. Receive binary payloads.
10. Make a request and receive a response.
11. List authenticated registered capabilities.
12. Invoke a permission-scoped registered RPC.
13. Create and hash a bounded local file manifest.

The demos use two peers in one process and verify fingerprints directly from
the invitations they just created. Real users should compare the full
fingerprint through a trusted out-of-band channel before pairing. The manifest
feature hashes local files and does not transfer them. LAN discovery is
opt-in, and real-LAN behavior remains unverified. The published prerelease
packages do not yet contain all of the current source-checkout features.

The examples print a numbered result for every feature. For the Python↔Node
interoperability matrix, run the repository tests from a checkout with Python
and Node dependencies installed:

```sh
python3 scripts/test_all.py
```

See the [feature status](../context/STATUS.md), [security architecture](../context/SECURITY.md), and [current limitations](../context/LIMITATIONS.md).

Watch the [captioned feature tour](demo.mp4). For a regenerated narrated
version, see the [video generation prompt](VIDEO_GENERATION_PROMPT.md). To
re-render the repository MP4, install Pillow in a tooling environment and
install `ffmpeg` from your operating system package manager, then run
`python3 scripts/render_demo_video.py`. Neither tool is a runtime SDK dependency.
