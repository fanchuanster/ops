import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from pipeline import text_size, text_top

FONT = Path(os.environ.get("YTB_FONT", "/System/Library/Fonts/Hiragino Sans GB.ttc"))
FONT_BOLD_INDEX = int(os.environ.get("YTB_FONT_INDEX", "2"))
LINE_SPACING = 1.2
STROKE_RATIO = 0.09
MAX_WIDTH = 0.84
FILL = (255, 255, 255, 255)
STROKE = (0, 0, 0, 255)


def wrapped(text: str, font: ImageFont.FreeTypeFont, limit: float) -> list[str]:
    lines = []
    for paragraph in text.split("\n"):
        line = ""
        for unit in tokens(paragraph):
            candidate = f"{line}{unit}" if line else unit.lstrip()
            if line and font.getlength(candidate) > limit:
                lines.append(line.rstrip())
                line = unit.lstrip()
                continue
            line = candidate
        lines.append(line.rstrip())
    return lines


def tokens(paragraph: str) -> list[str]:
    units = []
    word = ""
    for char in paragraph:
        if char.isascii() and not char.isspace():
            word += char
            continue
        if word:
            units.append(word)
            word = ""
        units.append(char)
    if word:
        units.append(word)
    return units


def text_card(text: dict, width: int, height: int, short: bool, out: Path) -> None:
    size = text_size(width, height, text.get("size"))
    font = ImageFont.truetype(str(FONT), size, index=FONT_BOLD_INDEX)
    stroke = max(2, int(size * STROKE_RATIO))
    lines = wrapped(text["text"], font, width * MAX_WIDTH)
    line_height = int(size * LINE_SPACING)
    block = line_height * len(lines) + stroke * 2
    top = text_top(text.get("anchor", "top"), block, height, short)
    card = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(card)
    for row, line in enumerate(lines):
        length = font.getlength(line)
        x = min(max(text.get("x", 0.5) * width - length / 2, stroke), width - length - stroke)
        y = top + stroke + row * line_height
        draw.text((x, y), line, font=font, fill=FILL, stroke_width=stroke, stroke_fill=STROKE)
    card.save(out)
