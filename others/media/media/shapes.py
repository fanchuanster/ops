import math
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from media.frame import upright
from media.layers import crop_box

ROUNDING = 0.14
SMOOTHING = 2
HEART_STEPS = 180


def heart_points(left: float, top: float, right: float, bottom: float) -> list[tuple[float, float]]:
    points = []
    for step in range(HEART_STEPS):
        angle = 2 * math.pi * step / HEART_STEPS
        x = 16 * math.sin(angle) ** 3
        y = 13 * math.cos(angle) - 5 * math.cos(2 * angle) - 2 * math.cos(3 * angle) - math.cos(4 * angle)
        points.append((left + (x + 16) / 32 * (right - left), top + (12 - y) / 29 * (bottom - top)))
    return points


def drawn_shape(shape: str, size: tuple[int, int], inset: float) -> Image.Image:
    width, height = size[0] * SMOOTHING, size[1] * SMOOTHING
    margin = inset * SMOOTHING
    edges = (margin, margin, width - 1 - margin, height - 1 - margin)
    image = Image.new("L", (width, height), 0)
    draw = ImageDraw.Draw(image)
    if edges[2] <= edges[0] or edges[3] <= edges[1]:
        return image.resize(size)
    if shape == "circle":
        draw.ellipse(edges, fill=255)
    elif shape == "heart":
        draw.polygon(heart_points(*edges), fill=255)
    elif shape == "rounded":
        draw.rounded_rectangle(edges, radius=max(0, ROUNDING * min(width, height) - margin), fill=255)
    else:
        draw.rectangle(edges, fill=255)
    return image.resize(size, Image.Resampling.LANCZOS)


def shape_image(shape: str, size: tuple[int, int], feather: float = 0.0, inset: float = 0.0, picture: Path | None = None) -> Image.Image:
    if picture is not None:
        return mask_picture(picture, size)
    soft = feather * min(size)
    image = drawn_shape(shape, size, inset + soft / 2)
    if not soft:
        return image
    margin = math.ceil(soft)
    roomy = ImageOps.expand(image, margin, 0).filter(ImageFilter.GaussianBlur(soft / 4))
    return roomy.crop((margin, margin, margin + size[0], margin + size[1]))


def mask_picture(path: Path, size: tuple[int, int]) -> Image.Image:
    image = upright(path, "RGBA")
    flat = Image.new("RGBA", image.size, "black")
    flat.alpha_composite(image)
    return flat.convert("L").resize(size, Image.Resampling.LANCZOS)


def frame_mask(shape: Image.Image, canvas: tuple[int, int], outside: bool) -> Image.Image:
    image = Image.new("L", canvas, 0)
    image.paste(shape, ((canvas[0] - shape.width) // 2, (canvas[1] - shape.height) // 2))
    return ImageChops.invert(image) if outside else image


def border_image(shape: str, size: tuple[int, int], border: float, picture: Path | None = None) -> Image.Image:
    inner = shape_image(shape, size, inset=border * min(size)) if picture is None else Image.new("L", size, 255)
    white = Image.new("RGBA", size, (255, 255, 255, 0))
    white.putalpha(ImageChops.invert(inner))
    return white


def cropped_picture(path: Path, size: tuple[int, int], focus: list[float]) -> Image.Image:
    image = upright(path, "RGBA")
    left, top, width, height = crop_box(image.size, size[0] / size[1], focus)
    return image.crop((left, top, left + width, top + height)).resize(size, Image.Resampling.LANCZOS)
