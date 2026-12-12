import logging
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from googleapiclient.errors import HttpError

from media.pipeline import with_attribution
from media.stages import DONE, folders, inbox_items, music_file, read_json, write_json
from youtube import YouTube

logger = logging.getLogger("ytb.studio")

PHONE_DIR = Path.home() / "Library" / "Mobile Documents" / "com~apple~CloudDocs" / "YouTube"
AUDIOLIB = Path(__file__).resolve().parent / "audiolib.mjs"
UPLOADED = "uploaded"


class NotPublishable(RuntimeError):
    pass


def sync_music(youtube: YouTube, root: Path) -> int:
    channel = youtube.channel()["id"]
    library = folders(root)["music"]
    return subprocess.run(["node", str(AUDIOLIB), "--channel", channel, "--music", str(library)]).returncode


def send_to_phone(root: Path, slug: str) -> Path:
    video = folders(root)["ready"] / slug / "video.mp4"
    if not video.exists():
        raise NotPublishable(f"{slug} has no rendered video; run process first")
    PHONE_DIR.mkdir(parents=True, exist_ok=True)
    copy = PHONE_DIR / f"{slug}.mp4"
    if copy.exists() and copy.stat().st_mtime >= video.stat().st_mtime and copy.stat().st_size == video.stat().st_size:
        logger.info("this render is already in iCloud Drive: %s", copy)
        return copy
    shutil.copy2(video, copy)
    logger.info("copied to iCloud Drive/YouTube/%s; on the iPhone: Files > YouTube > share > Save Video", copy.name)
    return copy


def ready_dir(root: Path, target: str) -> Path:
    candidate = Path(target).expanduser()
    if candidate.is_dir():
        return candidate
    return folders(root)["ready"] / target


def publish_summary(ready: Path, meta: dict) -> list[str]:
    extras = [name for name in ("thumbnail.jpg", "captions.srt") if (ready / name).exists()]
    return [
        f"title: {meta['title']}",
        f"privacy: {meta['privacyStatus']}" + (f", publishes at {meta['publishAt']}" if meta.get("publishAt") else ""),
        f"tags: {', '.join(meta['tags']) or '-'}  category: {meta['categoryId']}  playlists: {', '.join(meta['playlists']) or '-'}",
        f"with: {', '.join(extras) or 'video only'}  notify subscribers: {meta['notifySubscribers']}",
        f"description: {len(meta['description'])} characters",
    ]


def move_sources(sources: list[str], inbox: Path) -> None:
    moved = set()
    for source in map(Path, sources):
        try:
            top = inbox / source.relative_to(inbox).parts[0]
        except ValueError:
            continue
        if top in moved or not top.exists():
            continue
        destination = inbox / DONE / top.name
        destination.parent.mkdir(exist_ok=True)
        shutil.move(str(top), str(destination))
        moved.add(top)


def prepared_meta(root: Path, ready: Path) -> tuple[Path, dict]:
    meta_file = ready / "meta.json"
    if not meta_file.exists():
        raise NotPublishable(f"no meta.json in {ready}; run process first")
    meta = read_json(meta_file)
    if meta.get("videoId"):
        raise NotPublishable(f"already on YouTube as {meta['videoId']}")
    edit = read_json(ready / "edit.json") if (ready / "edit.json").exists() else {}
    music = music_file(root, edit)
    if music is not None and music.with_suffix(".txt").exists():
        meta["description"] = with_attribution(meta["description"], music.with_suffix(".txt").read_text(encoding="utf-8"))
    for line in publish_summary(ready, meta):
        logger.info(line)
    return meta_file, meta


def finish(youtube: YouTube, root: Path, ready: Path, meta_file: Path, meta: dict, video_id: str) -> None:
    meta |= {"videoId": video_id, "uploadedAt": datetime.now(timezone.utc).isoformat()}
    write_json(meta_file, meta)
    attach_extras(youtube, ready, meta, video_id)
    actual = youtube.video(video_id)["status"]["privacyStatus"]
    if actual != meta["privacyStatus"]:
        logger.warning("YouTube set privacy to %s, not %s: the API project has not passed YouTube's audit", actual, meta["privacyStatus"])
    destination = root / UPLOADED / ready.name
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(ready), str(destination))
    move_sources(meta.get("sources", []), folders(root)["inbox"])
    logger.info("https://youtu.be/%s  moved to %s", video_id, destination)


def publish(youtube: YouTube, root: Path, target: str, confirmed: bool) -> str | None:
    ready = ready_dir(root, target)
    meta_file, meta = prepared_meta(root, ready)
    if not confirmed:
        logger.info("dry run; add --yes to upload")
        return None
    snippet = {key: meta[key] for key in ("title", "description", "tags", "categoryId")}
    status = {key: meta[key] for key in ("privacyStatus", "publishAt", "selfDeclaredMadeForKids") if meta.get(key) is not None}
    video_id = youtube.upload(ready / "video.mp4", snippet, status, meta["notifySubscribers"])
    logger.info("uploaded https://youtu.be/%s", video_id)
    finish(youtube, root, ready, meta_file, meta, video_id)
    return video_id


def adopt(youtube: YouTube, root: Path, target: str, video_id: str | None, confirmed: bool) -> str | None:
    ready = ready_dir(root, target)
    meta_file, meta = prepared_meta(root, ready)
    video = youtube.video(video_id) if video_id else youtube.my_videos(1)[0]
    logger.info("applies to %s, uploaded %s: %s", video["id"], video["snippet"]["publishedAt"], video["snippet"]["title"])
    if not confirmed:
        logger.info("dry run; add --yes to apply")
        return None
    changes = {key: meta[key] for key in ("title", "description", "tags", "categoryId", "privacyStatus", "selfDeclaredMadeForKids")}
    if meta.get("publishAt"):
        changes["publishAt"] = meta["publishAt"]
    youtube.update(video["id"], changes)
    logger.info("listing applied to https://youtu.be/%s", video["id"])
    finish(youtube, root, ready, meta_file, meta, video["id"])
    return video["id"]


def attach_extras(youtube: YouTube, ready: Path, meta: dict, video_id: str) -> None:
    steps = []
    if (ready / "thumbnail.jpg").exists() and not meta.get("short"):
        steps.append(("thumbnail", lambda: youtube.set_thumbnail(video_id, ready / "thumbnail.jpg")))
    if (ready / "captions.srt").exists() and meta.get("captionLanguage"):
        steps.append(("captions", lambda: youtube.insert_captions(video_id, ready / "captions.srt", meta["captionLanguage"])))
    for playlist_id in meta.get("playlists", []):
        steps.append((f"playlist {playlist_id}", lambda playlist_id=playlist_id: youtube.add_to_playlist(playlist_id, video_id)))
    for label, step in steps:
        try:
            step()
            logger.info("%s added", label)
        except HttpError as error:
            logger.warning("%s failed: YouTube API %s %s; the video is uploaded, add it in Studio", label, error.status_code, error.reason)


def queue(root: Path) -> None:
    paths = folders(root) | {UPLOADED: root / UPLOADED}
    for name, sources in inbox_items(paths["inbox"]):
        logger.info("inbox     %s (%d clip(s))", name, len(sources))
    for stage in ("ready", "uploaded"):
        for entry in sorted(paths[stage].iterdir()) if paths[stage].exists() else []:
            meta_file = entry / "meta.json"
            if not meta_file.exists():
                continue
            meta = read_json(meta_file)
            video = f"  https://youtu.be/{meta['videoId']}" if meta.get("videoId") else ""
            logger.info("%-9s %s  %s%s", stage, entry.name, meta["title"], video)
