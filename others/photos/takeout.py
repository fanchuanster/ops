import json
import re
from dataclasses import dataclass
from pathlib import Path

MEDIA_EXTENSIONS = {".heic", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".mp4", ".mov", ".m4v"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v"}
SIDECAR_COPY = re.compile(r"^(?P<base>.*?)(?:\.[a-z-]*)?\((?P<n>\d+)\)\.json$", re.IGNORECASE)


@dataclass(frozen=True)
class Sidecar:
    taken: int | None
    latitude: float | None
    longitude: float | None
    favorited: bool


def is_media(path: Path) -> bool:
    return path.suffix.lower() in MEDIA_EXTENSIONS


def is_video(path: Path) -> bool:
    return path.suffix.lower() in VIDEO_EXTENSIONS


def media_name_for_sidecar(sidecar_name: str, title: str) -> str:
    copy = SIDECAR_COPY.match(sidecar_name)
    if not copy:
        return title
    stem, dot, extension = title.rpartition(".")
    if not dot:
        return f"{title}({copy['n']})"
    return f"{stem}({copy['n']}).{extension}"


def parse_sidecar(document: dict) -> Sidecar:
    taken = document.get("photoTakenTime", {}).get("timestamp")
    geo = document.get("geoDataExif") or document.get("geoData") or {}
    latitude, longitude = geo.get("latitude"), geo.get("longitude")
    has_location = bool(latitude or longitude)
    return Sidecar(
        taken=int(taken) if taken else None,
        latitude=latitude if has_location else None,
        longitude=longitude if has_location else None,
        favorited=bool(document.get("favorited")),
    )


def sidecars_in(directory: Path) -> dict[str, Sidecar]:
    found: dict[str, Sidecar] = {}
    for path in directory.glob("*.json"):
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        title = document.get("title")
        if not title:
            continue
        found[media_name_for_sidecar(path.name, title)] = parse_sidecar(document)
    return found


def live_photo_partner(path: Path, names_in_directory: set[str]) -> str | None:
    if not is_video(path):
        return None
    for extension in (".HEIC", ".heic", ".JPG", ".jpg", ".JPEG", ".jpeg"):
        candidate = path.stem + extension
        if candidate in names_in_directory:
            return candidate
    return None
