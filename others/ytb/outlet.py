from pathlib import Path

from listing import DEFAULT_PRIVACY
from media.pipeline import Plan
from media.profile import Profile

SHORT_MAX_SECONDS = 180
SHORTS_BOTTOM_LIMIT = 0.72
THUMB_SIZE = (1280, 720)
CATEGORY_BY_KIND = {"talk": "22", "nature": "15", "screen": "28"}


def is_short(width: int, height: int, duration: float) -> bool:
    return height >= width and duration <= SHORT_MAX_SECONDS


def shorts_band(width: int, height: int, duration: float) -> float | None:
    return SHORTS_BOTTOM_LIMIT if is_short(width, height, duration) else None


def draft_meta(plan: Plan, duration: float, language: str | None, sources: list[str]) -> dict:
    short = is_short(plan.width, plan.height, duration)
    title = plan.name if not short else f"{plan.name} #Shorts"
    return {
        "title": title[:100],
        "description": "",
        "tags": [],
        "categoryId": CATEGORY_BY_KIND[plan.kind],
        "privacyStatus": DEFAULT_PRIVACY,
        "publishAt": None,
        "selfDeclaredMadeForKids": False,
        "playlists": [],
        "notifySubscribers": False,
        "captionLanguage": language,
        "kind": plan.kind,
        "short": short,
        "duration": round(duration, 1),
        "sources": sources,
        "videoId": None,
    }


YOUTUBE = Profile(
    name="youtube",
    root_variable="YTB_DIR",
    default_root=Path.home() / "Movies" / "Youtube",
    vertical_aspect=16 / 9,
    vertical_up_to=SHORT_MAX_SECONDS,
    thumbnail_size=THUMB_SIZE,
    meta=draft_meta,
    bottom_limit=shorts_band,
)
