#!/usr/bin/env python3
"""Render the Day 009 animated explainer (1080x1080, captioned, muted-safe)."""
import math
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W = H = 1080
FPS = 24
BG = (16, 32, 40)
TEAL = (251, 191, 36)
AMBER = (125, 211, 252)
CREAM = (250, 246, 235)
MUTED = (190, 220, 212)
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_R = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

SCENES = [
    ("JOLMAR", "The refund promise\nfell out of the chat", "Order 88142. Refund of 42.\nThen small talk took over."),
    ("THE WINDOW", "A model sees only\nwhat you send", "A fixed token budget.\nHistory that outgrows it leaves."),
    ("THE QUIET BUG", "Oldest messages\nfall off first", "The promise leaves.\nGift wrapping stays."),
    ("THE PACKING", "Pin what must\nsurvive", "Rules and promises stay.\nRoom reserved for the reply."),
    ("THE LESSON", "Decide what leaves\nbefore it does", "Every drop reported.\nNothing vanishes quietly."),
]


def font(size, bold=True):
    return ImageFont.truetype(FONT if bold else FONT_R, size)


def wrap_center(draw, text, y, fnt, fill, spacing=18):
    for line in text.split("\n"):
        box = draw.textbbox((0, 0), line, font=fnt)
        draw.text(((W - (box[2] - box[0])) / 2, y), line, font=fnt, fill=fill)
        y += (box[3] - box[1]) + spacing
    return y


def frame(scene_idx, t):
    """t: 0..1 progress inside the scene."""
    kicker, title, body = SCENES[scene_idx]
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img, "RGBA")
    # animated dots grid
    for i in range(9):
        for j in range(9):
            x, y = 90 + i * 112, 90 + j * 112
            r = 4 + 3 * math.sin(t * math.pi * 2 + (i + j) * 0.7)
            d.ellipse([x - r, y - r, x + r, y + r], fill=(125, 211, 252, 46))
    ease = 1 - (1 - min(1, t * 2.2)) ** 3
    rise = int((1 - ease) * 46)
    # kicker pill
    kf = font(34)
    box = d.textbbox((0, 0), kicker, font=kf)
    pw = box[2] - box[0] + 56
    d.rounded_rectangle([(W - pw) / 2, 238 + rise, (W + pw) / 2, 312 + rise],
                        radius=37, fill=AMBER)
    d.text(((W - (box[2] - box[0])) / 2, 254 + rise), kicker, font=kf, fill=(20, 20, 20))
    title_size = 66 if chr(10) in title else 84
    while title_size > 40 and max(d.textbbox((0, 0), ln, font=font(title_size))[2] for ln in title.split(chr(10))) > W - 140:
        title_size -= 4
    wrap_center(d, title, 372 + rise, font(title_size), CREAM)
    d.rectangle([W / 2 - 70, 560 + rise, W / 2 + 70, 572 + rise], fill=TEAL)
    wrap_center(d, body, 622 + rise, font(46, bold=False), MUTED, spacing=22)
    # progress + footer
    d.rounded_rectangle([140, 948, 940, 962], radius=7, fill=(255, 255, 255, 36))
    d.rounded_rectangle([140, 948, 140 + 800 * ((scene_idx + t) / len(SCENES)), 962],
                        radius=7, fill=TEAL)
    footer = "DAILY BUILDS  •  Victor Enwereuzor"
    ff = font(30)
    box = d.textbbox((0, 0), footer, font=ff)
    d.text(((W - (box[2] - box[0])) / 2, 986), footer, font=ff, fill=CREAM)
    return img


def main():
    out = Path(__file__).with_name("jolmar-explainer.mp4")
    scene_seconds = 4.0
    total = int(FPS * scene_seconds * len(SCENES))
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-",
         "-f", "lavfi", "-i", "sine=frequency=220:sample_rate=44100",
         "-f", "lavfi", "-i", "sine=frequency=330:sample_rate=44100",
         "-filter_complex",
         "[1:a][2:a]amix=inputs=2,volume=0.035,afade=t=in:st=0:d=1,"
         f"afade=t=out:st={scene_seconds * len(SCENES) - 1.5}:d=1.5[a]",
         "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-shortest", str(out)],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for n in range(total):
        scene = min(len(SCENES) - 1, int(n / (FPS * scene_seconds)))
        t = (n % int(FPS * scene_seconds)) / (FPS * scene_seconds)
        proc.stdin.write(frame(scene, t).tobytes())
    proc.stdin.close()
    proc.wait()
    print(out, out.stat().st_size)


if __name__ == "__main__":
    main()
