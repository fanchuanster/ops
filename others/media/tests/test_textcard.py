import pytest

from media.textcard import FONT, block_height, missing_glyphs

pytestmark = pytest.mark.skipif(not FONT.exists(), reason=f"font {FONT} is not installed")


def test_simplified_traditional_latin_and_digits_all_have_glyphs():
    assert missing_glyphs("RRSP 截止日 2027-03-01 繁體報稅，。！") == []


def test_emoji_the_font_cannot_draw_are_reported():
    assert missing_glyphs("报税 😀") == ["😀"]


def test_more_text_makes_a_taller_block():
    one_line = block_height({"text": "截止日"}, 1080, 1440)
    many_lines = block_height({"text": "截止日" * 40}, 1080, 1440)
    assert many_lines > one_line * 3
