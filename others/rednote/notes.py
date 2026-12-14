import json
import logging
import shutil
import subprocess
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image

from limits import LIMITS
from media.frame import fill_frame
from media.stages import read_json, write_json
from media.textcard import block_height, missing_glyphs, text_card
from outlet import NOTE_FILE, SLIDE
from rules import NoteRefused, Problem, approval_digest, beijing_label, content_problems, language_problems, image_count_problems, length_problems, toronto_label, toronto_time, window_problems

logger = logging.getLogger("rednote.notes")

CREATOR = Path(__file__).resolve().parent / "creator.mjs"
CREATOR_FAILURES = {
    3: "the Chrome profile is not signed in to 小红书; sign in in the window that opened, then rerun",
    5: "the creator site did not show an element the driver needs; see the creator-missing.png screenshot in the note folder",
    6: "the note was submitted but is not in 笔记管理; check the creator site by hand before publishing again",
}

STAGES = ("ready", "scheduled")
SLIDES = "slides"
CARD_BACKGROUND = (24, 62, 72)
CARD_TEXT = {"anchor": "center", "size": 0.075}
PHOTO_TEXT = {"anchor": "top", "size": 0.06}
SAFE_HEIGHT = 0.8


class NoteFailed(RuntimeError):
    pass


def note_dir(root: Path, slug: str) -> Path:
    for stage in STAGES:
        folder = root / stage / slug
        if (folder / NOTE_FILE).exists():
            return folder
    raise NoteFailed(f"no {NOTE_FILE} for {slug} in {', '.join(str(root / stage) for stage in STAGES)}")


def read_note(folder: Path) -> dict:
    return read_json(folder / NOTE_FILE)


def write_note(folder: Path, note: dict) -> None:
    write_json(folder / NOTE_FILE, note)


def slide_texts(note: dict) -> list[str]:
    return [slide.get("text", "") for slide in note.get("slides", [])]


def media_files(folder: Path, note: dict) -> list[Path]:
    if note.get("kind") == "video":
        return [path for path in (folder / "video.mp4", folder / "thumbnail.jpg") if path.exists()]
    return sorted((folder / SLIDES).glob("*.png"))


def slide_problems(note: dict) -> list[Problem]:
    problems = image_count_problems(len(note.get("slides", [])))
    for index, slide in enumerate(note.get("slides", []), start=1):
        text = slide.get("text", "")
        if not text and not slide.get("photo"):
            problems.append(Problem(f"slide {index}", "has neither a photo nor text"))
        missing = missing_glyphs(text)
        if missing:
            problems.append(Problem(f"slide {index}", f"the font cannot draw {' '.join(missing)}"))
        style = CARD_TEXT if not slide.get("photo") else PHOTO_TEXT
        if text and not missing and block_height(style | slide | {"text": text}, *SLIDE) > SLIDE[1] * SAFE_HEIGHT:
            problems.append(Problem(f"slide {index}", "has more text than fits on one slide; split it"))
    return problems


def photo_path(folder: Path, photo: str) -> Path:
    path = Path(photo).expanduser()
    return path if path.is_absolute() else folder / path


def slide_image(folder: Path, slide: dict, card: Path) -> Image.Image:
    photo = slide.get("photo")
    if photo:
        path = photo_path(folder, photo)
        if not path.exists():
            raise NoteFailed(f"photo {path} does not exist")
        image = fill_frame(path, SLIDE)
        style = PHOTO_TEXT
    else:
        image = Image.new("RGB", SLIDE, CARD_BACKGROUND)
        style = CARD_TEXT
    text = slide.get("text", "")
    if not text:
        return image
    text_card(style | slide | {"text": text}, *SLIDE, None, card)
    with Image.open(card) as overlay:
        return Image.alpha_composite(image.convert("RGBA"), overlay.convert("RGBA")).convert("RGB")


def compose(root: Path, slug: str) -> list[Path]:
    folder = note_dir(root, slug)
    note = read_note(folder)
    if note.get("kind") != "images":
        raise NoteFailed(f"{slug} is a {note.get('kind')} note; compose builds image notes")
    problems = slide_problems(note)
    if problems:
        raise NoteFailed("; ".join(f"{problem.where} {problem.message}" for problem in problems))
    slides = folder / SLIDES
    shutil.rmtree(slides, ignore_errors=True)
    slides.mkdir()
    card = folder / ".card.png"
    written = []
    for index, slide in enumerate(note["slides"], start=1):
        out = slides / f"{index:02d}.png"
        slide_image(folder, slide, card).save(out, optimize=True)
        written.append(out)
    card.unlink(missing_ok=True)
    logger.info("%d slide(s) in %s", len(written), slides)
    return written


def note_problems(folder: Path, note: dict) -> list[Problem]:
    problems = length_problems(note) + content_problems(note, slide_texts(note)) + language_problems(note, slide_texts(note))
    if note.get("kind") == "images":
        problems += slide_problems(note)
        if not media_files(folder, note):
            problems.append(Problem("slides", "not composed yet; run compose"))
    if note.get("kind") == "video":
        if not (folder / "video.mp4").exists():
            problems.append(Problem("video", "not rendered yet; run process"))
        if note.get("duration", 0) > LIMITS.video_seconds:
            problems.append(Problem("video", f"{note['duration']:.0f}s long; the limit is {LIMITS.video_seconds}s"))
        transcript = folder / "transcript.txt"
        if transcript.exists():
            problems += content_problems({}, [transcript.read_text(encoding="utf-8")])
    return problems


def check(root: Path, slug: str) -> list[Problem]:
    folder = note_dir(root, slug)
    return note_problems(folder, read_note(folder))


def is_approved(folder: Path, note: dict) -> bool:
    approval = note.get("approval") or {}
    return approval.get("digest") == approval_digest(note, media_files(folder, note))


def approve(root: Path, slug: str) -> str:
    folder = note_dir(root, slug)
    note = read_note(folder)
    problems = note_problems(folder, note)
    if problems:
        raise NoteFailed("fix these first: " + "; ".join(f"{problem.where} {problem.message}" for problem in problems))
    digest = approval_digest(note, media_files(folder, note))
    note["approval"] = {"digest": digest, "at": datetime.now(timezone.utc).isoformat()}
    write_note(folder, note)
    return digest


def summary(folder: Path, note: dict) -> list[str]:
    media = media_files(folder, note)
    return [
        f"title: {note.get('title', '')}",
        f"topics: {', '.join(note.get('topics', [])) or '-'}",
        f"body: {len(note.get('body', ''))} characters",
        f"media: {', '.join(str(path.relative_to(folder)) for path in media) or 'none yet'}",
        f"approved: {'yes' if is_approved(folder, note) else 'no'}",
        f"time: {note.get('at') or '-'} Toronto",
    ]


def queue(root: Path) -> list[str]:
    lines = []
    for stage in STAGES:
        for folder in sorted((root / stage).iterdir()) if (root / stage).exists() else []:
            if not (folder / NOTE_FILE).exists():
                continue
            note = read_note(folder)
            state = "approved" if is_approved(folder, note) else "needs approval"
            if stage == "scheduled":
                state = f"scheduled {note.get('at')} Toronto"
            lines.append(f"{stage:<9} {folder.name}  [{note.get('kind')}] {note.get('title', '')}  ({state})")
    return lines


def schedulable(root: Path, slug: str, at: str | None, now: datetime) -> tuple[Path, dict, datetime | None]:
    folder = note_dir(root, slug)
    if folder.parent.name == "scheduled":
        raise NoteFailed(f"{slug} is already on the creator site, for {read_note(folder).get('at')} Toronto time")
    note = read_note(folder)
    moment = toronto_time(at) if at else None
    problems = (window_problems(moment, now) if moment else []) + note_problems(folder, note)
    if problems:
        raise NoteRefused("; ".join(f"{problem.where} {problem.message}" for problem in problems))
    if not is_approved(folder, note):
        raise NoteRefused(f"{slug} is not approved, or changed after approval; show it to the owner and run approve")
    return folder, note, moment


def mark_scheduled(root: Path, folder: Path, note: dict, moment: datetime | None, now: datetime) -> Path:
    note["at"] = toronto_label(moment or now)
    note["scheduledAt" if moment else "publishedAt"] = now.astimezone(timezone.utc).isoformat()
    write_note(folder, note)
    destination = root / "scheduled" / folder.name
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(folder), str(destination))
    return destination


def creator_job(folder: Path, note: dict, moment: datetime | None, dry_run: bool) -> dict:
    files = media_files(folder, note)
    video = note.get("kind") == "video"
    return {
        "kind": "video" if video else "images",
        "files": [str(files[0])] if video else [str(path) for path in files],
        "cover": str(folder / "thumbnail.jpg") if video and (folder / "thumbnail.jpg").exists() else None,
        "title": note["title"],
        "body": note.get("body", "").rstrip(),
        "topics": [topic.lstrip("#") for topic in note.get("topics", [])],
        "beijing": beijing_label(moment) if moment else None,
        "folder": str(folder),
        "dryRun": dry_run,
    }


def drive_creator(job: dict) -> int:
    return subprocess.run(["node", str(CREATOR), "-"], input=json.dumps(job, ensure_ascii=False), text=True).returncode


def schedule(root: Path, slug: str, at: str | None, now: datetime, dry_run: bool = False, driver: Callable[[dict], int] = drive_creator) -> Path | None:
    folder, note, moment = schedulable(root, slug, at, now)
    code = driver(creator_job(folder, note, moment, dry_run))
    if code:
        raise NoteFailed(CREATOR_FAILURES.get(code, f"the browser driver failed with exit code {code}") + f"; {slug} stays in ready")
    if dry_run:
        return None
    return mark_scheduled(root, folder, note, moment, now)
