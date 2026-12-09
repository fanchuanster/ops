import json
import logging
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from googleapiclient.errors import HttpError

import gemini
import media
from textcard import text_card
from pipeline import (
    listen_prompt,
    LISTEN_SCHEMA,
    parse_listening,
    ENERGY_SECTION_SECONDS,
    THUMB_CANDIDATES,
    VIDEO_SUFFIXES,
    Plan,
    clip_graph,
    draft_edit,
    draft_meta,
    is_short,
    original_volume,
    output_length,
    paced_segments,
    reshaped,
    render_graph,
    still_spans,
    validate_edit,
    with_attribution,
    imported_name,
    keep_segments,
    make_plan,
    speech_coverage,
    shake_name,
    stabilized_by_default,
    music_summary,
    thumbnail_times,
    transcript_lines,
)
from youtube import YouTube

logger = logging.getLogger("ytb.studio")

KINDS = ("talk", "nature", "screen")
DEFAULT_THUMBNAIL = 3
DONE = "done"
PHONE_DIR = Path.home() / "Library" / "Mobile Documents" / "com~apple~CloudDocs" / "YouTube"
MUSIC_SUFFIXES = (".mp3", ".m4a", ".wav", ".aac", ".flac", ".ogg")
AUDIOLIB = Path(__file__).resolve().parent / "audiolib.mjs"


class NotPublishable(RuntimeError):
    pass


def folders(root: Path) -> dict[str, Path]:
    return {name: root / name for name in ("inbox", "work", "ready", "uploaded", "music")}


def is_video(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() in VIDEO_SUFFIXES and not path.name.startswith(".")


def inbox_items(inbox: Path) -> list[tuple[str, list[Path]]]:
    items = []
    for entry in sorted(inbox.iterdir()) if inbox.exists() else []:
        if entry.name.startswith(".") or entry.name == DONE:
            continue
        if entry.is_dir():
            clips = sorted(path for path in entry.iterdir() if is_video(path))
            if clips:
                items.append((entry.name, clips))
            continue
        if is_video(entry):
            items.append((entry.stem, [entry]))
    return items


def import_recordings(root: Path, source: Path, pattern: str, prefix: str) -> list[Path]:
    inbox = folders(root)["inbox"]
    inbox.mkdir(parents=True, exist_ok=True)
    moved = []
    for path in sorted(source.glob(pattern)):
        if not is_video(path):
            continue
        name = imported_name(prefix, media.probe(path).created)
        destination = inbox / f"{name}{path.suffix.lower()}"
        counter = 1
        while destination.exists():
            counter += 1
            destination = inbox / f"{name}-{counter}{path.suffix.lower()}"
        shutil.move(str(path), str(destination))
        logger.info("%s -> %s", path.name, destination)
        moved.append(destination)
    if not moved:
        logger.info("no %s in %s", pattern, source)
    return moved


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def cached_transcript(source: Path, base: Path) -> tuple[list[tuple[float, float, str]], str | None]:
    cache = base.with_suffix(".segments.json")
    if cache.exists():
        data = read_json(cache)
        return [tuple(segment) for segment in data["segments"]], data["language"]
    segments, language = media.transcribe(source, base)
    write_json(cache, {"segments": segments, "language": language})
    return segments, language


def build_plan(name: str, sources: list[Path], work_root: Path, kind: str | None) -> tuple[Plan, Path]:
    clips = sorted((media.probe(path) for path in sources), key=lambda clip: clip.created)
    provisional = make_plan(name, clips, 0.0)
    work = work_root / provisional.slug
    work.mkdir(parents=True, exist_ok=True)
    plan_file = work / "plan.json"
    if plan_file.exists():
        plan = Plan.from_json(read_json(plan_file))
    else:
        spoken = []
        for index, clip in enumerate(clip for clip in clips if clip.has_audio):
            segments, _ = cached_transcript(Path(clip.path), work / f"speech_{index}")
            spoken += segments
        total = sum(clip.duration for clip in clips)
        plan = make_plan(name, clips, speech_coverage(spoken, total))
    if kind and kind != plan.kind:
        plan = Plan.from_json(plan.as_json() | {"kind": kind, "trim": kind == "talk", "stabilize": stabilized_by_default(kind)})
    length = sum(output_length(clip_segments(plan, index, work)) for index in range(len(plan.clips)))
    plan = reshaped(plan, length)
    write_json(plan_file, plan.as_json())
    logger.info("%s: %s, %d clip(s), %dx%d %dfps %s, trim %s, %.0fs", plan.slug, plan.kind, len(plan.clips), plan.width, plan.height, plan.fps, plan.bitrate, plan.trim, length)
    return plan, work


def cached(cache: Path, compute) -> list[tuple]:
    if not cache.exists():
        write_json(cache, compute())
    return [tuple(item) for item in read_json(cache)]


def clip_segments(plan: Plan, index: int, work: Path) -> list[tuple[float, float, float]]:
    clip = plan.clips[index]
    if plan.trim:
        silent = cached(work / f"silences_{index}.json", lambda: media.silences(Path(clip.path)))
        return [(start, end, 1.0) for start, end in keep_segments(silent, clip.duration)]
    if not plan.pace:
        return [(0.0, clip.duration, 1.0)]
    samples = cached(work / f"motion_{index}.json", lambda: media.motion(Path(clip.path)))
    return paced_segments(still_spans(samples), clip.duration)


def shake_file(plan: Plan, index: int, work: Path) -> Path | None:
    if not plan.stabilize:
        return None
    if not media.can_stabilize():
        logger.warning("this ffmpeg has no vidstab, so clip %d is not stabilized; run process through the ytb container", index + 1)
        return None
    shake = work / shake_name(index)
    if not shake.exists():
        logger.info("measuring shake in clip %d/%d", index + 1, len(plan.clips))
        media.detect_shake(plan.clips[index], shake)
    return shake


def encode_parts(plan: Plan, work: Path) -> tuple[list[Path], bool]:
    parts = []
    changed = False
    for index, clip in enumerate(plan.clips):
        segments = clip_segments(plan, index, work)
        shake = shake_file(plan, index, work)
        part = work / f"clip_{index}.mov"
        recipe = work / f"clip_{index}.graph"
        graph = clip_graph(clip, plan, segments, media.hardware_encoder(), str(shake) if shake else None)
        if not part.exists() or not recipe.exists() or recipe.read_text() != graph:
            logger.info("encoding clip %d/%d: %s (%.0fs becomes %.0fs)", index + 1, len(plan.clips), Path(clip.path).name, clip.duration, output_length(segments))
            media.encode_clip(clip, graph, plan.bitrate, part)
            recipe.write_text(graph)
            changed = True
        parts.append(part)
    return parts, changed


def make_captions(video: Path, ready: Path, work: Path) -> str | None:
    segments, language = cached_transcript(video, work / "captions")
    lines = transcript_lines(segments)
    if not lines:
        (ready / "captions.srt").unlink(missing_ok=True)
        (ready / "transcript.txt").unlink(missing_ok=True)
        return None
    shutil.copyfile(work / "captions.srt", ready / "captions.srt")
    (ready / "transcript.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return language


def make_thumbnails(video: Path, plan: Plan, ready: Path) -> None:
    candidates = ready / "candidates"
    candidates.mkdir(exist_ok=True)
    length = media.duration(video)
    for index, at in enumerate(thumbnail_times(length), start=1):
        out = candidates / f"{index}.jpg"
        if not out.exists():
            media.thumbnail(video, at, plan.width, plan.height, out)
    chosen = ready / "thumbnail.jpg"
    if not chosen.exists():
        shutil.copyfile(candidates / f"{min(DEFAULT_THUMBNAIL, THUMB_CANDIDATES)}.jpg", chosen)


def music_tracks(root: Path) -> list[Path]:
    library = folders(root)["music"]
    if not library.exists():
        return []
    return sorted(path for path in library.rglob("*") if path.suffix.lower() in MUSIC_SUFFIXES and not path.name.startswith("."))


def list_music(root: Path) -> None:
    library = folders(root)["music"]
    tracks = music_tracks(root)
    if not tracks:
        logger.info("no tracks in %s; download from the YouTube Audio Library into %s/<mood>/", library, library)
        return
    for track in tracks:
        attribution = " (needs attribution)" if track.with_suffix(".txt").exists() else ""
        logger.info("%-60s %5.0fs%s", str(track.relative_to(library)), media.duration(track), attribution)


def music_beats(root: Path, track: str) -> dict:
    path = music_path(root, track)
    cache = path.with_name(f"{path.name}.beats.json")
    if cache.exists() and cache.stat().st_mtime >= path.stat().st_mtime:
        return read_json(cache)
    summary = music_summary(*media.music_analysis(path))
    write_json(cache, summary)
    return summary


def show_beats(root: Path, track: str) -> None:
    summary = music_beats(root, track)
    beats = summary["beats"]
    logger.info("%s: %.0f bpm, %d beats, first at %.2fs", track, summary["tempo"], len(beats), beats[0] if beats else 0.0)
    logger.info("bars (every 4th beat): %s", " ".join(f"{beat:g}" for beat in beats[::4]))
    logger.info("quiet (20 dB under the peak, 1s or longer): %s", ", ".join(f"{start:g}-{end:g}s" for start, end in summary["quiet"]) or "none")
    logger.info("energy by %gs section, dB under the peak: %s", ENERGY_SECTION_SECONDS, " ".join(f"{start:g}s:{level:g}" for start, level in summary["energy"]))


def music_path(root: Path, track: str) -> Path:
    path = folders(root)["music"] / track
    if not path.exists():
        raise NotPublishable(f"{track} is not in {folders(root)['music']}; see ytb music")
    return path


def listening(path: Path, again: bool) -> dict:
    cache = path.with_name(f"{path.name}.listen.json")
    if cache.exists() and not again:
        return read_json(cache)
    logger.info("sending %s to %s to be described", path.name, gemini.model())
    length = media.duration(path)
    text = gemini.describe_audio(media.compact_audio(path), "audio/mp3", listen_prompt(length), LISTEN_SCHEMA)
    heard = parse_listening(text, gemini.model(), length)
    write_json(cache, heard)
    return heard


def show_listening(name: str, heard: dict) -> None:
    logger.info("%s", name)
    logger.info("  %s", heard["summary"])
    logger.info("  %s energy; %s; moods: %s", heard["energy"], heard["genre"], ", ".join(heard["moods"]))
    logger.info("  instruments: %s; vocals: %s", ", ".join(heard["instruments"]), heard["vocals"])
    for section in heard["sections"]:
        logger.info("  %6.1f-%6.1fs  %s", section["start"], section["end"], section["sound"])
    logger.info("  ending: %s", heard["ending"])
    logger.info("  suits: %s", "; ".join(heard["suits"]))
    logger.info("  avoid for: %s", "; ".join(heard["avoid_for"]) or "-")


def listen(root: Path, tracks: list[str], every: bool, again: bool) -> None:
    library = folders(root)["music"]
    paths = music_tracks(root) if every else [music_path(root, track) for track in tracks]
    if not paths:
        raise NotPublishable("name a track, as ytb music lists it, or pass --all")
    for path in paths:
        show_listening(str(path.relative_to(library)), listening(path, again))


def sync_music(youtube: YouTube, root: Path) -> int:
    channel = youtube.channel()["id"]
    library = folders(root)["music"]
    return subprocess.run(["node", str(AUDIOLIB), "--channel", channel, "--music", str(library)]).returncode


def music_file(root: Path, edit: dict) -> Path | None:
    if not edit.get("music"):
        return None
    return folders(root)["music"] / edit["music"]["track"]


def render_item(root: Path, plan: Plan, work: Path, ready: Path) -> None:
    edit_file = ready / "edit.json"
    if not edit_file.exists():
        write_json(edit_file, draft_edit(plan))
    edit = read_json(edit_file)
    base = work / "base.mov"
    length = media.duration(base)
    music = music_file(root, edit)
    validate_edit(edit, length, music is not None and music.exists())
    short = is_short(plan.width, plan.height, length)
    cards = []
    for index, text in enumerate(edit.get("texts", []), start=1):
        card = work / f"text_{index}.png"
        text_card(text, plan.width, plan.height, short, card)
        cards.append(card)
    graph = render_graph(edit.get("texts", []), edit.get("music"), length, plan.trim, original_volume(edit, plan.kind))
    logger.info("rendering %d text(s)%s", len(cards), f" with {edit['music']['track']}" if music else "")
    media.render(base, cards, music, graph, plan.bitrate, ready / "video.mp4")
    shutil.rmtree(ready / "candidates", ignore_errors=True)
    (ready / "thumbnail.jpg").unlink(missing_ok=True)
    make_thumbnails(ready / "video.mp4", plan, ready)


def render(root: Path, slug: str) -> None:
    work = folders(root)["work"] / slug
    ready = folders(root)["ready"] / slug
    if not (work / "plan.json").exists() or not (work / "base.mov").exists():
        raise NotPublishable(f"{slug} has not been processed; run process first")
    render_item(root, Plan.from_json(read_json(work / "plan.json")), work, ready)
    logger.info("rendered %s", ready / "video.mp4")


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


def process_item(name: str, sources: list[Path], root: Path, kind: str | None) -> Path:
    paths = folders(root)
    plan, work = build_plan(name, sources, paths["work"], kind)
    ready = paths["ready"] / plan.slug
    ready.mkdir(parents=True, exist_ok=True)
    video = ready / "video.mp4"
    base = work / "base.mov"
    parts, changed = encode_parts(plan, work)
    if changed or not base.exists():
        logger.info("joining clips")
        media.join(parts, base)
        for stale in ("captions.segments.json", "captions.json", "captions.srt"):
            (work / stale).unlink(missing_ok=True)
    language = make_captions(base, ready, work)
    if changed or not video.exists():
        render_item(root, plan, work, ready)
    meta = ready / "meta.json"
    if not meta.exists():
        write_json(meta, draft_meta(plan, media.duration(video), language, [str(path) for path in sources]))
    logger.info("ready: %s", ready)
    return ready


def process(root: Path, names: list[str], kind: str | None) -> list[Path]:
    items = inbox_items(folders(root)["inbox"])
    if names:
        items = [item for item in items if item[0] in names]
    if not items:
        logger.info("nothing to process in %s", folders(root)["inbox"])
        return []
    return [process_item(name, sources, root, kind) for name, sources in items]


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
    destination = folders(root)["uploaded"] / ready.name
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
    paths = folders(root)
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
