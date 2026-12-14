from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from media.pipeline import text_size, text_top
from media.profile import setting

FONT = Path(setting("FONT", "/System/Library/Fonts/Hiragino Sans GB.ttc"))
FONT_BOLD_INDEX = int(setting("FONT_INDEX", "2"))
LINE_SPACING = 1.2
STROKE_RATIO = 0.09
MAX_WIDTH = 0.84
FILL = (255, 255, 255, 255)
STROKE = (0, 0, 0, 255)
NOT_A_CHARACTER = "\U0010fffd"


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


def text_font(width: int, height: int, scale: float | None) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT), text_size(width, height, scale), index=FONT_BOLD_INDEX)


def drawn(char: str, font: ImageFont.FreeTypeFont) -> bytes:
    image = Image.new("L", (font.size * 2, font.size * 2))
    ImageDraw.Draw(image).text((0, 0), char, font=font, fill=255)
    return image.tobytes()


def missing_glyphs(text: str) -> list[str]:
    font = ImageFont.truetype(str(FONT), 48, index=FONT_BOLD_INDEX)
    unknown = drawn(NOT_A_CHARACTER, font)
    return sorted({char for char in text if not char.isspace() and drawn(char, font) == unknown})


def block_height(text: dict, width: int, height: int) -> int:
    font = text_font(width, height, text.get("size"))
    stroke = max(2, int(font.size * STROKE_RATIO))
    lines = wrapped(text["text"], font, width * MAX_WIDTH)
    return int(font.size * LINE_SPACING) * len(lines) + stroke * 2


def text_card(text: dict, width: int, height: int, bottom_limit: float | None, out: Path) -> tuple[float, float]:
    font = text_font(width, height, text.get("size"))
    size = font.size
    stroke = max(2, int(size * STROKE_RATIO))
    lines = wrapped(text["text"], font, width * MAX_WIDTH)
    line_height = int(size * LINE_SPACING)
    block = line_height * len(lines) + stroke * 2
    top = text_top(text.get("anchor", "top"), block, height, bottom_limit)
    card = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(card)
    for row, line in enumerate(lines):
        length = font.getlength(line)
        x = min(max(text.get("x", 0.5) * width - length / 2, stroke), width - length - stroke)
        y = top + stroke + row * line_height
        draw.text((x, y), line, font=font, fill=FILL, stroke_width=stroke, stroke_fill=STROKE)
    card.save(out)
    longest = max(font.getlength(line) for line in lines)
    middle = min(max(text.get("x", 0.5) * width, longest / 2 + stroke), width - longest / 2 - stroke)
    return middle, top + block / 2
