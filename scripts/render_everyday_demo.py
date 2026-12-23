#!/usr/bin/env python3
"""Render a 15-second, plain-language googly-23 demo explainer."""
from pathlib import Path
import shutil
import subprocess
import tempfile

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "everyday-demo-15s.mp4"
W, H = 1280, 720
BLACK, PANEL, WHITE, MUTED, RED = (8, 9, 11), (20, 22, 26), (248, 248, 248), (191, 194, 200), (231, 28, 36)
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

SCENES = [
    ("A SIMPLE IDEA", "Apps pass a note.", "googly-23 helps two local apps communicate.", "Imagine one app sending a message to another.", "Everyday example"),
    ("TRUST BEFORE A MESSAGE", "Check who it is. Choose what is allowed.", "Then send an encrypted message and get confirmation.", "The demo shows both apps checking each other first.", "Identity  ·  permission  ·  message  ·  confirmation"),
    ("TRY THE REAL DEMO", "See it work on one computer.", "Choose the Python or Node example in the repository.", "No cloud account or hosted service is needed for this local demo.", "File sharing and finding peers across a real network are still in development."),
]


def font(path: str, size: int):
    return ImageFont.truetype(path, size)


def centered(draw: ImageDraw.ImageDraw, text: str, y: int, face, fill, max_width=1060):
    box = draw.textbbox((0, 0), text, font=face)
    draw.text(((W - (box[2] - box[0])) / 2, y), text, font=face, fill=fill)


def draw_envelope(draw: ImageDraw.ImageDraw, x: int, y: int, label: str):
    draw.rounded_rectangle((x, y, x + 170, y + 112), radius=14, fill=(31, 33, 38), outline=WHITE, width=3)
    draw.line((x + 4, y + 8, x + 85, y + 69, x + 166, y + 8), fill=RED, width=5)
    draw.text((x + 15, y + 126), label, font=font(BOLD, 20), fill=WHITE)


def render(index: int, scene, path: Path):
    kicker, title, subtitle, detail, footer = scene
    im = Image.new("RGB", (W, H), BLACK)
    d = ImageDraw.Draw(im)
    for x in range(0, W, 64):
        d.line((x, 0, x, H), fill=(14, 15, 18), width=1)
    for y in range(0, H, 64):
        d.line((0, y, W, y), fill=(14, 15, 18), width=1)
    d.rounded_rectangle((54, 42, 1226, 678), radius=24, fill=PANEL, outline=(54, 56, 62), width=2)
    d.rectangle((54, 42, 1226, 52), fill=RED)
    centered(d, kicker, 88, font(BOLD, 19), RED)
    # Keep titles simple, broad and readable at small video sizes.
    title_face = font(BOLD, 39 if len(title) > 40 else 48)
    centered(d, title, 140, title_face, WHITE)
    centered(d, subtitle, 208, font(FONT, 25), MUTED)

    if index == 1:
        draw_envelope(d, 320, 326, "APP ONE")
        d.line((520, 380, 744, 380), fill=RED, width=7)
        d.polygon(((744, 364), (774, 380), (744, 396)), fill=RED)
        draw_envelope(d, 800, 326, "APP TWO")
        centered(d, detail, 528, font(FONT, 22), WHITE)
    elif index == 2:
        for x, name in ((310, "APP ONE"), (800, "APP TWO")):
            d.rounded_rectangle((x, 330, x + 170, 430), radius=14, fill=(29, 31, 36), outline=(112, 116, 124), width=2)
            d.rounded_rectangle((x + 17, 362, x + 153, 404), radius=9, fill=(39, 42, 48))
            label = font(BOLD, 17)
            label_width = d.textbbox((0, 0), name, font=label)[2]
            d.text((x + (170 - label_width) / 2, 373), name, font=label, fill=WHITE)
            d.ellipse((x + 62, 282, x + 108, 328), outline=RED, width=4)
            d.text((x + 75, 288), "✓", font=font(BOLD, 29), fill=WHITE)
        d.line((492, 380, 788, 380), fill=RED, width=6)
        d.rounded_rectangle((589, 346, 691, 414), radius=14, fill=(31, 33, 38), outline=RED, width=3)
        centered(d, "LOCK", 367, font(BOLD, 16), WHITE, max_width=84)
        d.rounded_rectangle((450, 457, 830, 502), radius=20, fill=(34, 37, 42), outline=RED, width=2)
        centered(d, "MESSAGE RECEIVED  ✓", 468, font(BOLD, 19), WHITE, max_width=350)
        centered(d, detail, 530, font(FONT, 19), WHITE)
    else:
        # A neutral laptop-like card with the two concrete demo commands.
        d.rounded_rectangle((276, 302, 1004, 480), radius=16, fill=(10, 11, 13), outline=(72, 75, 81), width=2)
        d.rounded_rectangle((300, 322, 980, 458), radius=10, fill=(18, 20, 23))
        d.text((330, 345), "Python  ·  examples/quickstart.py", font=font(BOLD, 25), fill=WHITE)
        d.text((330, 401), "Node     ·  examples/quickstart.mjs", font=font(BOLD, 25), fill=WHITE)
        centered(d, detail, 504, font(FONT, 18), MUTED)

    centered(d, footer, 604, font(FONT, 17), MUTED)
    d.text((104, 641), "googly-23  ·  a local communication toolkit", font=font(BOLD, 16), fill=WHITE)
    d.text((1094, 641), f"{index:02d} / 03", font=font(BOLD, 16), fill=RED)
    im.save(path, optimize=True)


def main():
    if not shutil.which("ffmpeg"):
        raise SystemExit("ffmpeg is required to render docs/everyday-demo-15s.mp4")
    with tempfile.TemporaryDirectory(prefix="g23-everyday-") as temp:
        files = []
        for index, scene in enumerate(SCENES, 1):
            path = Path(temp) / f"scene-{index}.png"
            render(index, scene, path)
            files.append(path)
        command = ["ffmpeg", "-y"]
        for path in files:
            command += ["-loop", "1", "-framerate", "30", "-t", "5", "-i", str(path)]
        command += [
            "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0,format=yuv420p",
            "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "21",
            "-movflags", "+faststart", str(OUT),
        ]
        subprocess.run(command, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    print(OUT)


if __name__ == "__main__":
    main()
