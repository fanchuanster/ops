from pathlib import Path

import pytest

from media.pipeline import (
    Clip,
    Plan,
    canvas,
    classify,
    imported_name,
    clip_graph,
    filter_path,
    shake_name,
    InvalidEdit,
    atempo_chain,
    draft_edit,
    keep_segments,
    original_volume,
    output_length,
    paced_segments,
    parse_motion,
    render_graph,
    still_spans,
    text_top,
    validate_edit,
    with_attribution,
    make_plan,
    parse_silences,
    slug_for,
    speech_coverage,
    target_fps,
    transcript_lines,
    video_bitrate,
    video_graph,
    video_codec,
    music_summary,
    quiet_spans,
    parse_listening,
    InvalidListening,
    shaped_canvas,
    beat_grid,
    fit_to_beats,
    matches_timeline,
    remap,
    retimed_text,
    retimed_segments,
    footage_to_keep,
    rendered_length,
    srt_text,
    thumbnail_filter,
    caption_texts,
    CAPTION_ANCHOR,
    clip_spans,
    join_graph,
    transitions,
)
from media.profile import Profile


def clip(**overrides) -> Clip:
    values = dict(path="/in/a.mov", width=1920, height=1080, fps=29.97, duration=60.0, hdr=False, has_audio=True, camera=True, created="2026-12-05T10:00:00-05:00")
    return Clip(**(values | overrides))


def plan_for(clips: list[Clip], **overrides) -> Plan:
    return Plan.from_json(make_plan("walk", clips, 0.0).as_json() | overrides)


def test_slug_uses_the_local_recording_date_and_a_cleaned_name():
    assert slug_for("Walk in High Park!", "2026-12-04T23:30:00-05:00") == "2026-12-04-walk-in-high-park"


def test_slug_keeps_chinese_names():
    assert slug_for("多倫多 散步", "2026-12-04T10:00:00-05:00") == "2026-12-04-多倫多-散步"


def test_canvas_follows_the_first_clip_and_caps_the_long_side():
    assert canvas([clip(width=2160, height=3840)]) == (2160, 3840)
    assert canvas([clip(width=7680, height=4320)]) == (3840, 2160)


def test_fps_snaps_to_a_standard_rate():
    assert target_fps([clip(fps=29.97)]) == 30
    assert target_fps([clip(fps=59.6)]) == 60


def test_bitrate_follows_the_short_side_so_portrait_and_landscape_match():
    assert video_bitrate(1080, 1920) == video_bitrate(1920, 1080) == "12M"
    assert video_bitrate(3840, 2160) == "45M"
    assert video_bitrate(640, 360) == "5M"


def test_untagged_recordings_in_a_phone_screen_shape_are_screen_recordings():
    assert classify([clip(camera=False, width=1179, height=2556)], 0.9) == "screen"


def test_untagged_16_by_9_video_is_camera_footage_as_wechat_strips_tags():
    assert classify([clip(camera=False, width=720, height=1280)], 0.1) == "nature"


def test_imported_files_are_named_after_their_local_recording_time():
    assert imported_name("wechat", "2026-12-03T23:31:30-05:00") == "wechat-233130"


def test_mostly_spoken_camera_footage_is_a_talk():
    assert classify([clip()], 0.6) == "talk"


def test_quiet_camera_footage_is_nature():
    assert classify([clip()], 0.1) == "nature"


def test_narrated_screen_recordings_are_trimmed():
    plan = make_plan("demo", [clip(camera=False, width=1179, height=2556)], 0.8)
    assert (plan.kind, plan.trim) == ("screen", True)


def test_speech_coverage_ignores_empty_segments():
    assert speech_coverage([(0, 10, "hello"), (10, 20, " ")], 40) == 0.25


def test_silences_are_cut_but_padded():
    assert keep_segments([(4.0, 8.0)], 12.0) == [(0.0, 4.25), (7.75, 12.0)]


def test_leading_and_trailing_silence_is_removed_completely():
    assert keep_segments([(0.0, 2.0), (10.0, 12.0)], 12.0) == [(1.75, 10.25)]


def test_pauses_shorter_than_the_padding_are_kept():
    assert keep_segments([(5.0, 5.4)], 10.0) == [(0.0, 10.0)]


def test_a_mostly_silent_clip_is_not_trimmed_away():
    assert keep_segments([(0.5, 9.8)], 10.0) == [(0.0, 10.0)]


def test_silencedetect_log_is_parsed():
    log = "[silencedetect] silence_start: -0.01\n[silencedetect] silence_end: 2.5 | silence_duration: 2.5\n[silencedetect] silence_start: 7\n[silencedetect] silence_end: 9.25"
    assert parse_silences(log) == [(0.0, 2.5), (7.0, 9.25)]


def test_hdr_clips_are_tone_mapped_on_the_gpu():
    graph = video_graph(clip(hdr=True), plan_for([clip()]))
    assert "scale_vt=color_matrix=bt709" in graph and graph.index("hwupload") < graph.index("hwdownload")


def test_clips_of_the_canvas_shape_are_only_scaled():
    assert video_graph(clip(), plan_for([clip()])) == "[0:v]scale=1920:1080,setsar=1,fps=30,format=yuv420p[vbase]"


def test_clips_of_another_shape_sit_whole_on_a_blurred_fill():
    graph = video_graph(clip(), plan_for([clip()], width=1080, height=1920))
    assert "boxblur" in graph and "scale=1080:1920:force_original_aspect_ratio=decrease[fg]" in graph and graph.endswith("[vbase]")


def test_an_untrimmed_clip_passes_straight_through():
    graph = clip_graph(clip(), plan_for([clip()]), [(0.0, 60.0, 1.0)])
    assert "concat" not in graph and graph.endswith("[abase]anull[a]")


def test_trimmed_segments_are_concatenated_in_order():
    graph = clip_graph(clip(), plan_for([clip()], trim=True), [(0.0, 4.0, 1.0), (8.0, 60.0, 1.0)])
    assert "trim=start=8.0:end=60.0" in graph and "concat=n=2:v=1:a=1[v][a]" in graph and "afftdn" in graph


def test_a_clip_without_audio_gets_silence_so_clips_can_be_joined():
    graph = clip_graph(clip(has_audio=False, duration=5.0), plan_for([clip()]), [(0.0, 5.0, 1.0)])
    assert graph.split(";")[1].startswith("anullsrc=r=48000:cl=stereo,atrim=duration=5.0")


def test_transcript_lines_carry_timestamps():
    assert transcript_lines([(65.2, 70, " Hi "), (3700, 3701, "x"), (80, 81, "  ")]) == ["[01:05] Hi", "[1:01:40] x"]


def samples(values_per_second: list[float]) -> list[tuple[float, float]]:
    return [(second + step / 10, value) for second, value in enumerate(values_per_second) for step in range(10)]


def test_motion_log_is_parsed():
    log = "frame:0 pts:20 pts_time:0.0333\nlavfi.signalstats.YMAX=12\nframe:1 pts:40 pts_time:0.0667\nlavfi.signalstats.YMAX=3.5\n"
    assert parse_motion(log) == [(0.0333, 12.0), (0.0667, 3.5)]


def test_quiet_stretches_of_three_seconds_or_more_are_still():
    assert still_spans(samples([10, 3, 3, 3, 10, 10, 3, 3, 10])) == [(1.0, 4.0)]


def test_a_brief_movement_does_not_split_a_still_stretch():
    assert still_spans(samples([10, 3, 3, 10, 3, 3, 10, 10])) == [(1.0, 6.0)]


def test_a_video_ending_still_closes_its_span():
    assert still_spans(samples([10, 10, 2, 2, 2])) == [(2.0, 5.0)]


def test_still_stretches_are_sped_up_keeping_half_a_second_at_each_edge():
    assert paced_segments([(2.0, 12.0)], 20.0) == [(0.0, 2.5, 1.0), (2.5, 11.5, 4.0), (11.5, 20.0, 1.0)]


def test_pacing_shortens_the_video():
    assert output_length(paced_segments([(2.0, 12.0)], 20.0)) == 2.5 + 9 / 4 + 8.5


def test_a_motionless_video_without_stills_is_left_alone():
    assert paced_segments([], 10.0) == [(0.0, 10.0, 1.0)]


def test_atempo_is_chained_because_one_step_tops_out_at_double():
    assert atempo_chain(4.0) == ["atempo=2.0", "atempo=2"]
    assert atempo_chain(1.0) == []


def test_sped_up_segments_keep_a_constant_frame_rate_and_tempo_audio():
    graph = clip_graph(clip(), plan_for([clip()]), [(0.0, 2.5, 1.0), (2.5, 11.5, 4.0), (11.5, 60.0, 1.0)])
    assert "setpts=(PTS-STARTPTS)/4,fps=30" in graph and "atempo=2.0,atempo=2[at1]" in graph


def test_text_never_leaves_the_frame():
    assert text_top(0.0, 100, 1000, None) == 0


def test_render_without_music_scales_the_recording_after_normalising_it():
    graph = render_graph([], None, 30.0, False, 0.1)
    assert graph.endswith("[0:a]loudnorm=I=-14:TP=-1.5:LRA=11,volume=0.1[a]")


def test_texts_fade_in_and_out_over_their_time():
    graph = render_graph([{"text": "hi", "start": 1.0, "end": 3.0}], None, 30.0, False, 1.0)
    assert "fade=t=in:st=1.0:d=0.2:alpha=1" in graph and "enable='between(t,1.0,3.0)'" in graph


def test_music_ducks_under_speech():
    graph = render_graph([], {"track": "happy/a.mp3"}, 30.0, True, 1.0)
    assert "sidechaincompress" in graph and "loudnorm=I=-30" in graph


def test_music_under_nature_is_louder_and_not_ducked():
    graph = render_graph([], {"track": "calm/a.mp3", "start": 12}, 30.0, False, 0.6)
    assert "sidechaincompress" not in graph and "loudnorm=I=-20" in graph and "atrim=start=12" in graph


def test_nature_keeps_ambient_sound_quieter_under_music_by_default():
    assert original_volume({"music": {"track": "calm/a.mp3"}}, "nature") == 0.6


def test_a_draft_without_music_keeps_the_recording_at_full_loudness():
    edit = draft_edit(plan_for([clip()], kind="nature"))
    assert "originalVolume" not in edit
    assert original_volume(edit, "nature") == 1.0


def test_an_explicit_original_volume_wins_over_the_kind_default():
    assert original_volume({"music": None, "originalVolume": 0.1}, "nature") == 0.1


def test_original_volume_above_one_without_music_is_rejected_because_it_clips():
    with pytest.raises(InvalidEdit, match="clip"):
        validate_edit({"music": None, "originalVolume": 1.5}, 30.0, False)


def test_original_volume_above_one_with_music_is_a_mix_ratio_and_allowed():
    validate_edit({"music": {"track": "calm/a.mp3"}, "originalVolume": 1.5}, 30.0, True)


def test_negative_original_volume_is_rejected():
    with pytest.raises(InvalidEdit, match="0 or more"):
        validate_edit({"music": None, "originalVolume": -0.5}, 30.0, False)


def test_text_outside_the_video_is_refused():
    try:
        validate_edit({"texts": [{"text": "hi", "start": 5, "end": 40}]}, 30.0, False)
    except InvalidEdit as error:
        assert "outside" in str(error)
    else:
        raise AssertionError("expected InvalidEdit")


def test_missing_music_is_refused():
    try:
        validate_edit({"music": {"track": "x.mp3"}, "texts": []}, 30.0, False)
    except InvalidEdit as error:
        assert "x.mp3" in str(error)
    else:
        raise AssertionError("expected InvalidEdit")


def test_attribution_is_appended_once():
    assert with_attribution("A squirrel.", "Music: Song by Artist") == "A squirrel.\n\nMusic: Song by Artist"
    assert with_attribution("A squirrel.\n\nMusic: Song by Artist", "Music: Song by Artist") == "A squirrel.\n\nMusic: Song by Artist"


def test_emoji_in_on_screen_text_is_refused():
    try:
        validate_edit({"texts": [{"text": "hi 🐿", "start": 0, "end": 2}]}, 30.0, False)
    except InvalidEdit as error:
        assert "emoji" in str(error)
    else:
        raise AssertionError("expected InvalidEdit")


def test_chinese_and_punctuation_are_not_emoji():
    validate_edit({"texts": [{"text": "慢慢來… OK!", "start": 0, "end": 2}]}, 30.0, False)


def test_camera_footage_is_stabilized_and_screen_recordings_are_not():
    assert make_plan("walk", [clip()], 0.0).stabilize
    assert not make_plan("screen", [clip(width=1179, height=2556, camera=False)], 0.0).stabilize


def test_plans_written_before_stabilization_get_the_default_for_their_kind():
    old = make_plan("walk", [clip()], 0.0).as_json()
    del old["stabilize"]
    assert Plan.from_json(old).stabilize
    assert not Plan.from_json(old | {"kind": "screen"}).stabilize


def test_stabilization_runs_before_scaling_so_the_whole_frame_is_used():
    graph = video_graph(clip(), plan_for([clip()]), shake="/w/shake_0.trf")
    assert graph.startswith("[0:v]vidstabtransform=input='/w/shake_0.trf'")
    assert graph.index("vidstabtransform") < graph.index("scale=1920")


def test_a_quote_in_the_work_folder_survives_both_levels_of_ffmpeg_filter_escaping():
    assert filter_path("/v/Wen's:x\\y.trf") == "'/v/Wen\\'\\''s\\:x\\\\y.trf'"


def test_a_plain_path_is_only_quoted():
    assert filter_path("/w/shake_0.trf") == "'/w/shake_0.trf'"


def test_shake_files_are_named_for_the_detect_settings_so_changing_them_measures_again():
    assert shake_name(0) != shake_name(1)
    assert shake_name(0).startswith("shake_0_") and shake_name(0).endswith(".trf")


def test_stabilization_only_takes_out_small_shake_so_pans_are_kept_without_a_big_zoom():
    graph = video_graph(clip(), plan_for([clip()]), shake="/w/shake_0.trf")
    assert ":optzoom=0:zoom=8:maxshift=64:crop=keep" in graph


def test_without_videotoolbox_hdr_is_tone_mapped_in_software():
    graph = video_graph(clip(hdr=True), plan_for([clip()]), hardware=False)
    assert "tonemap=tonemap=mobius" in graph and "scale_vt" not in graph


def test_without_videotoolbox_clips_are_encoded_with_x264_capped_at_the_bitrate():
    args = video_codec(False, "12M")
    assert args[args.index("-c:v") + 1] == "libx264"
    assert args[args.index("-maxrate") + 1] == "12M"


def test_quiet_stretches_are_20db_under_the_peak_for_a_second_or_more():
    times = [index * 0.5 for index in range(10)]
    levels = [0, 0, -30, -30, -30, 0, -30, 0, 0, 0]
    assert quiet_spans(times, levels) == [(1.0, 2.5)]


def test_music_summary_rounds_beats_and_groups_energy_by_section():
    summary = music_summary(120.04, [0.501, 1.003], [0.0, 2.5, 5.0], [-10.0, -20.0, -4.0])
    assert summary["tempo"] == 120.0
    assert summary["beats"] == [0.5, 1.0]
    assert summary["energy"] == [(0.0, -11.0), (5.0, 0.0)]


def listened(**overrides) -> dict:
    values = dict(summary="s", moods=["calm"], genre="ambient", instruments=["piano"], vocals="none", energy="low",
                  sections=[{"start": 30, "end": 60, "sound": "b"}, {"start": 0, "end": 30, "sound": "a"}],
                  ending="fade", suits=["snow"], avoid_for=[])
    return values | overrides


def test_a_description_is_kept_with_its_sections_in_time_order_and_the_model_that_heard_it():
    import json
    heard = parse_listening(json.dumps(listened()), "gemini-x", 90.0)
    assert [section["sound"] for section in heard["sections"]] == ["a", "b"]
    assert heard["model"] == "gemini-x"


def test_a_description_missing_fields_is_refused():
    import json
    import pytest
    with pytest.raises(InvalidListening, match="ending"):
        parse_listening(json.dumps({field: value for field, value in listened().items() if field != "ending"}), "m", 90.0)


def test_sections_the_model_placed_past_the_end_of_the_track_are_clipped_or_dropped():
    import json
    sections = [{"start": 0, "end": 50, "sound": "a"}, {"start": 50, "end": 150, "sound": "b"}, {"start": 150, "end": 137, "sound": "c"}]
    heard = parse_listening(json.dumps(listened(sections=sections)), "m", 137.4)
    assert [(section["sound"], section["end"]) for section in heard["sections"]] == [("a", 50), ("b", 137.4)]


def test_text_without_an_outlet_band_sits_at_its_anchor():
    assert text_top("bottom", 100, 1080, None) == int(0.85 * 1080 - 50)


def test_text_stays_above_an_outlet_band():
    assert text_top("bottom", 100, 1280, 0.72) == int(0.72 * 1280 - 50)


def outlet(aspect: float, up_to: float) -> Profile:
    return Profile("test", "TEST_DIR", Path("/tmp/test"), aspect, up_to, (1080, 1440), lambda *args: {}, lambda *args: None)


def test_landscape_turns_vertical_at_the_outlet_aspect():
    assert shaped_canvas(1920, 1080, 60, True, outlet(4 / 3, 900)) == (1080, 1440)


def test_landscape_longer_than_the_outlet_allows_stays_landscape():
    assert shaped_canvas(1920, 1080, 901, True, outlet(4 / 3, 900)) == (1920, 1080)


def test_thumbnails_take_the_outlet_size():
    assert thumbnail_filter(1440, 1080, (1440, 1080)) == "scale=1440:1080"


def test_each_spoken_segment_becomes_a_caption_low_on_the_frame():
    texts = caption_texts([(0.5, 2.0, " 你好，RRSP 截止日 "), (2.0, 3.5, "第二句")], 10.0)
    assert [(text["text"], text["start"], text["end"], text["anchor"]) for text in texts] == [
        ("你好，RRSP 截止日", 0.5, 2.0, CAPTION_ANCHOR),
        ("第二句", 2.0, 3.5, CAPTION_ANCHOR),
    ]


def test_captions_skip_silence_and_stay_inside_the_video():
    texts = caption_texts([(0.0, 1.0, "  "), (9.0, 12.0, "last"), (11.0, 12.0, "after the end")], 10.0)
    assert [(text["text"], text["end"]) for text in texts] == [("last", 10.0)]


def test_captions_drop_emoji_the_font_cannot_draw():
    assert caption_texts([(0.0, 1.0, "好 😀")], 5.0)[0]["text"] == "好"


def test_burned_captions_are_overlaid_like_on_screen_texts():
    graph = render_graph(caption_texts([(0.5, 2.0, "一"), (2.0, 3.5, "二")], 10.0), None, 10.0, True, 1.0)
    assert "[1:v]" in graph and "[2:v]" in graph and "between(t,2.0,3.5)" in graph


def unmoved(time):
    return time


def test_beat_grid_shifts_by_the_music_start_and_continues_past_the_track():
    assert beat_grid([1.0, 1.5, 2.0], 120, 1.0, 2.0) == [0.0, 0.5, 1.0, 1.5, 2.0, 2.5]


def test_a_cut_between_clips_moves_to_the_nearest_beat_by_shortening_the_clip():
    fitted = fit_to_beats([[(0.0, 4.3, 1.0)], [(0.0, 3.0, 1.0)]], [4.3, 3.0], [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0], talk=False, fps=30)
    assert fitted[0] == [(0.0, 4.0, 1.0)]
    assert fitted[1] == [(0.0, 3.0, 1.0)]


def test_a_clip_is_never_lengthened_past_its_footage():
    assert fit_to_beats([[(0.0, 3.9, 1.0)]], [3.9], [0.0, 4.0], talk=False, fps=30) == [[(0.0, 3.9, 1.0)]]


def test_a_talk_cut_reaches_into_the_removed_pause_rather_than_into_words():
    fitted = fit_to_beats([[(0.0, 1.8, 1.0), (3.0, 5.0, 1.0)]], [5.0], [0.0, 2.0, 4.0], talk=True, fps=30)
    assert fitted[0][0] == (0.0, 2.0, 1.0)


def test_a_talk_cut_shortens_by_no_more_than_the_padding():
    assert fit_to_beats([[(0.0, 2.6, 1.0)]], [5.0], [0.0, 2.0, 4.0], talk=True, fps=30) == [[(0.0, 2.6, 1.0)]]
    assert fit_to_beats([[(0.0, 2.2, 1.0)]], [5.0], [0.0, 2.0, 4.0], talk=True, fps=30) == [[(0.0, 2.0, 1.0)]]


def test_a_talk_that_runs_to_the_end_of_its_recording_keeps_its_last_words():
    assert fit_to_beats([[(0.0, 2.2, 1.0)]], [2.2], [0.0, 2.0, 4.0], talk=True, fps=30) == [[(0.0, 2.2, 1.0)]]


def test_a_base_assembled_by_hand_does_not_match_the_plan():
    assert matches_timeline([[(0.0, 4.0, 1.0), (4.0, 12.0, 4.0)]], 6.02, 30)
    assert not matches_timeline([[(0.0, 90.0, 1.0)]], 58.0, 30)


def test_a_speed_ramp_moves_to_the_beat_without_losing_footage():
    fitted = fit_to_beats([[(0.0, 2.2, 1.0), (2.2, 10.2, 4.0), (10.2, 12.0, 1.0)]], [12.0], [0.0, 2.0, 4.0, 6.0], talk=False, fps=30)
    assert fitted == [[(0.0, 2.0, 1.0), (2.0, 10.0, 4.0), (10.0, 12.0, 1.0)]]


def test_without_beats_the_cut_is_left_alone():
    clips = [[(0.0, 4.3, 1.0)]]
    assert fit_to_beats(clips, [4.3], [], talk=False, fps=30) is clips


def test_text_times_follow_the_footage_onto_the_new_cut():
    before = [[(0.0, 4.3, 1.0)], [(0.0, 3.0, 1.0)]]
    after = [[(0.0, 4.0, 1.0)], [(0.0, 3.0, 1.0)]]
    assert remap(5.3, before, after, 30) == 5.0
    assert remap(4.2, before, after, 30) == 4.0


def test_on_screen_text_snaps_to_a_beat_within_a_third_of_a_second():
    text = retimed_text({"text": "x", "start": 1.2, "end": 2.6}, unmoved, [1.0, 2.0, 3.0], 5.0)
    assert (text["start"], text["end"]) == (1.0, 2.6)


def test_captions_are_moved_with_the_footage_but_not_snapped():
    text = retimed_text({"text": "x", "start": 1.2, "end": 2.6}, unmoved, [], 5.0)
    assert (text["start"], text["end"]) == (1.2, 2.6)


def test_a_tempo_outside_a_musical_range_is_refused():
    with pytest.raises(InvalidEdit):
        validate_edit({"texts": [], "tempo": {"bpm": 500}}, 10, False)
    with pytest.raises(InvalidEdit):
        validate_edit({"texts": [], "tempo": {"bpm": 96, "first": -1}}, 10, False)
    validate_edit({"texts": [], "tempo": {"bpm": 96, "first": 0.2}}, 10, False)


def test_a_track_without_a_detectable_beat_gives_no_grid():
    assert beat_grid([], 0.0, 0.0, 10.0) == []


def test_a_short_caption_keeps_its_length():
    assert retimed_text({"text": "x", "start": 1.0, "end": 1.2}, unmoved, [], 5.0)["end"] == 1.2


def test_a_looped_track_restarts_its_own_beats():
    assert beat_grid([0.4, 1.0, 1.6], 100, 0.0, 4.0, track_length=2.2) == [0.4, 1.0, 1.6, 2.6, 3.2, 3.8]


def test_a_looped_track_counts_from_where_the_music_starts():
    assert beat_grid([0.4, 1.0, 1.6], 100, 1.0, 2.0, track_length=2.2) == [0.0, 0.6, 1.6, 2.2]


def test_a_rounded_end_still_counts_as_speech_to_the_end_of_the_recording():
    clips = [[(0.0, 12.2, 1.0)]]
    assert fit_to_beats(clips, [12.2004], [0.0, 12.0], talk=True, fps=30) == clips


def test_a_speed_change_is_not_dragged_to_a_late_first_beat():
    clips = [[(0.0, 2.2, 1.0), (2.2, 22.2, 4.0), (22.2, 30.0, 1.0)]]
    assert fit_to_beats(clips, [30.0], [5.0, 5.6], talk=False, fps=30)[0][0] == (0.0, 2.2, 1.0)


def test_a_sped_up_stretch_reaches_at_most_a_second_into_the_action():
    fitted = fit_to_beats([[(0.0, 8.0, 4.0), (8.0, 20.0, 1.0)]], [20.0], [2.9], talk=False, fps=30)
    assert fitted[0][0] == (0.0, 8.0, 4.0)


def test_a_remark_at_the_end_of_a_walk_is_kept():
    clips = [[(0.0, 4.9, 1.0)]]
    kept = footage_to_keep(clips, [], [(4.1, 4.9, "look")], 30)
    assert fit_to_beats(clips, [4.9], [0.0, 4.0], False, 30, kept)[0][0][1] == pytest.approx(4.9, abs=0.002)


def test_speech_across_a_cut_keeps_the_end_of_the_first_clip():
    kept = footage_to_keep([[(0.0, 4.0, 1.0)], [(0.0, 3.0, 1.0)]], [], [(3.5, 5.0, "and then")], 30)
    assert kept == pytest.approx([4.0, 1.0], abs=0.002)


def test_a_punchline_at_the_end_keeps_its_footage_and_its_length():
    clips = [[(0.0, 10.3, 1.0)]]
    punchline = {"text": "x", "start": 9.8, "end": 10.3}
    beats = [float(beat) for beat in range(12)]
    kept = footage_to_keep(clips, [punchline], [], 30)
    assert fit_to_beats(clips, [10.3], beats, False, 30, kept) == clips
    placed = retimed_text(punchline, unmoved, beats, 10.3)
    assert (placed["start"], placed["end"]) == (9.8, 10.3)


def test_a_text_around_one_beat_keeps_its_length():
    placed = retimed_text({"text": "x", "start": 4.7, "end": 5.3}, unmoved, [4.0, 5.0, 6.0], 20.0)
    assert (placed["start"], placed["end"]) == (5.0, 5.6)


def test_a_caption_whose_footage_was_cut_away_is_dropped():
    before, after = [[(0.0, 5.0, 1.0)], [(0.0, 3.0, 1.0)]], [[(0.0, 4.0, 1.0)], [(0.0, 3.0, 1.0)]]

    def move(time):
        return remap(time, before, after, 30)

    assert retimed_text({"text": "x", "start": 4.2, "end": 4.8}, move, [], 7.0) is None
    assert retimed_segments([(4.2, 4.8, "gone"), (5.5, 6.5, "kept")], move, 7.0) == [(4.5, 5.5, "kept")]


def test_a_segment_lasts_whole_frames():
    assert rendered_length((0.01, 1.01, 1.0), 30) == pytest.approx(1.0)
    assert rendered_length((0.0, 1.02, 1.0), 30) == pytest.approx(31 / 30)
    assert rendered_length((4.18, 6.15, 1.0), 30) == pytest.approx(2.0)
    assert rendered_length((0.0, 4.0, 4.0), 30) == 1.0


def test_a_cut_made_of_many_rounded_segments_still_matches_its_plan():
    segments = [(round(index * 2.0, 3), round(index * 2.0 + 1.017, 3), 1.0) for index in range(200)]
    real = 200 * 31 / 30
    assert matches_timeline([segments], real, 30)


def test_srt_lines_are_numbered_and_timed_to_the_millisecond():
    assert srt_text([(0.5, 2.0, " one "), (2.0, 2.5, " "), (3661.25, 3662.0, "two")]) == (
        "1\n00:00:00,500 --> 00:00:02,000\none\n\n2\n01:01:01,250 --> 01:01:02,000\ntwo\n"
    )


def test_new_plans_crossfade_between_clips_and_older_plans_keep_their_hard_cuts():
    assert make_plan("walk", [clip()], 0.0).transition == 0.5
    older = make_plan("walk", [clip()], 0.0).as_json()
    del older["transition"]
    assert Plan.from_json(older).transition == 0.0


def test_a_crossfade_lasts_whole_frames_and_skips_a_clip_too_short_to_hold_it():
    assert transitions([4.0, 3.0, 1.2, 5.0], 0.5, 24) == [pytest.approx(12 / 24), 0.0, 0.0]
    assert transitions([4.0, 3.0], 0.0, 30) == [0.0]


def test_a_crossfade_starts_the_next_clip_before_the_last_one_ends():
    assert clip_spans([[(0.0, 4.0, 1.0)], [(0.0, 3.0, 1.0)]], 30, [0.5]) == [(0.0, 4.0), (3.5, 6.5)]


def test_text_times_follow_the_footage_across_a_crossfade():
    before = [[(0.0, 4.0, 1.0)], [(0.0, 3.0, 1.0)]]
    after = [[(0.0, 3.5, 1.0)], [(0.0, 3.0, 1.0)]]
    assert remap(5.0, before, after, 30, [0.5]) == 4.5
    assert matches_timeline(before, 6.5, 30, [0.5])


def test_beats_are_counted_from_where_the_crossfade_starts_the_next_clip():
    fitted = fit_to_beats([[(0.0, 4.3, 1.0)], [(0.0, 3.0, 1.0)]], [4.3, 3.0], [float(beat) for beat in range(9)], False, 30, overlaps=[0.5])
    assert fitted == [[(0.0, 4.0, 1.0)], [(0.0, 2.5, 1.0)]]


def test_clips_dissolve_into_each_other_in_yuv420p_and_a_cut_without_room_is_joined_hard():
    assert join_graph([4.0, 3.0, 5.0], [0.5, 0.0]) == (
        "[0:v][1:v]xfade=transition=fade:duration=0.5:offset=3.5,format=yuv420p[v1];"
        "[0:a][1:a]acrossfade=d=0.5:c1=qsin:c2=qsin[a1];"
        "[v1][a1][2:v][2:a]concat=n=2:v=1:a=1[v][a]"
    )
