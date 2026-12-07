import pytest

from listing import (
    InvalidListing,
    edited_tags,
    listing_changes,
    listing_row,
    merged_snippet,
    merged_status,
    new_video_body,
    parse_publish_at,
    split_changes,
    tags_length,
)

CURRENT_SNIPPET = {
    "title": "Old title",
    "description": "Old description",
    "tags": ["books", "reading"],
    "categoryId": "27",
    "channelId": "UC123",
    "thumbnails": {},
    "publishedAt": "2026-01-01T00:00:00Z",
}


def test_publish_at_with_offset_is_converted_to_utc():
    assert parse_publish_at("2026-12-24T18:00:00-05:00") == "2026-12-24T23:00:00Z"


def test_publish_at_rejects_garbage():
    with pytest.raises(ValueError):
        parse_publish_at("next tuesday")


def test_edited_tags_adds_without_duplicating_case_insensitively():
    assert edited_tags(["Books"], ["books", "kindle"], []) == ["Books", "kindle"]


def test_edited_tags_removes_case_insensitively():
    assert edited_tags(["Books", "reading"], [], ["BOOKS"]) == ["reading"]


def test_tags_with_spaces_count_their_quotes():
    assert tags_length(["a b", "c"]) == 5 + 1 + 1


def test_merged_snippet_keeps_unchanged_fields_and_drops_read_only_ones():
    snippet = merged_snippet(CURRENT_SNIPPET, {"title": "New title"})
    assert snippet == {"title": "New title", "description": "Old description", "tags": ["books", "reading"], "categoryId": "27"}


def test_merged_snippet_defaults_a_missing_category():
    assert merged_snippet({}, {"title": "T"})["categoryId"] == "22"


def test_merged_snippet_rejects_a_long_title():
    with pytest.raises(InvalidListing, match="limit is 100"):
        merged_snippet(CURRENT_SNIPPET, {"title": "x" * 101})


def test_merged_snippet_rejects_angle_brackets():
    with pytest.raises(InvalidListing, match="< or >"):
        merged_snippet(CURRENT_SNIPPET, {"description": "a <b> c"})


def test_merged_snippet_counts_description_in_bytes():
    with pytest.raises(InvalidListing, match="bytes"):
        merged_snippet(CURRENT_SNIPPET, {"description": "論" * 1700})


def test_merged_snippet_rejects_too_many_tag_characters():
    with pytest.raises(InvalidListing, match="tags total"):
        merged_snippet(CURRENT_SNIPPET, {"tags": ["x" * 50] * 10})


def test_scheduling_makes_the_video_private():
    status = merged_status({"privacyStatus": "unlisted", "uploadStatus": "processed"}, {"publishAt": "2026-12-24T23:00:00Z"})
    assert status == {"privacyStatus": "private", "publishAt": "2026-12-24T23:00:00Z"}


def test_scheduling_a_public_video_is_refused():
    with pytest.raises(InvalidListing, match="needs privacy private"):
        merged_status({}, {"publishAt": "2026-12-24T23:00:00Z", "privacyStatus": "public"})


def test_going_public_clears_the_schedule():
    status = merged_status({"privacyStatus": "private", "publishAt": "2026-12-24T23:00:00Z"}, {"privacyStatus": "public"})
    assert status == {"privacyStatus": "public"}


def test_clearing_the_schedule_keeps_the_video_private():
    status = merged_status({"privacyStatus": "private", "publishAt": "2026-12-24T23:00:00Z"}, {"publishAt": None})
    assert status == {"privacyStatus": "private"}


def test_new_video_is_public_by_default():
    assert new_video_body({"title": "T"}, {})["status"] == {"privacyStatus": "public"}


def test_scheduling_a_new_video_still_makes_it_private_until_then():
    assert new_video_body({"title": "T"}, {"publishAt": "2026-12-24T23:00:00Z"})["status"]["privacyStatus"] == "private"


def test_split_changes_refuses_unknown_fields():
    with pytest.raises(InvalidListing, match="viewCount"):
        split_changes({"title": "T", "viewCount": 5})


def test_split_changes_routes_fields_to_their_part():
    assert split_changes({"title": "T", "privacyStatus": "public"}) == ({"title": "T"}, {"privacyStatus": "public"})


def test_listing_changes_only_reports_edited_fields():
    current = listing_row({"id": "v1", "snippet": CURRENT_SNIPPET, "status": {"privacyStatus": "private"}})
    wanted = current | {"title": "New", "id": "v1", "statistics": {}}
    assert listing_changes(current, wanted) == {"title": "New"}


def test_listing_row_reads_missing_tags_as_empty():
    assert listing_row({"id": "v1", "snippet": {"title": "T"}, "status": {}})["tags"] == []
