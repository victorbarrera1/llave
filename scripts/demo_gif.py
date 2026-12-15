"""Record docs/demo.gif from the real output of llave and the captions example.

Usage:  python scripts/demo_gif.py      (needs Pillow and llave installed)

Every command really runs inside examples/captions, with a throwaway license
folder, and its output is drawn frame by frame in a fake terminal window.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "examples" / "captions"
PRODUCT = '"soy candles, lavender"'

WIDTH, HEIGHT = 1260, 400
MARGIN, LINE, SIZE = 22, 23, 16
BG, FG, PROMPT, GRAY = (24, 26, 33), (230, 232, 238), (126, 211, 133), (140, 146, 160)
ANSI = {
    "31": (240, 113, 120),
    "32": (126, 211, 133),
    "33": (236, 196, 107),
    "35": (200, 150, 240),
    "36": (110, 200, 230),
    "90": (130, 136, 150),
}
FONTS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/System/Library/Fonts/Menlo.ttc",
    "C:/Windows/Fonts/consola.ttf",
]
ESCAPE = re.compile(r"\033\[([0-9;]*)m")

Span = tuple[str, tuple[int, int, int]]


def font() -> ImageFont.ImageFont:
    for path in FONTS:
        if Path(path).exists():
            return ImageFont.truetype(path, SIZE)
    return ImageFont.load_default()


def spans(line: str, default=FG) -> list[Span]:
    """Split a line with ANSI color codes into (text, rgb) pieces."""
    out: list[Span] = []
    color, pos = default, 0
    for match in ESCAPE.finditer(line):
        if match.start() > pos:
            out.append((line[pos : match.start()], color))
        codes = [c for c in match.group(1).split(";") if c and c != "1"]
        color = ANSI.get(codes[-1], default) if codes else default
        pos = match.end()
    if pos < len(line):
        out.append((line[pos:], color))
    return out


COLUMNS = (WIDTH - 2 * MARGIN) // 10


def execute(command: str, env: dict) -> list[str]:
    result = subprocess.run(
        command, shell=True, cwd=EXAMPLE, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )
    lines = result.stdout.rstrip("\n").splitlines()
    wrapped: list[str] = []
    for line in lines:
        wrapped.extend(textwrap.wrap(line, COLUMNS, break_long_words=True) or [""])
    return wrapped


def frame(screen: list[list[Span]], fnt, cursor: bool) -> Image.Image:
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img)
    for i, dot in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        draw.ellipse((MARGIN + i * 22, 12, MARGIN + i * 22 + 12, 24), fill=dot)
    visible = screen[-((HEIGHT - 52) // LINE) :]
    y = 44
    x = MARGIN
    for line in visible:
        x = MARGIN
        for text, color in line:
            draw.text((x, y), text, font=fnt, fill=color)
            x += fnt.getlength(text)
        y += LINE
    if cursor and visible:
        draw.rectangle((x + 2, y - LINE + 3, x + 11, y - 3), fill=GRAY)
    return img


def main() -> None:
    home = tempfile.mkdtemp(prefix="llave-demo-")
    env = dict(
        os.environ,
        LLAVE_HOME=home,
        LLAVE_FINGERPRINT="demo-laptop",
        PYTHONIOENCODING="utf-8",
        PYTHONUNBUFFERED="1",
    )
    key = subprocess.run(
        "llave issue --app captions --to ana@example.com --days 365 --private-key demo-seller.key",
        shell=True,
        cwd=EXAMPLE,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()

    # (what the viewer sees typed, what actually runs, seconds to hold the output)
    demo = [
        ("# captions is a small AI tool you sell. Without a license it runs in free mode:", None, 0),
        (f"python captions.py {PRODUCT} -n 3 --tone fun", None, 4.5),
        ("# Ana paid. You issue her key (or llave shows it on your Stripe thank-you page):", None, 0),
        (
            "llave issue --app captions --to ana@example.com --days 365",
            "llave issue --app captions --to ana@example.com --days 365 --private-key demo-seller.key",
            3.5,
        ),
        ("# Ana activates it once on her laptop:", None, 0),
        (
            f"python captions.py license activate {key[:28]}...",
            f"python captions.py license activate {key}",
            2.5,
        ),
        (f"python captions.py {PRODUCT} -n 3 --tone fun --hashtags", None, 4),
        ("python captions.py license status", None, 5),
    ]

    fnt = font()
    frames: list[Image.Image] = []
    durations: list[int] = []
    screen: list[list[Span]] = []

    def snap(cursor: bool, ms: int) -> None:
        frames.append(frame(screen, fnt, cursor))
        durations.append(ms)

    for shown, actual, hold in demo:
        is_comment = shown.startswith("#")
        color = GRAY if is_comment else FG
        if is_comment and screen:
            screen.clear()
        screen.append([("$ ", PROMPT)])
        snap(True, 400)
        step = 3
        for i in range(step, len(shown) + step, step):
            screen[-1] = [("$ ", PROMPT), (shown[:i], color)]
            snap(True, 30)
        snap(True, 300)
        if not is_comment:
            screen.extend(spans(line) for line in execute(actual or shown, env))
            screen.append([])
            snap(False, int(hold * 1000))
    screen.append([("$ ", PROMPT)])
    snap(True, 2000)

    target = ROOT / "docs" / "demo.gif"
    target.parent.mkdir(exist_ok=True)
    palette = [f.quantize(colors=32, method=Image.Quantize.MEDIANCUT) for f in frames]
    palette[0].save(
        target, save_all=True, append_images=palette[1:], duration=durations, loop=0, optimize=True
    )
    print(f"{target} ({target.stat().st_size // 1024} KB, {len(frames)} frames)", file=sys.stderr)


if __name__ == "__main__":
    main()
