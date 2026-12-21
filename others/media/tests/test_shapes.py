import pytest
from PIL import Image

from media.scene import asset
from media.shapes import border_image, cropped_picture, frame_mask, shape_image


@pytest.mark.parametrize("shape", ["rounded", "circle", "heart"])
def test_shapes_fill_the_middle_and_leave_the_corners(shape):
    image = shape_image(shape, (200, 200))
    assert image.getpixel((100, 100)) == 255 and image.getpixel((0, 0)) == 0


def test_a_feathered_shape_fades_out_before_the_edge_of_its_box():
    image = shape_image("rect", (200, 200), feather=0.2)
    assert image.getpixel((0, 100)) < 10 and 60 < image.getpixel((20, 100)) < 200 and image.getpixel((100, 100)) == 255


def test_a_border_is_white_at_the_rim_and_clear_inside():
    image = border_image("circle", (200, 200), 0.05)
    assert image.getpixel((100, 3)) == (255, 255, 255, 255) and image.getpixel((100, 100))[3] == 0


def test_an_outside_mask_covers_everything_but_the_shape():
    image = frame_mask(shape_image("circle", (100, 100)), (300, 400), True)
    assert image.getpixel((0, 0)) == 255 and image.getpixel((150, 200)) == 0


def test_a_sticker_keeps_its_transparency(tmp_path):
    sticker = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
    sticker.paste((255, 0, 0, 255), (25, 25, 75, 75))
    sticker.save(tmp_path / "s.png")
    picture = cropped_picture(tmp_path / "s.png", (50, 50), [0.5, 0.5])
    assert picture.getpixel((2, 2))[3] == 0 and picture.getpixel((25, 25)) == (255, 0, 0, 255)


def test_files_outside_the_work_folder_are_not_used(tmp_path):
    root = tmp_path / "root"
    (root / "overlays").mkdir(parents=True)
    (root / "overlays" / "a.png").touch()
    (tmp_path / "secret.png").touch()
    assert asset(root, "overlays/a.png") and asset(root, "../secret.png") is None and asset(root, "overlays") is None
