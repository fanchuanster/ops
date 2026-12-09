from pathlib import Path

from quality import judge, looks_like_screenshot
from takeout import live_photo_partner, media_name_for_sidecar, parse_sidecar


def test_plain_sidecar_maps_to_its_title():
    assert media_name_for_sidecar("IMG_0337.JPG.supplemental-metadata.json", "IMG_0337.JPG") == "IMG_0337.JPG"


def test_numbered_sidecar_maps_to_numbered_media():
    assert media_name_for_sidecar("IMG_0337.JPG.supplemental-metadata(1).json", "IMG_0337.JPG") == "IMG_0337(1).JPG"


def test_sidecar_zero_location_means_unknown():
    sidecar = parse_sidecar({"photoTakenTime": {"timestamp": "1560000000"}, "geoData": {"latitude": 0.0, "longitude": 0.0}})
    assert sidecar.taken == 1560000000
    assert sidecar.latitude is None


def test_live_photo_motion_pairs_with_still():
    assert live_photo_partner(Path("IMG_1.MP4"), {"IMG_1.HEIC", "IMG_1.MP4"}) == "IMG_1.HEIC"


def test_standalone_video_has_no_partner():
    assert live_photo_partner(Path("IMG_2.MOV"), {"IMG_2.MOV"}) is None


def test_png_without_camera_is_screenshot():
    assert looks_like_screenshot(".png", None)


def test_stripped_jpeg_at_screen_size_is_not_screenshot():
    assert not looks_like_screenshot(".jpg", None)


def test_live_motion_is_never_an_accidental_video():
    assert not judge(".mp4", 1920, 1080, "Apple", None, None, 1.5, True).accidental_video


def test_short_standalone_video_is_accidental():
    assert judge(".mov", 1920, 1080, "Apple", None, None, 1.0, False).accidental_video


def test_screenshot_is_not_called_blurry():
    assert not judge(".png", 1170, 2532, None, 5.0, 200.0, None, False).blurry


def item(path, taken, phash="0" * 16, sharpness=100.0, favorited=False, unusable=False, latitude=None, longitude=None):
    from curate import Item
    return Item(path, taken, latitude, longitude, phash, sharpness, False, None, favorited, unusable)


def test_long_gap_starts_a_new_event():
    from curate import split_events
    assert len(split_events([item("a", 0), item("b", 7 * 3600)])) == 2


def test_moving_far_starts_a_new_event():
    from curate import split_events
    events = split_events([item("a", 0, latitude=31.2, longitude=121.5), item("b", 600, latitude=30.3, longitude=120.2)])
    assert len(events) == 2


def test_similar_shots_seconds_apart_are_one_burst():
    from curate import bursts
    assert len(bursts([item("a", 0), item("b", 2, phash="0" * 15 + "3")])) == 1


def test_different_scenes_are_separate_bursts():
    from curate import bursts
    assert len(bursts([item("a", 0), item("b", 2, phash="f" * 16)])) == 2


def test_burst_keeps_the_favourite_then_the_sharpest():
    from curate import best_of
    assert best_of([item("a", 0, sharpness=900), item("b", 1, sharpness=50, favorited=True)]).path == "b"
    assert best_of([item("a", 0, sharpness=90), item("b", 1, sharpness=300)]).path == "b"


def test_episode_drops_unusable_and_collapses_bursts():
    from curate import episode_picks
    event = [item("a", 0, sharpness=10), item("b", 1, sharpness=500), item("c", 100, phash="f" * 16, unusable=True)]
    assert [pick.path for pick in episode_picks(event, 10)] == ["b"]


def test_episode_respects_the_limit_in_time_order():
    from curate import episode_picks
    event = [item(str(n), n * 1000, phash=f"{n:016x}" if n % 2 else "f" * 16) for n in range(10)]
    picks = episode_picks(event, 4)
    assert len(picks) == 4
    assert [pick.taken for pick in picks] == sorted(pick.taken for pick in picks)


def test_picked_files_with_the_same_name_do_not_overwrite_each_other():
    from picker import unique_name
    taken = {"IMG_1234.JPG"}
    assert unique_name("IMG_1234.JPG", "AF1QipNabcdefghijkl", taken) == "IMG_1234_AF1QipNabcde.JPG"
    assert unique_name("IMG_9999.JPG", "AF1QipN", taken) == "IMG_9999.JPG"


def test_picker_durations_fall_back_when_missing_or_malformed():
    from picker import duration_seconds
    assert duration_seconds("5s", 1.0) == 5.0
    assert duration_seconds("1800.5s", 1.0) == 1800.5
    assert duration_seconds(None, 7.0) == 7.0
    assert duration_seconds("soon", 7.0) == 7.0
