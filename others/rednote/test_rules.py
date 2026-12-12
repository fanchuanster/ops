from datetime import datetime
from pathlib import Path

import pytest

from rules import (
    BEIJING,
    LIMITS,
    TORONTO,
    NoteRefused,
    approval_digest,
    beijing_label,
    body_with_topics,
    content_problems,
    image_count_problems,
    language_problems,
    length_problems,
    title_length,
    toronto_time,
    window_problems,
)


def note(**overrides) -> dict:
    return {"title": "RRSP 截止日", "body": "今年的供款截止日是 2027-03-01。", "topics": ["加拿大报税"]} | overrides


def messages(problems) -> list[str]:
    return [f"{problem.where}: {problem.message}" for problem in problems]


def test_a_title_at_the_limit_passes():
    assert length_problems(note(title="字" * LIMITS.title)) == []


def test_a_title_one_over_the_limit_reports_length_and_limit():
    assert messages(length_problems(note(title="字" * (LIMITS.title + 1)))) == [f"title: the title counts {LIMITS.title + 1} on the site's counter; the limit is {LIMITS.title}"]


@pytest.mark.parametrize(
    ("title", "count"),
    [("RRSP deadline 2027 tax", 11), ("abc", 2), ("税a", 2), ("税ab", 2), ("😀", 2)],
)
def test_title_length_matches_the_counts_read_off_the_creator_site(title, count):
    assert title_length(title) == count


def test_ascii_counts_half_so_forty_letters_fit_and_forty_one_do_not():
    assert length_problems(note(title="a" * 40)) == []
    assert [problem.where for problem in length_problems(note(title="a" * 41))] == ["title"]


def test_a_half_left_over_rounds_up_past_the_limit():
    assert length_problems(note(title="字" * 19 + "ab")) == []
    assert [problem.where for problem in length_problems(note(title="字" * 19 + "abc"))] == ["title"]


def test_an_emoji_in_the_body_counts_two():
    topics = ["报税"]
    body = "字" * (LIMITS.body - len(body_with_topics("", topics)) - 2)
    assert length_problems(note(body=body + "😀", topics=topics)) == []
    assert [problem.where for problem in length_problems(note(body=body + "字😀", topics=topics))] == ["body"]


def test_an_empty_title_is_refused():
    assert messages(length_problems(note(title="  "))) == ["title: the title is empty"]


def test_topics_count_towards_the_body_limit():
    topics = ["报税"]
    body = "字" * (LIMITS.body - len(body_with_topics("", topics)))
    assert length_problems(note(body=body, topics=topics)) == []
    assert [problem.where for problem in length_problems(note(body=body + "字", topics=topics))] == ["body"]


def test_topics_at_and_over_their_limit():
    assert length_problems(note(topics=["t"] * LIMITS.topics)) == []
    assert [problem.where for problem in length_problems(note(topics=["t"] * (LIMITS.topics + 1)))] == ["topics"]


def test_image_count_at_and_over_the_limit():
    assert image_count_problems(LIMITS.images) == []
    assert messages(image_count_problems(LIMITS.images + 1)) == [f"slides: {LIMITS.images + 1} slides; the limit is {LIMITS.images}"]
    assert image_count_problems(0)


def test_website_in_body_is_quoted():
    assert messages(content_problems(note(body="详情见 sinokay.com"), [])) == ["body: contains a website: 'sinokay.com'"]


def test_wechat_id_on_a_slide_names_the_slide():
    assert messages(content_problems(note(), ["封面", "微信: abc123"])) == ["slide 2: contains a WeChat ID: '微信: abc123'"]


def test_refund_promise_in_title_is_quoted():
    assert messages(content_problems(note(title="教你最大化退税"), [])) == ["title: promises a refund: '最大化退税'"]


@pytest.mark.parametrize("text", [
    "https://tax.sinokay.com/start",
    "www.example.ca",
    "sinokay . com",
    "sinokay点com",
    "写信到 hello@example.ca",
    "电话 (519) 555-0199",
    "电话 519-555-0199",
    "手机 13812345678",
    "+86 13812345678",
    "加vx：wen_tax2027",
    "wechat id wentax88",
    "薇信 taxhelp01",
])
def test_each_kind_of_contact_is_caught(text):
    assert content_problems(note(body=text), [])


@pytest.mark.parametrize("phrase", ["最大化退税", "保证退款", "保证退税", "多退钱", "退税最多", "退最多"])
def test_each_refund_promise_is_caught(phrase):
    assert content_problems(note(body=f"我们{phrase}"), [])


@pytest.mark.parametrize("text", [
    "RRSP",
    "2027-03-01",
    "T1135 海外资产申报",
    "收入 $120,000 的家庭",
    "表格 T2125 和 GST/HST",
    "2026 2027 两年",
    "微软和苹果",
    "私信我了解更多",
    "退税要多久到账？",
])
def test_ordinary_tax_text_passes(text):
    assert content_problems(note(body=text), []) == []


def test_winter_evening_in_toronto_is_next_morning_in_beijing():
    assert beijing_label(toronto_time("2027-01-15 20:00")) == "2027-01-16 09:00"


def test_summer_evening_in_toronto_is_next_morning_in_beijing():
    assert beijing_label(toronto_time("2027-04-20 20:00")) == "2027-04-21 08:00"


def test_a_time_the_clocks_skip_is_refused():
    with pytest.raises(NoteRefused, match="does not exist"):
        toronto_time("2027-03-14 02:30")


def test_a_time_the_clocks_repeat_is_refused_with_both_beijing_times():
    with pytest.raises(NoteRefused, match="2027-11-07 13:30.*2027-11-07 14:30"):
        toronto_time("2027-11-07 01:30")


def test_the_date_rolls_over_across_midnight_in_beijing():
    assert beijing_label(toronto_time("2027-12-31 11:30")) == "2028-01-01 00:30"


def test_a_malformed_time_is_refused():
    with pytest.raises(NoteRefused, match="not a time"):
        toronto_time("next friday")


NOW = datetime(2027, 1, 10, 12, 0, tzinfo=TORONTO)


def test_a_time_inside_the_window_passes():
    assert window_problems(toronto_time("2027-01-15 20:00"), NOW) == []


def test_too_soon_is_refused_with_the_earliest_toronto_time():
    assert messages(window_problems(toronto_time("2027-01-10 12:30"), NOW)) == ["time: too soon; the earliest is 2027-01-10 13:00 Toronto time"]


def test_too_far_ahead_is_refused_with_the_latest_toronto_time():
    assert messages(window_problems(toronto_time("2027-01-25 12:01"), NOW)) == ["time: too far ahead; the latest is 2027-01-24 12:00 Toronto time"]


def test_the_window_works_from_a_beijing_clock_too():
    assert window_problems(toronto_time("2027-01-15 20:00"), NOW.astimezone(BEIJING)) == []


def slides(folder: Path) -> list[Path]:
    paths = []
    for index in range(2):
        path = folder / f"{index + 1:02d}.png"
        path.write_bytes(f"slide {index}".encode())
        paths.append(path)
    return paths


def test_an_unchanged_note_keeps_its_approval(tmp_path):
    media = slides(tmp_path)
    assert approval_digest(note(), media) == approval_digest(note(), media)


def test_a_changed_slide_withdraws_approval(tmp_path):
    media = slides(tmp_path)
    before = approval_digest(note(), media)
    media[1].write_bytes(b"re-rendered")
    assert approval_digest(note(), media) != before


@pytest.mark.parametrize("change", [{"title": "新标题"}, {"body": "新正文"}, {"topics": ["新话题"]}])
def test_changed_text_withdraws_approval(tmp_path, change):
    media = slides(tmp_path)
    assert approval_digest(note() | change, media) != approval_digest(note(), media)


def test_a_new_time_keeps_approval(tmp_path):
    media = slides(tmp_path)
    assert approval_digest(note(at="2027-01-15 20:00"), media) == approval_digest(note(at="2027-01-16 20:00"), media)


def test_a_chinese_note_with_english_terms_passes():
    assert language_problems(note(title="RRSP 截止日：2027年3月1日"), ["额度在哪查？\nCRA My Account\n或去年的 NOA"]) == []


def test_an_english_title_is_refused():
    assert [problem.where for problem in language_problems(note(title="RRSP deadline is March 1"), [])] == ["title"]


def test_an_english_slide_is_refused():
    assert [problem.where for problem in language_problems(note(), ["Check your RRSP room first"])] == ["slide 1"]


def test_an_english_body_is_refused_even_with_one_chinese_word():
    assert [problem.where for problem in language_problems(note(body="Contribute before March 1 to lower your 2026 tax 税"), [])] == ["body"]


def test_an_empty_body_is_left_to_the_other_checks():
    assert language_problems(note(body=""), []) == []


def test_a_video_recorded_in_english_is_refused():
    assert messages(language_problems(note(kind="video", language="en"), [])) == ["video: the recording is in 'en'; every 小红书 note is Chinese"]


def test_a_video_in_mandarin_or_cantonese_passes():
    assert language_problems(note(kind="video", language="zh"), []) == []
    assert language_problems(note(kind="video", language="yue"), []) == []
