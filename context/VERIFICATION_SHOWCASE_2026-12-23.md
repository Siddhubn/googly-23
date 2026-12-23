# Quickstart and video verification — 2026-12-23

Status: PASS for the local source quickstarts and generated explainer.

- Environment: Linux x86_64, Python 3.12.3, Node v24.15.0, npm 11.12.1, ffmpeg available.
- Exact verification command: `/tmp/googly23-release-venv/bin/python scripts/test_all.py`.
- Result: PASS. Context/site checks passed; TypeScript build plus 7 Node tests passed; both numbered quickstarts ran end-to-end; Python suite passed 10 unittest cases including the existing Python/Node loopback TLS interoperability matrix.
- Each quickstart printed 13 successful feature steps. JSON and binary send/receive, RPC and capability lookup, and manifest hashing returned expected values. Python and Node independently produced manifest SHA-256 `4ec27c42ac7cc147fe866d8544696ea0521e7742eb3534aba2e303eff82c8a70` for the same demo file content.
- Video command: `python3 scripts/render_demo_video.py`.
- Artifact: `docs/demo.mp4`, H.264 MP4, 1280×720, 28.5 seconds, 768,602 bytes. Frame inspection confirmed the red/white/black visual style, readable captions, and explicit limitation text.
- The video is a generated graphic explainer, not a screen recording. It claims only verified local source features and clearly says manifests do not transfer files. No audio narration was generated.
- Not demonstrated: actual file transfer, events, streaming RPC, real-LAN discovery, production deployment, Windows/macOS, or packaged versions from npm/PyPI. Public prereleases still predate this source work.
