from pathlib import Path

import pillow_heif
from PIL import Image, ImageFilter, ImageOps

BACKGROUND_BLUR = 40
BACKGROUND_DARKEN = 0.25

pillow_heif.register_heif_opener()


def upright(path: str | Path, mode: str = "RGB") -> Image.Image:
    with Image.open(path) as source:
        return ImageOps.exif_transpose(source).convert(mode)


def fill_frame(path: str | Path, size: tuple[int, int]) -> Image.Image:
    image = upright(path)
    width, height = size
    background = ImageOps.fit(image, size).filter(ImageFilter.GaussianBlur(BACKGROUND_BLUR))
    background = Image.blend(background, Image.new("RGB", background.size, "black"), BACKGROUND_DARKEN)
    foreground = image.copy()
    foreground.thumbnail(size)
    background.paste(foreground, ((width - foreground.width) // 2, (height - foreground.height) // 2))
    return background
