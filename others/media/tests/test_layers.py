import math

import pytest

from media.layers import (
    CAMERA_DEFAULTS,
    Frame,
    Mask,
    Overlay,
    Picture,
    animated,
    box_size,
    compose,
    covering_span,
    crop_box,
    frame_span,
    key_color,
    merged_spans,
    needs_subject,
    overlay_aspect,
    retimed_camera,
    retimed_keys,
    retimed_mask,
    validate_layers,
    values,
)
from media.pipeline import InvalidEdit, render_graph

FRAME = Frame(1080, 1440, 30, 10.0)


def unmoved(time):
    return time


def found(name):
    return name.startswith("overlays/")


def evaluated(expression: str, time: float) -> float:
    names = {"t": time, "clip": lambda value, low, high: min(max(value, low), high), "gte": lambda a, b: float(a >= b)}
    return eval(expression, {"__builtins__": {}}, names)


def overlay(**fields) -> dict:
    return {"source": "overlays/cat.png", "start": 1.0, "end": 3.0} | fields


def drawn(**fields) -> Overlay:
    return Overlay(overlay(**fields), Picture(1, False), [Picture(2, False)], (378, 378))


def keyed(*points) -> list:
    return values({"keys": [dict(zip(("at", "zoom", "ease"), point)) for point in points]}, "zoom", CAMERA_DEFAULTS)


def test_a_value_holds_before_the_first_keyframe_and_after_the_last():
    expression = animated(keyed((2, 1.0), (4, 2.0)), "t")
    assert [evaluated(expression, time) for time in (0, 2, 3, 4, 9)] == pytest.approx([1, 1, 1.5, 2, 2])


def test_smooth_keyframes_start_slowly_and_linear_ones_do_not():
    smooth = animated(keyed((0, 0.0), (1, 1.0)), "t")
    linear = animated(keyed((0, 0.0), (1, 1.0, "linear")), "t")
    assert evaluated(smooth, 0.1) < evaluated(linear, 0.1) == pytest.approx(0.1)


def test_a_cut_keyframe_jumps_at_its_time():
    expression = animated(keyed((0, 1.0), (2, 2.0, "cut")), "t")
    assert (evaluated(expression, 1.99), evaluated(expression, 2)) == (1, 2)


def test_keyframes_that_land_on_the_same_time_jump_instead_of_dividing_by_zero():
    assert evaluated(animated(keyed((1, 1.0), (1, 3.0)), "t"), 1) == 3


def test_a_property_without_keyframes_keeps_the_item_value():
    item = {"x": 0.2, "keys": [{"at": 1, "y": 0.3}]}
    assert values(item, "x", {"x": 0.5}) == [(0.0, 0.2, "smooth")]


def test_a_picture_is_never_drawn_larger_than_the_frame():
    assert box_size(0.5, 1.0, FRAME) == (540, 540)
    width, height = box_size(3.0, 0.5, FRAME)
    assert (width, height) == (720, 1440)


def test_a_circle_is_cut_from_a_square_around_the_focus():
    aspect = overlay_aspect({"shape": "circle"}, (1920, 1080))
    assert crop_box((1920, 1080), aspect, [1.0, 0.5]) == (840, 0, 1080, 1080)


def test_green_is_keyed_in_the_colours_of_the_footage_and_its_spill_removed():
    assert key_color("#00ff00") == ("0xAD2A1A", "green")
    assert key_color("#ffffff")[1] is None


def test_overlay_frames_are_rounded_and_mask_frames_cover_every_touched_frame():
    item = {"start": 1.02, "end": 1.98}
    assert frame_span(item, 30) == (31, 59)
    assert covering_span(item, 30) == (30, 60)


def test_overlapping_subject_spans_are_cut_out_once():
    assert merged_spans([(50, 60), (0, 10), (5, 20)]) == [(0, 20), (50, 60)]


def test_only_things_behind_the_subject_and_subject_masks_need_a_cutout():
    edit = {"texts": [{"behind": True}, {}], "overlays": [{}], "masks": [{"shape": "subject"}, {"shape": "circle"}]}
    assert needs_subject(edit) == [{"behind": True}, {"shape": "subject"}]


def test_a_still_overlay_is_placed_directly_and_a_moving_one_is_transformed():
    still = ";".join(compose(FRAME, [], [], [drawn()], [], None).lines)
    moving = ";".join(compose(FRAME, [], [], [drawn(keys=[{"at": 1, "x": 0.2}, {"at": 2, "x": 0.8}])], [], None).lines)
    assert "perspective" not in still and "overlay=351:531" in still
    assert "perspective" in moving


def test_masks_come_before_the_camera_and_overlays_after_it():
    mask = Mask({"start": 1, "end": 2}, Picture(3, False), (324, 324))
    lines = compose(FRAME, [{"at": 0, "zoom": 1.5}], [mask], [drawn()], [], None).lines
    outputs = [line.rsplit("[", 1)[1] for line in lines]
    assert outputs.index("mask0v]") < outputs.index("camera]") < outputs.index("layer0v]")


def test_the_subject_is_laid_over_what_is_behind_it():
    text = {"text": "hi", "start": 1.0, "end": 2.0}
    scene = compose(FRAME, [], [], [], [(1, text)], 2)
    assert scene.video == "[infront]" and scene.lines[-1].startswith("[behind1_v1][subject]overlay")


def test_overlay_sound_joins_the_recording_before_the_music():
    item = overlay(source="overlays/cat.mov", volume=0.5)
    scene = compose(FRAME, [], [], [Overlay(item, Picture(1, True), [Picture(2, False)], (378, 378), True)], [], None)
    graph = render_graph([], None, 10.0, False, 1.0, scene.video, scene.audio, 3)
    assert "adelay=1000:all=1" in scene.lines[-2] and graph.endswith("[heard]loudnorm=I=-14:TP=-1.5:LRA=11,volume=1[a]")


def test_music_comes_after_every_other_input():
    graph = render_graph([{"text": "x", "start": 0.0, "end": 1.0}], {"track": "a.mp3"}, 10.0, False, 1.0, "[camera]", "[0:a]", 4)
    assert "[camera][t4]overlay" in graph and "[5:a]atrim" in graph


def test_overlay_keyframes_shift_with_a_start_that_snapped_to_a_beat():
    item = {"start": 1.0, "keys": [{"at": 1.0, "x": 0}, {"at": 2.0, "x": 1}]}
    assert [key["at"] for key in retimed_keys(item, 1.2, unmoved)] == [1.2, 2.2]


def test_a_quick_punch_in_lands_on_the_beat_without_collapsing():
    keys = [{"at": 2.1, "zoom": 1}, {"at": 2.3, "zoom": 1.5}, {"at": 5.0, "zoom": 1}]
    assert [key["at"] for key in retimed_camera(keys, unmoved, [2.0, 5.1])] == [2.0, 2.2, 5.1]


def test_a_mask_follows_its_footage_however_little_is_left():
    assert retimed_mask({"start": 1.0, "end": 2.0}, lambda time: min(time, 1.05), 10.0)["end"] == 1.05
    assert retimed_mask({"start": 1.0, "end": 2.0}, lambda time: 1.0, 10.0) is None


@pytest.mark.parametrize("edit, reason", [
    ({"overlays": [overlay(source="../secret.png")]}, "not a file"),
    ({"overlays": [overlay(end=40)]}, "outside"),
    ({"overlays": [overlay(widht=0.3)]}, "unknown widht"),
    ({"overlays": [overlay(width=0)]}, "width"),
    ({"overlays": [overlay(opacity=True)]}, "opacity"),
    ({"overlays": [overlay(x=math.nan)]}, "x must be"),
    ({"overlays": [overlay(cutout={"color": "green"})]}, "#00ff00"),
    ({"overlays": [overlay(cutout="subject", border=0.02)]}, "not both"),
    ({"overlays": [overlay(cutout={"subject": {"x": 0.5}})]}, "x, y and size"),
    ({"overlays": [overlay(shape="star")]}, "shape"),
    ({"overlays": [overlay(focus=0.5)]}, "focus"),
    ({"masks": [{"start": 0, "end": 1, "effect": "melt"}]}, "effect"),
    ({"masks": {"start": 0}}, "must be a list"),
    ({"camera": [{"at": 1, "zoom": 0.5}]}, "zoom"),
    ({"camera": [{"at": 2, "zoom": 1}, {"at": 1, "zoom": 2}]}, "after the one before"),
    ({"camera": [{"zoom": 2}]}, "lacks at"),
    ({"camera": [{"at": 1, "zoom": 2, "ease": "bouncy"}]}, "ease"),
    ({"subject": [{"at": 1, "x": 0.5}]}, "lacks"),
    ({"texts": [{"text": "x", "keys": [{"at": 1, "x": 0.5}]}]}, "unknown x"),
])
def test_mistakes_are_refused_with_the_reason(edit, reason):
    with pytest.raises(InvalidEdit, match=reason):
        validate_layers(edit, 10.0, found)


def test_a_full_edit_is_accepted():
    validate_layers({
        "camera": [{"at": 0, "zoom": 1}, {"at": 1, "zoom": 1.4, "x": 0.6, "ease": "linear"}],
        "masks": [{"start": 0, "end": 2, "shape": "subject", "outside": True, "effect": "blur"}, {"start": 0, "end": 1, "shape": "overlays/m.png"}],
        "subject": [{"at": 0, "x": 0.5, "y": 0.5, "size": 0.4}],
        "overlays": [overlay(cutout={"color": "#00ff00", "similarity": 0.2}), overlay(cutout={"subject": {"x": 0.5, "y": 0.5, "size": 0.5}}, behind=True)],
        "texts": [{"text": "x", "behind": True, "keys": [{"at": 1, "scale": 0.5}, {"at": 2, "scale": 1}]}],
    }, 10.0, found)
