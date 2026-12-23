# Plain-language video verification — 2026-12-23

Status: PASS for the local video artifact and documentation links.

- Audience and wording: general audience, short everyday terms, app-to-app note example. The prompt explicitly says this is a toolkit for app makers, not a finished chat/file-sharing app.
- Video command: `python3 scripts/render_everyday_demo.py`.
- Artifact: `docs/everyday-demo-15s.mp4`, H.264 MP4, 1280×720, exactly 15 seconds, 127,872 bytes.
- Visual review: extracted frames at 2, 7 and 13 seconds. They show two apps passing a note, identity checks and a lock, an explicit “MESSAGE RECEIVED” confirmation, then the Python/Node local demo commands and limitations.
- Documentation: `docs/VIDEO_PROMPT_FOR_EVERYONE.md` includes an exact 15-second prompt and a longer 40-second plain-language narration with translation and accuracy instructions.
- Site and link check: `python3 scripts/check_site.py` passed with 29 links and 3 copy targets after the site embed was added.
- Full regression command: `/tmp/googly23-release-venv/bin/python scripts/test_all.py`. Result: PASS. It ran 7 Node tests, both 13-step quickstarts and 10 Python tests, including Python/Node interoperability.
- Scope caveat: the video is a captioned graphic illustration, not a live screen recording. File sharing is in development. Discovery across a real network remains unverified.
