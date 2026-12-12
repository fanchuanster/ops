from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from media.frame import fill_frame

SLIDE = (1080, 1440)
WHITE = (250, 250, 250)


def heic_portrait_shot_sideways(folder: Path) -> Path:
    sensor = Image.new("RGB", (4032, 3024), (20, 160, 90))
    ImageDraw.Draw(sensor).rectangle((0, 0, 1000, 3024), fill=WHITE)
    exif = Image.Exif()
    exif[0x0112] = 6
    path = folder / "portrait.heic"
    sensor.save(path, exif=exif.tobytes())
    return path


def landscape(folder: Path) -> Path:
    path = folder / "landscape.jpg"
    Image.new("RGB", (4032, 3024), (200, 30, 60)).save(path)
    return path


def close(a: tuple[int, ...], b: tuple[int, ...], tolerance: int = 12) -> bool:
    return all(abs(x - y) <= tolerance for x, y in zip(a, b))


def test_a_sideways_heic_portrait_comes_out_upright_at_the_slide_size(tmp_path):
    framed = fill_frame(heic_portrait_shot_sideways(tmp_path), SLIDE)
    assert framed.size == SLIDE
    assert close(framed.getpixel((540, 40)), WHITE)
    assert not close(framed.getpixel((540, 1400)), WHITE)


def test_a_three_by_four_portrait_fills_a_three_by_four_slide_whole(tmp_path):
    framed = fill_frame(heic_portrait_shot_sideways(tmp_path), SLIDE)
    assert close(framed.getpixel((2, 2)), WHITE)
    assert close(framed.getpixel((1077, 1437)), (20, 160, 90))


def test_a_landscape_photo_sits_whole_on_a_darker_blurred_copy(tmp_path):
    framed = fill_frame(landscape(tmp_path), SLIDE)
    assert framed.size == SLIDE
    centre, edge = framed.getpixel((540, 720)), framed.getpixel((540, 20))
    assert close(centre, (200, 30, 60))
    assert edge[0] < centre[0]


@pytest.mark.parametrize("size", [(1080, 1920), (1080, 1440), (1440, 1080)])
def test_any_frame_size_is_honoured(tmp_path, size):
    assert fill_frame(landscape(tmp_path), size).size == size
