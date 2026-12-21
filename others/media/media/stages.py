import json
import logging
import shutil
from pathlib import Path

from media import ffmpeg, gemini
from media.layers import (
    TEXT_DEFAULTS,
    Inputs,
    animated,
    frame_time,
    moves,
    placed,
    retimed_camera,
    retimed_keys,
    retimed_mask,
    validate_layers,
    values,
)
from media.scene import asset, build_scene, check_clip_lengths, file_identity
from media.textcard import text_card
from media.profile import Profile
from media.pipeline import (
    listen_prompt,
    LISTEN_SCHEMA,
    parse_listening,
    ENERGY_SECTION_SECONDS,
    THUMB_CANDIDATES,
    VIDEO_SUFFIXES,
    Plan,
    clip_graph,
    draft_edit,
    original_volume,
    output_length,
    paced_segments,
    reshaped,
    render_graph,
    still_spans,
    validate_edit,
    imported_name,
    keep_segments,
    make_plan,
    speech_coverage,
    shake_name,
    stabilized_by_default,
    music_summary,
    caption_texts,
    thumbnail_times,
    transcript_lines,
    beat_grid,
    fit_to_beats,
    footage_to_keep,
    matches_timeline,
    remap,
    retimed_segments,
    retimed_text,
    srt_text,
    timeline_length,
    transitions,
)

logger = logging.getLogger("media.stages")

KINDS = ("talk", "nature", "screen")
DEFAULT_THUMBNAIL = 3
DONE = "done"
CAPTIONS = "captions.segments.json"
MOVED_CAPTIONS = "captions.beat.segments.json"
MUSIC_SUFFIXES = (".mp3", ".m4a", ".wav", ".aac", ".flac", ".ogg")


class NotReady(RuntimeError):
    pass


def folders(root: Path) -> dict[str, Path]:
    return {name: root / name for name in ("inbox", "work", "ready", "music", "overlays")}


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
        name = imported_name(prefix, ffmpeg.probe(path).created)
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
    segments, language = ffmpeg.transcribe(source, base)
    write_json(cache, {"segments": segments, "language": language})
    return segments, language


def build_plan(name: str, sources: list[Path], work_root: Path, kind: str | None, profile: Profile) -> tuple[Plan, Path]:
    clips = sorted((ffmpeg.probe(path) for path in sources), key=lambda clip: clip.created)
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
    plan = reshaped(plan, length, profile)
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
        silent = cached(work / f"silences_{index}.json", lambda: ffmpeg.silences(Path(clip.path)))
        return [(start, end, 1.0) for start, end in keep_segments(silent, clip.duration)]
    if not plan.pace:
        return [(0.0, clip.duration, 1.0)]
    samples = cached(work / f"motion_{index}.json", lambda: ffmpeg.motion(Path(clip.path)))
    return paced_segments(still_spans(samples), clip.duration)


def shake_file(plan: Plan, index: int, work: Path) -> Path | None:
    if not plan.stabilize:
        return None
    if not ffmpeg.can_stabilize():
        logger.warning("this ffmpeg has no vidstab, so clip %d is not stabilized; run process through the editing container", index + 1)
        return None
    shake = work / shake_name(index)
    if not shake.exists():
        logger.info("measuring shake in clip %d/%d", index + 1, len(plan.clips))
        ffmpeg.detect_shake(plan.clips[index], shake)
    return shake


def encode_parts(plan: Plan, work: Path, joined: Path, fitted: list[list[tuple[float, float, float]]] | None = None) -> list[Path]:
    parts = []
    tag = ".beat" if fitted else ""
    for index, clip in enumerate(plan.clips):
        segments = fitted[index] if fitted else clip_segments(plan, index, work)
        shake = shake_file(plan, index, work)
        part = work / f"clip_{index}{tag}.mov"
        recipe = work / f"clip_{index}{tag}.graph"
        graph = clip_graph(clip, plan, segments, ffmpeg.hardware_encoder(), str(shake) if shake else None)
        wanted = f"{graph}\n{file_identity(Path(clip.path))}" if fitted else graph
        if not part.exists() or not recipe.exists() or recipe.read_text() != wanted:
            logger.info("encoding clip %d/%d: %s (%.0fs becomes %.0fs)", index + 1, len(plan.clips), Path(clip.path).name, clip.duration, output_length(segments))
            recipe.unlink(missing_ok=True)
            joined.unlink(missing_ok=True)
            ffmpeg.encode_clip(clip, graph, plan.bitrate, part)
            recipe.write_text(wanted)
        parts.append(part)
    return parts


def clip_overlaps(plan: Plan, clips: list[list[tuple[float, float, float]]]) -> list[float]:
    return transitions([timeline_length(segments, plan.fps) for segments in clips], plan.transition, plan.fps)


def join_recipe(joined: Path) -> Path:
    return joined.with_suffix(".join")


def needs_join(joined: Path, overlaps: list[float]) -> bool:
    recipe = join_recipe(joined)
    made_with = read_json(recipe) if recipe.exists() else [0.0] * len(overlaps)
    return not joined.exists() or made_with != overlaps


def join_parts(parts: list[Path], joined: Path, overlaps: list[float], plan: Plan) -> None:
    faded = sum(1 for overlap in overlaps if overlap)
    logger.info("joining %d clip(s)%s", len(parts), f", crossfading {faded} cut(s)" if faded else "")
    ffmpeg.join(parts, joined, overlaps, plan.bitrate)
    write_json(join_recipe(joined), overlaps)


def spoken_segments(cache: Path) -> list[tuple[float, float, str]]:
    return [tuple(segment) for segment in read_json(cache)["segments"]] if cache.exists() else []


def publish_captions(ready: Path, work: Path) -> bool:
    moved = work / MOVED_CAPTIONS
    segments = spoken_segments(moved if moved.exists() else work / CAPTIONS)
    lines = transcript_lines(segments)
    if not lines:
        (ready / "captions.srt").unlink(missing_ok=True)
        (ready / "transcript.txt").unlink(missing_ok=True)
        return False
    if moved.exists():
        (ready / "captions.srt").write_text(srt_text(segments), encoding="utf-8")
    else:
        shutil.copyfile(work / "captions.srt", ready / "captions.srt")
    (ready / "transcript.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return True


def make_captions(video: Path, ready: Path, work: Path) -> str | None:
    _, language = cached_transcript(video, work / "captions")
    return language if publish_captions(ready, work) else None


def move_captions(ready: Path, work: Path, segments: list[tuple[float, float, str]] | None) -> None:
    moved = work / MOVED_CAPTIONS
    if segments is None and not moved.exists():
        return
    if segments is None:
        moved.unlink()
    else:
        write_json(moved, {"segments": segments})
    publish_captions(ready, work)


def make_thumbnails(video: Path, plan: Plan, ready: Path, profile: Profile) -> None:
    candidates = ready / "candidates"
    candidates.mkdir(exist_ok=True)
    length = ffmpeg.duration(video)
    for index, at in enumerate(thumbnail_times(length), start=1):
        out = candidates / f"{index}.jpg"
        if not out.exists():
            ffmpeg.thumbnail(video, at, plan.width, plan.height, profile.thumbnail_size, out)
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
        logger.info("no tracks in %s; add tracks to %s/<mood>/", library, library)
        return
    for track in tracks:
        attribution = " (needs attribution)" if track.with_suffix(".txt").exists() else ""
        logger.info("%-60s %5.0fs%s", str(track.relative_to(library)), ffmpeg.duration(track), attribution)


def music_beats(root: Path, track: str) -> dict:
    path = music_path(root, track)
    cache = path.with_name(f"{path.name}.beats.json")
    if cache.exists() and cache.stat().st_mtime >= path.stat().st_mtime:
        return read_json(cache)
    summary = music_summary(*ffmpeg.music_analysis(path))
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
        raise NotReady(f"{track} is not in {folders(root)['music']}; see the music command")
    return path


def listening(path: Path, again: bool) -> dict:
    cache = path.with_name(f"{path.name}.listen.json")
    if cache.exists() and not again:
        return read_json(cache)
    logger.info("sending %s to %s to be described", path.name, gemini.model())
    length = ffmpeg.duration(path)
    text = gemini.describe_audio(ffmpeg.compact_audio(path), "audio/mp3", listen_prompt(length), LISTEN_SCHEMA)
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
        raise NotReady("name a track, as the music command lists it, or pass --all")
    for path in paths:
        show_listening(str(path.relative_to(library)), listening(path, again))


def music_file(root: Path, edit: dict) -> Path | None:
    if not edit.get("music"):
        return None
    return folders(root)["music"] / edit["music"]["track"]


def burned_captions(work: Path, length: float, profile: Profile) -> list[dict]:
    return caption_texts(spoken_segments(work / CAPTIONS), length) if profile.burn_captions else []


def beat_times(root: Path, edit: dict, length: float) -> list[float]:
    if edit.get("beatSync") is False:
        return []
    if edit.get("music"):
        track = edit["music"]["track"]
        try:
            summary = music_beats(root, track)
        except ffmpeg.AnalysisUnavailable as error:
            logger.warning("not cutting to the beat: %s", error)
            return []
        return beat_grid(summary["beats"], summary["tempo"], edit["music"].get("start", 0), length, ffmpeg.duration(music_path(root, track)))
    if edit.get("tempo"):
        return beat_grid([edit["tempo"].get("first", 0.0)], edit["tempo"]["bpm"], 0.0, length)
    return []


def immovable_cuts(plan: Plan, before: list, length: float, overlaps: list[float]) -> str | None:
    if plan.stabilize and not ffmpeg.can_stabilize():
        return "this ffmpeg has no vidstab and a new cut would lose the stabilization"
    if not matches_timeline(before, length, plan.fps, overlaps):
        return "base.mov was not cut from this plan"
    return None


def beat_fitted_base(plan: Plan, work: Path, beats: list[float], length: float, texts: list[dict]) -> tuple[Path, list, list, list[float]]:
    base = work / "base.mov"
    uncut = [[(0.0, length, 1.0)]]
    if not beats:
        return base, uncut, uncut, []
    if not all(Path(clip.path).exists() for clip in plan.clips):
        logger.warning("a source recording is gone, so the cuts stay where they are; only the texts move to the beat")
        return base, uncut, uncut, []
    before = [clip_segments(plan, index, work) for index in range(len(plan.clips))]
    overlaps = clip_overlaps(plan, before)
    reason = immovable_cuts(plan, before, length, overlaps)
    if reason:
        logger.warning("%s, so the cuts stay where they are; only the texts move to the beat", reason)
        return base, uncut, uncut, []
    spoken = [] if plan.trim else spoken_segments(work / CAPTIONS)
    kept = footage_to_keep(before, texts, spoken, plan.fps, overlaps)
    after = fit_to_beats(before, [clip.duration for clip in plan.clips], beats, plan.trim, plan.fps, kept, overlaps)
    if after == before:
        return base, before, after, overlaps
    if clip_overlaps(plan, after) != overlaps:
        logger.warning("a clip cut on the beat would be too short for its crossfade, so the cuts stay where they are; only the texts move to the beat")
        return base, uncut, uncut, []
    fitted = work / "base.beat.mov"
    parts = encode_parts(plan, work, fitted, after)
    if needs_join(fitted, overlaps):
        join_parts(parts, fitted, overlaps, plan)
    return fitted, before, after, overlaps


def placed_items(texts: list[dict], move, beats: list[float], length: float) -> list[dict]:
    retimed = []
    for text in texts:
        moved = retimed_text(text, move, beats, length)
        if moved is None:
            logger.warning("dropped %r at %.1fs: its footage was cut away", text.get("text") or text["source"], text["start"])
            continue
        if text.get("keys"):
            moved["keys"] = retimed_keys(text, moved["start"], move)
        retimed.append(moved)
    return retimed


def placed_edit(edit: dict, move, beats: list[float], length: float) -> dict:
    masks = []
    for mask in edit.get("masks", []):
        moved = retimed_mask(mask, move, length)
        if moved is None:
            logger.warning("dropped the mask at %.1fs: its footage was cut away", mask["start"])
            continue
        masks.append(moved)
    return edit | {
        "texts": placed_items(edit.get("texts", []), move, beats, length),
        "overlays": placed_items(edit.get("overlays", []), move, beats, length),
        "masks": masks,
        "camera": retimed_camera(edit.get("camera", []), move, beats),
        "subject": [{**box, "at": move(box["at"])} for box in edit.get("subject", [])],
    }


def text_motion(text: dict, centre: tuple[float, float], fps: int) -> str | None:
    if not moves(text, TEXT_DEFAULTS, ("scale", "rotate")):
        return None
    scale, turn = (animated(values(text, name, TEXT_DEFAULTS), frame_time(fps)) for name in ("scale", "rotate"))
    return placed(centre, (f"{centre[0]:g}", f"{centre[1]:g}"), scale, turn)


def render_item(root: Path, plan: Plan, work: Path, ready: Path, profile: Profile) -> None:
    edit_file = ready / "edit.json"
    if not edit_file.exists():
        write_json(edit_file, draft_edit(plan))
    edit = read_json(edit_file)
    processed = ffmpeg.duration(work / "base.mov")
    music = music_file(root, edit)
    validate_edit(edit, processed, music is not None and music.exists())
    validate_layers(edit, processed, lambda name: asset(root, name) is not None)
    check_clip_lengths(root, edit.get("overlays", []))
    beats = beat_times(root, edit, processed)
    base, before, after, overlaps = beat_fitted_base(plan, work, beats, processed, edit.get("texts", []) + edit.get("overlays", []))
    length = ffmpeg.duration(base)
    recut = after != before
    if recut:
        logger.info("cut on the beat: %.1fs becomes %.1fs", processed, length)

    def move(time: float) -> float:
        return remap(time, before, after, plan.fps, overlaps)

    bottom_limit = profile.bottom_limit(plan.width, plan.height, length)
    placed_layers = placed_edit(edit, move, beats, length)
    texts = [text for text in placed_layers["texts"] if not text.get("behind")]
    texts += placed_items(burned_captions(work, processed, profile), move, [], length)
    drawn = []

    def card(text: dict) -> Path:
        out = work / f"text_{len(drawn) + 1}.png"
        text["motion"] = text_motion(text, text_card(text, plan.width, plan.height, bottom_limit, out), plan.fps)
        drawn.append(out)
        return out

    inputs = Inputs()
    scene = build_scene(root, plan, base, work, placed_layers, length, card, inputs)
    first_input = len(inputs.arguments) + 1
    for text in texts:
        inputs.add("-loop", "1", "-i", str(card(text)))
    onto = {"video": scene.video, "audio": scene.audio} if scene else {}
    graph = render_graph(texts, edit.get("music"), length, plan.trim, original_volume(edit, plan.kind), **onto, first_input=first_input, fps=plan.fps)
    layers = ", ".join(f"{len(placed_layers[name])} {name}" for name in ("overlays", "masks", "camera") if placed_layers[name])
    logger.info("rendering %d text(s)%s%s", len(drawn), f", {layers}" if layers else "", f" with {edit['music']['track']}" if music else "")
    ffmpeg.render(base, inputs.arguments, music, ";".join([*(scene.lines if scene else []), graph]), plan.bitrate, ready / "video.mp4")
    if (work / CAPTIONS).exists():
        move_captions(ready, work, retimed_segments(spoken_segments(work / CAPTIONS), move, length) if recut else None)
    shutil.rmtree(ready / "candidates", ignore_errors=True)
    (ready / "thumbnail.jpg").unlink(missing_ok=True)
    make_thumbnails(ready / "video.mp4", plan, ready, profile)


def render(root: Path, slug: str, profile: Profile) -> None:
    work = folders(root)["work"] / slug
    ready = folders(root)["ready"] / slug
    if not (work / "plan.json").exists() or not (work / "base.mov").exists():
        raise NotReady(f"{slug} has not been processed; run process first")
    render_item(root, Plan.from_json(read_json(work / "plan.json")), work, ready, profile)
    logger.info("rendered %s", ready / "video.mp4")


def process_item(name: str, sources: list[Path], root: Path, kind: str | None, profile: Profile) -> Path:
    paths = folders(root)
    plan, work = build_plan(name, sources, paths["work"], kind, profile)
    ready = paths["ready"] / plan.slug
    ready.mkdir(parents=True, exist_ok=True)
    video = ready / "video.mp4"
    base = work / "base.mov"
    parts = encode_parts(plan, work, base)
    overlaps = clip_overlaps(plan, [clip_segments(plan, index, work) for index in range(len(plan.clips))])
    rejoined = needs_join(base, overlaps)
    if rejoined:
        for stale in (CAPTIONS, MOVED_CAPTIONS, "captions.json", "captions.srt"):
            (work / stale).unlink(missing_ok=True)
        join_parts(parts, base, overlaps, plan)
    language = make_captions(base, ready, work)
    if rejoined or not video.exists():
        render_item(root, plan, work, ready, profile)
    meta = ready / profile.meta_file
    if not meta.exists():
        write_json(meta, profile.meta(plan, ffmpeg.duration(video), language, [str(path) for path in sources]))
    logger.info("ready: %s", ready)
    return ready


def process(root: Path, names: list[str], kind: str | None, profile: Profile) -> list[Path]:
    items = inbox_items(folders(root)["inbox"])
    if names:
        items = [item for item in items if item[0] in names]
    if not items:
        logger.info("nothing to process in %s", folders(root)["inbox"])
        return []
    return [process_item(name, sources, root, kind, profile) for name, sources in items]
