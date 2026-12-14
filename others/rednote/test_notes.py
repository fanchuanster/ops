import json
from datetime import datetime
from pathlib import Path

import pytest
from PIL import Image

from limits import LIMITS
from notes import CARD_BACKGROUND, NoteFailed, approve, check, compose, is_approved, mark_scheduled, note_dir, read_note, schedulable, schedule
from outlet import NOTE_FILE, SLIDE
from rules import TORONTO, NoteRefused, beijing_label


def picture(folder: Path, name: str, size: tuple[int, int], colour: tuple[int, int, int]) -> str:
    Image.new("RGB", size, colour).save(folder / name)
    return name


def image_note(root: Path, slides: list[dict], **fields) -> Path:
    folder = root / "ready" / "rrsp"
    folder.mkdir(parents=True, exist_ok=True)
    note = {"kind": "images", "title": "RRSP 截止日", "body": "今年的供款截止日是 2027-03-01。", "topics": ["加拿大报税"], "slides": slides, "at": None, "approval": None}
    (folder / NOTE_FILE).write_text(json.dumps(note | fields, ensure_ascii=False))
    return folder


def mixed_slides(folder: Path) -> list[dict]:
    folder.mkdir(parents=True, exist_ok=True)
    return [
        {"text": "RRSP 截止日 2027-03-01"},
        {"photo": picture(folder, "desk.jpg", (4032, 3024), (200, 150, 90))},
        {"photo": picture(folder, "receipt.jpg", (3024, 4032), (90, 150, 200)), "text": "收据要留好"},
        {"photo": picture(folder, "screen.png", (1179, 2556), (240, 240, 240))},
    ]


def test_slides_from_mixed_sources_come_out_in_order_with_the_cover_first(tmp_path):
    folder = image_note(tmp_path, mixed_slides(tmp_path / "ready" / "rrsp"))
    written = compose(tmp_path, "rrsp")
    assert [path.name for path in written] == ["01.png", "02.png", "03.png", "04.png"]
    assert all(Image.open(path).size == SLIDE for path in written)
    cover = Image.open(written[0]).convert("RGB")
    assert cover.getpixel((5, 5)) == CARD_BACKGROUND
    assert any(cover.getpixel((x, y)) != CARD_BACKGROUND for x in range(0, SLIDE[0], 4) for y in range(640, 800, 4))
    assert folder / "slides" / "01.png" == written[0]


def test_too_many_images_fails_naming_the_limit_and_writes_nothing(tmp_path):
    folder = image_note(tmp_path, [{"text": f"第{index}页"} for index in range(LIMITS.images + 1)])
    with pytest.raises(NoteFailed, match=f"the limit is {LIMITS.images}"):
        compose(tmp_path, "rrsp")
    assert not (folder / "slides").exists()


def test_a_mixed_language_card_renders_every_glyph_inside_the_safe_area(tmp_path):
    image_note(tmp_path, [{"text": "RRSP 截止日 2027-03-01"}])
    assert [problem for problem in check(tmp_path, "rrsp") if problem.where.startswith("slide ")] == []
    card = Image.open(compose(tmp_path, "rrsp")[0]).convert("RGB")
    rows = [y for y in range(SLIDE[1]) if any(card.getpixel((x, y)) != CARD_BACKGROUND for x in range(0, SLIDE[0], 4))]
    assert rows and rows[0] > SLIDE[1] * 0.1 and rows[-1] < SLIDE[1] * 0.9


def test_a_slide_with_an_emoji_is_refused_before_composing(tmp_path):
    image_note(tmp_path, [{"text": "报税 😀"}])
    with pytest.raises(NoteFailed, match="cannot draw 😀"):
        compose(tmp_path, "rrsp")


def test_a_slide_with_too_much_text_is_refused(tmp_path):
    image_note(tmp_path, [{"text": "这是一段很长的说明文字。" * 40}])
    with pytest.raises(NoteFailed, match="more text than fits"):
        compose(tmp_path, "rrsp")


def test_a_clean_composed_note_passes_its_check(tmp_path):
    image_note(tmp_path, mixed_slides(tmp_path / "ready" / "rrsp"))
    compose(tmp_path, "rrsp")
    assert check(tmp_path, "rrsp") == []


def test_check_fails_on_the_website(tmp_path):
    image_note(tmp_path, [{"text": "封面"}], body="详情见 sinokay.com")
    compose(tmp_path, "rrsp")
    assert [problem.where for problem in check(tmp_path, "rrsp")] == ["body"]


def test_approval_is_withdrawn_when_a_slide_is_recomposed_differently(tmp_path):
    folder = image_note(tmp_path, [{"text": "封面"}])
    compose(tmp_path, "rrsp")
    approve(tmp_path, "rrsp")
    assert is_approved(folder, read_note(folder))
    note = read_note(folder) | {"slides": [{"text": "新封面"}]}
    (folder / NOTE_FILE).write_text(json.dumps(note, ensure_ascii=False))
    compose(tmp_path, "rrsp")
    assert not is_approved(folder, read_note(folder))


def test_a_note_with_problems_cannot_be_approved(tmp_path):
    image_note(tmp_path, [{"text": "封面"}], title="教你最大化退税")
    compose(tmp_path, "rrsp")
    with pytest.raises(NoteFailed, match="最大化退税"):
        approve(tmp_path, "rrsp")


def test_an_unknown_slug_is_reported(tmp_path):
    with pytest.raises(NoteFailed, match="no note.json for nothing"):
        note_dir(tmp_path, "nothing")


NOW = datetime(2027, 1, 10, 12, 0, tzinfo=TORONTO)


def approved_note(root: Path) -> Path:
    folder = image_note(root, [{"text": "封面"}])
    compose(root, "rrsp")
    approve(root, "rrsp")
    return folder


def test_an_unapproved_note_is_refused(tmp_path):
    image_note(tmp_path, [{"text": "封面"}])
    compose(tmp_path, "rrsp")
    with pytest.raises(NoteRefused, match="not approved"):
        schedulable(tmp_path, "rrsp", "2027-01-15 20:00", NOW)


def test_a_note_without_a_time_is_published_now(tmp_path):
    approved_note(tmp_path)
    _, _, moment = schedulable(tmp_path, "rrsp", None, NOW)
    assert moment is None


def test_a_time_outside_the_window_is_refused(tmp_path):
    approved_note(tmp_path)
    with pytest.raises(NoteRefused, match="too far ahead"):
        schedulable(tmp_path, "rrsp", "2027-03-01 20:00", NOW)


def test_an_approved_note_in_the_window_is_schedulable_and_moves_once_confirmed(tmp_path):
    approved_note(tmp_path)
    folder, note, moment = schedulable(tmp_path, "rrsp", "2027-01-15 20:00", NOW)
    assert beijing_label(moment) == "2027-01-16 09:00"
    destination = mark_scheduled(tmp_path, folder, note, moment, NOW)
    assert destination == tmp_path / "scheduled" / "rrsp"
    assert read_note(destination)["at"] == "2027-01-15 20:00"
    with pytest.raises(NoteFailed, match="already on the creator site"):
        schedulable(tmp_path, "rrsp", "2027-01-15 20:00", NOW)


def no_browser(job: dict) -> int:
    raise AssertionError("the browser must not be opened")


def recording_driver(code: int):
    jobs = []

    def driver(job: dict) -> int:
        jobs.append(job)
        return code

    return driver, jobs


def test_schedule_refuses_an_unapproved_note_without_opening_the_browser(tmp_path):
    image_note(tmp_path, [{"text": "封面"}])
    compose(tmp_path, "rrsp")
    with pytest.raises(NoteRefused, match="not approved"):
        schedule(tmp_path, "rrsp", "2027-01-15 20:00", NOW, driver=no_browser)


def test_publishing_now_refuses_an_unapproved_note_without_opening_the_browser(tmp_path):
    image_note(tmp_path, [{"text": "封面"}])
    compose(tmp_path, "rrsp")
    with pytest.raises(NoteRefused, match="not approved"):
        schedule(tmp_path, "rrsp", None, NOW, driver=no_browser)


def test_publishing_now_sends_no_beijing_time_and_records_the_publish_time(tmp_path):
    approved_note(tmp_path)
    driver, jobs = recording_driver(0)
    destination = schedule(tmp_path, "rrsp", None, NOW, driver=driver)
    assert jobs[0]["beijing"] is None
    note = read_note(destination)
    assert (note["at"], "scheduledAt" in note, "publishedAt" in note) == ("2027-01-10 12:00", False, True)


def test_schedule_refuses_a_time_outside_the_window_without_opening_the_browser(tmp_path):
    approved_note(tmp_path)
    with pytest.raises(NoteRefused, match="too far ahead"):
        schedule(tmp_path, "rrsp", "2027-03-01 20:00", NOW, driver=no_browser)


def test_the_driver_gets_beijing_time_the_slides_and_bare_topic_names(tmp_path):
    approved_note(tmp_path)
    driver, jobs = recording_driver(0)
    schedule(tmp_path, "rrsp", "2027-01-15 20:00", NOW, driver=driver)
    job = jobs[0]
    assert (job["kind"], job["beijing"], job["topics"], job["cover"], job["dryRun"]) == ("images", "2027-01-16 09:00", ["加拿大报税"], None, False)
    assert [Path(path).name for path in job["files"]] == ["01.png"]


def test_a_confirmed_note_moves_to_scheduled(tmp_path):
    approved_note(tmp_path)
    driver, _ = recording_driver(0)
    assert schedule(tmp_path, "rrsp", "2027-01-15 20:00", NOW, driver=driver) == tmp_path / "scheduled" / "rrsp"
    assert read_note(tmp_path / "scheduled" / "rrsp")["at"] == "2027-01-15 20:00"


def test_an_unconfirmed_note_stays_in_ready_and_is_not_retried(tmp_path):
    approved_note(tmp_path)
    driver, jobs = recording_driver(6)
    with pytest.raises(NoteFailed, match="check the creator site by hand"):
        schedule(tmp_path, "rrsp", "2027-01-15 20:00", NOW, driver=driver)
    assert len(jobs) == 1
    assert (tmp_path / "ready" / "rrsp" / NOTE_FILE).exists()
    assert not (tmp_path / "scheduled").exists()


def test_a_dry_run_fills_the_form_but_leaves_the_note_in_ready(tmp_path):
    approved_note(tmp_path)
    driver, jobs = recording_driver(0)
    assert schedule(tmp_path, "rrsp", "2027-01-15 20:00", NOW, dry_run=True, driver=driver) is None
    assert jobs[0]["dryRun"] is True
    assert (tmp_path / "ready" / "rrsp" / NOTE_FILE).exists()


def test_a_signed_out_browser_is_reported_as_such(tmp_path):
    approved_note(tmp_path)
    driver, _ = recording_driver(3)
    with pytest.raises(NoteFailed, match="not signed in"):
        schedule(tmp_path, "rrsp", "2027-01-15 20:00", NOW, driver=driver)
