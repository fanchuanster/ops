from media.pipeline import Clip, Plan, make_plan, reshaped, shaped_canvas, text_top, thumbnail_filter
from outlet import THUMB_SIZE, YOUTUBE, draft_meta, is_short, shorts_band


def clip(**overrides) -> Clip:
    values = dict(path="/in/a.mov", width=1920, height=1080, fps=29.97, duration=60.0, hdr=False, has_audio=True, camera=True, created="2026-12-05T10:00:00-05:00")
    return Clip(**(values | overrides))


def plan_for(clips: list[Clip], **overrides) -> Plan:
    return Plan.from_json(make_plan("walk", clips, 0.0).as_json() | overrides)


def test_landscape_that_fits_in_three_minutes_becomes_a_vertical_short():
    assert shaped_canvas(1920, 1080, 180, True, YOUTUBE) == (1080, 1920)
    assert shaped_canvas(3840, 2160, 60, True, YOUTUBE) == (2160, 3840)


def test_landscape_longer_than_a_short_stays_landscape():
    assert shaped_canvas(1920, 1080, 181, True, YOUTUBE) == (1920, 1080)


def test_short_preference_can_be_turned_off():
    assert shaped_canvas(1920, 1080, 60, False, YOUTUBE) == (1920, 1080)


def test_portrait_is_already_short_shaped():
    assert shaped_canvas(1080, 1920, 60, True, YOUTUBE) == (1080, 1920)


def test_reshaping_also_sets_the_bitrate_for_the_new_canvas():
    plan = reshaped(plan_for([clip(width=1280, height=720)]), 60, YOUTUBE)
    assert (plan.width, plan.height, plan.bitrate) == (720, 1280, "7500k")


def test_vertical_videos_up_to_three_minutes_are_shorts():
    assert is_short(1080, 1920, 180)
    assert not is_short(1080, 1920, 181)
    assert not is_short(1920, 1080, 30)


def test_landscape_thumbnails_are_scaled_and_portrait_ones_get_a_blurred_background():
    assert thumbnail_filter(3840, 2160, THUMB_SIZE) == "scale=1280:720"
    assert "boxblur" in thumbnail_filter(1080, 1920, THUMB_SIZE)


def test_draft_meta_is_public_and_tags_shorts():
    meta = draft_meta(plan_for([clip(width=1080, height=1920)]), 30.0, None, ["/in/a.mov"])
    assert (meta["privacyStatus"], meta["title"], meta["short"], meta["categoryId"]) == ("public", "walk #Shorts", True, "15")


def test_text_on_a_short_stays_above_the_shorts_buttons():
    assert text_top("bottom", 100, 1280, shorts_band(720, 1280, 30)) == int(0.72 * 1280 - 50)
    assert text_top("bottom", 100, 1080, shorts_band(1920, 1080, 30)) == int(0.85 * 1080 - 50)
