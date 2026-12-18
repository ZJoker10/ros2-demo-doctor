#!/usr/bin/env python3
"""Render docs/demo.gif from the checked-in before/after terminal transcript.

This is an optional documentation helper; it requires Pillow and a monospace
font (DejaVu Sans Mono is used by default).
"""

from __future__ import annotations

import argparse
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

BG = "#0d1117"
CHROME = "#161b22"
BORDER = "#30363d"
TEXT = "#e6edf3"
MUTED = "#8b949e"
RED = "#ff7b72"
GREEN = "#3fb950"
CYAN = "#79c0ff"


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    name = "DejaVuSansMono-Bold.ttf" if bold else "DejaVuSansMono.ttf"
    path = Path("/usr/share/fonts/truetype/dejavu") / name
    return ImageFont.truetype(str(path), size)


def _section(lines: list[str], marker: str) -> list[str]:
    start = next(i for i, line in enumerate(lines) if line.startswith(marker))
    result: list[str] = []
    for line in lines[start + 1 :]:
        if line.startswith("== ") or not line and result:
            if line.startswith("== "):
                break
        if line.strip():
            result.append(line)
    return result


def _wrapped(lines: list[str], width: int = 104) -> list[str]:
    wrapped: list[str] = []
    for line in lines:
        if len(line) <= width:
            wrapped.append(line)
        else:
            wrapped.extend(
                textwrap.wrap(
                    line,
                    width=width,
                    subsequent_indent="  ",
                    break_long_words=True,
                    break_on_hyphens=False,
                )
            )
    return wrapped


def _render(lines: list[str], title: str, accent: str) -> Image.Image:
    width, height = 1120, 660
    image = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(image)
    mono = _font(16)
    small = _font(13)

    draw.rounded_rectangle((24, 20, width - 24, height - 20), radius=14, fill=CHROME, outline=BORDER)
    draw.ellipse((48, 38, 60, 50), fill="#ff5f56")
    draw.ellipse((68, 38, 80, 50), fill="#ffbd2e")
    draw.ellipse((88, 38, 100, 50), fill="#27c93f")
    draw.text((120, 35), title, font=small, fill=MUTED)

    y = 78
    for index, line in enumerate(lines):
        color = TEXT
        if line.startswith("$ "):
            color = CYAN
        elif line.startswith("[exit code: 1]"):
            color = RED
        elif line.startswith("[exit code: 0]"):
            color = GREEN
        elif line.startswith(("FAIL ", "ok ")):
            color = RED if line.startswith("FAIL ") else GREEN
        elif line.startswith("PASS "):
            color = GREEN
        elif line.startswith("PREFLIGHT "):
            color = MUTED
        draw.text((48, y), line, font=mono, fill=color)
        y += 23
    draw.rectangle((24, 20, 30, height - 20), fill=accent)
    return image


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="previews/before_after.txt")
    parser.add_argument("--output", default="docs/demo.gif")
    args = parser.parse_args()

    raw = Path(args.input).read_text(encoding="utf-8").splitlines()
    before = _wrapped(_section(raw, "== BEFORE"))
    after = _wrapped(_section(raw, "== AFTER"))
    if not before or not after:
        raise SystemExit("transcript must contain BEFORE and AFTER sections")

    frames = [
        _render(
            [line for line in before if line.startswith("$ ")],
            "ROS 2 Demo Doctor · broken fixture",
            RED,
        ),
        _render(before, "ROS 2 Demo Doctor · broken fixture", RED),
        _render(
            [line for line in after if line.startswith("$ ")],
            "ROS 2 Demo Doctor · healthy fixture",
            GREEN,
        ),
        _render(after, "ROS 2 Demo Doctor · healthy fixture", GREEN),
    ]
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(
        output,
        save_all=True,
        append_images=frames[1:],
        duration=[1200, 3200, 1200, 3200],
        loop=0,
        optimize=True,
    )
    print(f"wrote {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
