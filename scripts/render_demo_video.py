#!/usr/bin/env python3
"""Render a short, captioned source-feature tour with Pillow and ffmpeg.

This is a graphic explainer generated from verified quickstarts, not a live
screen recording. Pillow and ffmpeg are video-authoring tools, not SDK deps.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "demo.mp4"
W, H = 1280, 720
RED = (231, 28, 36)
WHITE = (245, 245, 245)
MUTED = (174, 178, 184)
BLACK = (8, 9, 11)
PANEL = (20, 22, 26)
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"

SCENES = [
    ("Connect locally. Verify explicitly.", "googly-23  /  SOURCE CHECKOUT TOUR", "13 working source features", "Python + Node  •  TLS 1.3  •  no hosted service", "A short tour of what the checked-out source can do today."),
    ("Identities and invitations", "FEATURES  01–03", "Create two independent local P-256 identities.", "Export public invitations and pair using each full certificate fingerprint.", "Real deployments must verify fingerprints through a trusted out-of-band channel."),
    ("Scoped trust, encrypted transport", "FEATURES  04–05", "Grant specific actions per peer.", "Pairing + explicit grants → mutually authenticated TLS 1.3 over loopback.", "The quickstart uses temporary local profiles and removes them on exit."),
    ("JSON and binary messaging", "FEATURES  06–09", "Send JSON with an acknowledgement.", "Send and receive binary payloads with an acknowledgement.", "Bounded frames, authenticated peers, no public listener in this demo."),
    ("Request, response, and RPC", "FEATURES  10–12", "Request / reply: { op: ping } → { op: ping }", "List authenticated capabilities, then invoke the registered demo.echo handler.", "Only explicitly registered and granted methods are callable."),
    ("Local file integrity", "FEATURE  13", "Build a directory manifest with per-file and per-chunk SHA-256.", "Validate relative paths and reject symlinks and special files.", "Manifest hashing works. File transfer and resume are still pending."),
    ("Python and Node", "INTEROPERABILITY", "Both source quickstarts run independently.", "The repository test suite also checks the Python ↔ Node loopback TLS matrix.", "The current published package prereleases are older than this source checkout."),
    ("Try it from the repository", "LOCAL QUICKSTART", "python -m pip install -e packages/python", "python examples/quickstart.py", "For Node: npm --prefix packages/typescript ci  •  build  •  node examples/quickstart.mjs"),
]


def font(path, size):
    return ImageFont.truetype(path, size)


def wrap(draw, text, face, width):
    words = text.split()
    lines, line = [], ""
    for word in words:
        test = f"{line} {word}".strip()
        if draw.textbbox((0, 0), test, font=face)[2] > width and line:
            lines.append(line); line = word
        else:
            line = test
    if line: lines.append(line)
    return lines


def render(index, scene, path):
    title, kicker, main, detail, foot = scene
    im = Image.new("RGB", (W, H), BLACK)
    d = ImageDraw.Draw(im)
    # restrained grid and node motif
    for x in range(0, W, 64): d.line((x, 0, x, H), fill=(15, 16, 19), width=1)
    for y in range(0, H, 64): d.line((0, y, W, y), fill=(15, 16, 19), width=1)
    d.rounded_rectangle((62, 54, 1218, 665), radius=18, fill=PANEL, outline=(52, 55, 61), width=2)
    d.rectangle((62, 54, 1218, 64), fill=RED)
    d.text((104, 96), kicker, font=font(BOLD, 18), fill=RED)
    d.text((104, 139), title, font=font(BOLD, 42), fill=WHITE)

    # terminal-style evidence card with actual API/feature wording
    d.rounded_rectangle((104, 223, 1176, 500), radius=14, fill=(11, 12, 14), outline=(62, 64, 68), width=2)
    d.ellipse((126, 244, 140, 258), fill=RED)
    d.ellipse((150, 244, 164, 258), fill=(224, 166, 49))
    d.ellipse((174, 244, 188, 258), fill=(68, 182, 113))
    d.text((214, 238), "verified local behavior", font=font(MONO, 16), fill=MUTED)
    face = font(BOLD, 27)
    y = 298
    for line in wrap(d, main, face, 990):
        d.text((139, y), line, font=face, fill=WHITE); y += 40
    face2 = font(MONO, 20)
    y += 16
    for line in wrap(d, detail, face2, 990):
        d.text((139, y), line, font=face2, fill=(208, 211, 215)); y += 33

    # diagram pulses
    points = [(1080, 128), (1120, 108), (1160, 130)]
    d.line(points, fill=RED, width=3)
    for x, y in points:
        d.ellipse((x-7, y-7, x+7, y+7), fill=WHITE, outline=RED, width=3)
    d.text((104, 540), foot, font=font(font.__globals__["FONT"], 17), fill=MUTED)
    d.line((104, 600, 1176, 600), fill=(55, 58, 64), width=1)
    d.text((104, 618), "googly-23  •  offline-first peer SDK", font=font(BOLD, 16), fill=WHITE)
    # slide progress indicator
    d.text((1090, 618), f"{index:02d} / {len(SCENES):02d}", font=font(MONO, 16), fill=RED)
    im.save(path, optimize=True)


def main():
    if not shutil.which("ffmpeg"):
        raise SystemExit("ffmpeg is required to render docs/demo.mp4")
    with tempfile.TemporaryDirectory(prefix="g23-video-") as temp:
        paths=[]
        for i, scene in enumerate(SCENES, 1):
            path=Path(temp)/f"slide-{i:02d}.png"; render(i, scene, path); paths.append(path)
        cmd=["ffmpeg", "-y"]
        for path in paths: cmd += ["-loop", "1", "-framerate", "30", "-t", "4", "-i", str(path)]
        chains=[]
        for i in range(len(paths)):
            chains.append(f"[{i}:v]scale={W}:{H},fps=30,setsar=1,format=yuv420p,settb=AVTB,setpts=PTS-STARTPTS[v{i}]")
        last="v0"
        for i in range(1,len(paths)):
            out=f"x{i}"
            offset=3.5*i
            chains.append(f"[{last}][v{i}]xfade=transition=fade:duration=0.5:offset={offset}[{out}]")
            last=out
        cmd += ["-filter_complex", ";".join(chains), "-map", f"[{last}]", "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-movflags", "+faststart", str(OUT)]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    print(OUT)

if __name__ == "__main__": main()
