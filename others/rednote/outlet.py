from pathlib import Path

from limits import LIMITS
from media.pipeline import Plan
from media.profile import Profile

SLIDE = (1080, 1440)
UI_BAND = 0.82
NOTE_FILE = "note.json"


def draft_note(plan: Plan, duration: float, language: str | None, sources: list[str]) -> dict:
    return {
        "kind": "video",
        "title": plan.name[:LIMITS.title],
        "body": "",
        "topics": [],
        "at": None,
        "language": language,
        "duration": round(duration, 1),
        "sources": sources,
        "approval": None,
    }


def below_the_feed_buttons(width: int, height: int, duration: float) -> float:
    return UI_BAND


REDNOTE = Profile(
    name="rednote",
    root_variable="REDNOTE_DIR",
    default_root=Path.home() / "Movies" / "Rednote",
    vertical_aspect=SLIDE[1] / SLIDE[0],
    vertical_up_to=LIMITS.video_seconds,
    thumbnail_size=SLIDE,
    meta=draft_note,
    bottom_limit=below_the_feed_buttons,
    burn_captions=True,
    meta_file=NOTE_FILE,
)
