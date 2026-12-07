from datetime import datetime, timezone

SNIPPET_FIELDS = ("title", "description", "tags", "categoryId", "defaultLanguage", "defaultAudioLanguage")
STATUS_FIELDS = ("privacyStatus", "publishAt", "selfDeclaredMadeForKids", "embeddable", "license", "publicStatsViewable")
EDITABLE_FIELDS = ("title", "description", "tags", "categoryId", "privacyStatus", "publishAt", "selfDeclaredMadeForKids")
PRIVACY = ("public", "unlisted", "private")
DEFAULT_PRIVACY = "public"
TITLE_MAX = 100
DESCRIPTION_MAX_BYTES = 5000
TAGS_MAX_CHARS = 500
DEFAULT_CATEGORY = "22"


class InvalidListing(ValueError):
    pass


def parse_publish_at(text: str) -> str:
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        moment = moment.astimezone()
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def edited_tags(tags: list[str], add: list[str], remove: list[str]) -> list[str]:
    removed = {tag.casefold() for tag in remove}
    kept = [tag for tag in tags if tag.casefold() not in removed]
    present = {tag.casefold() for tag in kept}
    for tag in add:
        if tag.casefold() in present:
            continue
        kept.append(tag)
        present.add(tag.casefold())
    return kept


def tags_length(tags: list[str]) -> int:
    quoted = sum(len(tag) + 2 if " " in tag else len(tag) for tag in tags)
    return quoted + max(len(tags) - 1, 0)


def validate_snippet(snippet: dict) -> None:
    title = snippet.get("title", "")
    if not title.strip():
        raise InvalidListing("title is empty")
    if len(title) > TITLE_MAX:
        raise InvalidListing(f"title is {len(title)} characters, the limit is {TITLE_MAX}")
    for field in ("title", "description"):
        if any(mark in snippet.get(field, "") for mark in "<>"):
            raise InvalidListing(f"{field} contains < or >, which YouTube rejects")
    description_bytes = len(snippet.get("description", "").encode("utf-8"))
    if description_bytes > DESCRIPTION_MAX_BYTES:
        raise InvalidListing(f"description is {description_bytes} bytes, the limit is {DESCRIPTION_MAX_BYTES}")
    length = tags_length(snippet.get("tags", []))
    if length > TAGS_MAX_CHARS:
        raise InvalidListing(f"tags total {length} characters, the limit is {TAGS_MAX_CHARS}")


def validate_status(status: dict) -> None:
    privacy = status.get("privacyStatus")
    if privacy and privacy not in PRIVACY:
        raise InvalidListing(f"privacy must be one of {', '.join(PRIVACY)}, not {privacy}")
    if status.get("publishAt") and privacy != "private":
        raise InvalidListing("a scheduled publish time needs privacy private; YouTube flips it to public at that time")


def split_changes(changes: dict) -> tuple[dict, dict]:
    snippet = {key: value for key, value in changes.items() if key in SNIPPET_FIELDS}
    status = {key: value for key, value in changes.items() if key in STATUS_FIELDS}
    unknown = set(changes) - set(snippet) - set(status)
    if unknown:
        raise InvalidListing(f"not an editable field: {', '.join(sorted(unknown))}")
    return snippet, status


def merged_snippet(current: dict, changes: dict) -> dict:
    snippet = {key: current[key] for key in SNIPPET_FIELDS if key in current}
    snippet.update(changes)
    snippet.setdefault("categoryId", DEFAULT_CATEGORY)
    validate_snippet(snippet)
    return snippet


def merged_status(current: dict, changes: dict) -> dict:
    status = {key: current[key] for key in STATUS_FIELDS if key in current}
    if changes.get("publishAt") and "privacyStatus" not in changes:
        changes = {**changes, "privacyStatus": "private"}
    if changes.get("privacyStatus") in ("public", "unlisted"):
        status.pop("publishAt", None)
    status.update(changes)
    if status.get("publishAt") is None:
        status.pop("publishAt", None)
    validate_status(status)
    return status


def new_video_body(snippet: dict, status: dict) -> dict:
    return {"snippet": merged_snippet({}, snippet), "status": merged_status({"privacyStatus": DEFAULT_PRIVACY}, status)}


def listing_row(video: dict) -> dict:
    snippet = video.get("snippet", {})
    status = video.get("status", {})
    return {
        "id": video["id"],
        "title": snippet.get("title", ""),
        "description": snippet.get("description", ""),
        "tags": snippet.get("tags", []),
        "categoryId": snippet.get("categoryId", ""),
        "privacyStatus": status.get("privacyStatus", ""),
        "publishAt": status.get("publishAt"),
        "selfDeclaredMadeForKids": status.get("selfDeclaredMadeForKids", status.get("madeForKids")),
    }


def listing_changes(current: dict, wanted: dict) -> dict:
    return {
        field: wanted[field]
        for field in EDITABLE_FIELDS
        if field in wanted and wanted[field] != current.get(field)
    }
