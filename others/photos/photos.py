import argparse
import html
import json
import logging
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pillow_heif
from PIL import Image, ImageFilter, ImageOps

from curate import Item, best_of, bursts, episode_picks, location, split_events

pillow_heif.register_heif_opener()
logger = logging.getLogger("photos")

WORK = Path.home() / "Photos-work"
DATABASE = WORK / "index.sqlite"
THUMBS = WORK / "thumbs"
YOUTUBE = Path.home() / "Movies" / "Youtube"
WIDTH, HEIGHT, FPS = 1080, 1920, 30
PHOTO_SECONDS = 3.0
FADE_SECONDS = 0.5
CLIP_SECONDS = 6.0


def load_items() -> list[Item]:
    connection = sqlite3.connect(DATABASE)
    rows = connection.execute(
        """select path, taken, latitude, longitude, phash, sharpness, extension in ('.mp4','.mov','.m4v'), duration,
                  max(favorited), screenshot or blurry or dark or accidental_video
           from media where live_partner is null group by sha256 order by taken"""
    ).fetchall()
    connection.close()
    return [Item(row[0], row[1], row[2], row[3], row[4], row[5], bool(row[6]), row[7], bool(row[8]), bool(row[9]))
            for row in rows]


def flags_by_path() -> dict[str, list[str]]:
    connection = sqlite3.connect(DATABASE)
    rows = connection.execute("select path, screenshot, blurry, dark, accidental_video from media").fetchall()
    connection.close()
    names = ("screenshot", "blurry", "dark", "accidental video")
    return {row[0]: [name for name, flag in zip(names, row[1:]) if flag] for row in rows}


def day(timestamp: int) -> str:
    return datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y-%m-%d %H:%M")


def thumbnail(path: str, size: int = 360) -> Path:
    THUMBS.mkdir(parents=True, exist_ok=True)
    out = THUMBS / f"{abs(hash(path)) & 0xFFFFFFFFFFFF:x}_{size}.jpg"
    if out.exists():
        return out
    if Path(path).suffix.lower() in {".mp4", ".mov", ".m4v"}:
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", "0.5", "-i", path, "-frames:v", "1",
                        "-vf", f"scale={size}:-2", str(out)], check=False)
        return out
    with Image.open(path) as image:
        image = ImageOps.exif_transpose(image).convert("RGB")
        image.thumbnail((size, size))
        image.save(out, quality=80)
    return out


def show_events(minimum: int) -> None:
    for event in split_events(load_items()):
        if len(event) < minimum:
            continue
        places = [location(item) for item in event if location(item)]
        centre = (f"{sum(p[0] for p in places) / len(places):.2f},{sum(p[1] for p in places) / len(places):.2f}"
                  if places else "-")
        videos = sum(item.is_video for item in event)
        logger.info("%s → %s  %4d items  %2d videos  %s", day(event[0].taken), day(event[-1].taken), len(event), videos, centre)


def card(item: Item, label: str, keep: bool) -> str:
    image = thumbnail(item.path)
    name = html.escape(Path(item.path).name)
    state = "keep" if keep else "drop"
    return (f'<label class="card {state}"><input type="checkbox" name="drop" value="{html.escape(item.path)}"'
            f'{"" if keep else " checked"}><img loading="lazy" src="{image.as_uri()}">'
            f'<span>{name}<br>{day(item.taken)}<br>{html.escape(label)}</span></label>')


def write_review(out: Path) -> None:
    items = load_items()
    flags = flags_by_path()
    flagged = [item for item in items if item.unusable]
    sections = [("Screenshots, blurry, dark and accidental shots",
                 "".join(card(item, ", ".join(flags.get(item.path, [])), False) for item in flagged))]
    burst_cards = []
    for group in bursts([item for item in items if not item.unusable]):
        if len(group) < 2:
            continue
        keeper = best_of(group)
        cards = "".join(card(item, "best of burst" if item is keeper else "similar shot", item is keeper)
                        for item in group)
        burst_cards.append(f'<div class="burst">{cards}</div>')
    sections.append(("Burst shots: the sharpest is kept, the rest proposed for deletion", "".join(burst_cards)))
    body = "".join(f"<h2>{html.escape(title)}</h2><div class='grid'>{content}</div>" for title, content in sections)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(REVIEW_PAGE.replace("{{body}}", body), encoding="utf-8")
    logger.info("review page: %s (%d flagged, %d bursts)", out, len(flagged), len(burst_cards))


REVIEW_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>Photo cleanup review</title><style>
body{font:14px -apple-system,sans-serif;margin:24px;background:#fafafa;color:#222}
h2{margin-top:32px}.grid{display:flex;flex-wrap:wrap;gap:10px}.burst{display:flex;gap:6px;padding:6px;
border:1px solid #ccc;border-radius:8px;background:#fff}.card{display:flex;flex-direction:column;width:180px;
font-size:11px;cursor:pointer;border:3px solid transparent;border-radius:6px;padding:2px}
.card img{width:180px;height:180px;object-fit:cover;border-radius:4px}.card input{display:none}
.card:has(input:checked){border-color:#d33;opacity:.6}.card:has(input:not(:checked)){border-color:#2a2}
#bar{position:sticky;top:0;background:#fff;padding:10px;border-bottom:1px solid #ddd;z-index:2}
</style></head><body><div id="bar">Red = delete, green = keep. Click a photo to switch.
<button onclick="save()">Save delete list</button> <span id="count"></span></div>{{body}}<script>
const boxes=[...document.querySelectorAll('input[name=drop]')];
const count=()=>document.getElementById('count').textContent=boxes.filter(b=>b.checked).length+' marked for deletion';
boxes.forEach(b=>b.addEventListener('change',count));count();
function save(){const list=boxes.filter(b=>b.checked).map(b=>b.value);
const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(list,null,1)],
{type:'application/json'}));a.download='delete-list.json';a.click();}
</script></body></html>"""


def fill_frame(path: str) -> Image.Image:
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
    background = ImageOps.fit(image, (WIDTH, HEIGHT)).filter(ImageFilter.GaussianBlur(40))
    background = Image.blend(background, Image.new("RGB", background.size, "black"), 0.25)
    foreground = image.copy()
    foreground.thumbnail((WIDTH, HEIGHT))
    background.paste(foreground, ((WIDTH - foreground.width) // 2, (HEIGHT - foreground.height) // 2))
    return background


def photo_segment(path: str, out: Path, zoom_in: bool) -> None:
    frame = out.with_suffix(".png")
    fill_frame(path).resize((WIDTH * 2, HEIGHT * 2), Image.LANCZOS).save(frame)
    frames = int(PHOTO_SECONDS * FPS)
    zoom = "1+0.06*on/{f}".format(f=frames) if zoom_in else "1.06-0.06*on/{f}".format(f=frames)
    pan = f"zoompan=z='{zoom}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={WIDTH}x{HEIGHT}:fps={FPS}"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(frame), "-vf", f"{pan},format=yuv420p",
                    "-frames:v", str(frames), "-c:v", "libx264", "-crf", "16", "-preset", "fast", str(out)], check=True)
    frame.unlink()


def clip_segment(path: str, out: Path) -> None:
    graph = (f"[0:v]split[a][b];[a]scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,crop={WIDTH}:{HEIGHT},"
             f"boxblur=40,eq=brightness=-0.08[bg];[b]scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease[fg];"
             f"[bg][fg]overlay=(W-w)/2:(H-h)/2,fps={FPS},format=yuv420p")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-t", str(CLIP_SECONDS), "-i", path, "-filter_complex", graph,
                    "-an", "-c:v", "libx264", "-crf", "16", "-preset", "fast", str(out)], check=True)


def duration_of(path: Path) -> float:
    output = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                            capture_output=True, text=True, check=True).stdout
    return float(output.strip())


def join_with_fades(segments: list[Path], out: Path) -> float:
    lengths = [duration_of(segment) for segment in segments]
    inputs = [argument for segment in segments for argument in ("-i", str(segment))]
    chain, previous, offset = [], "[0:v]", 0.0
    for index in range(1, len(segments)):
        offset += lengths[index - 1] - FADE_SECONDS
        label = f"[v{index}]"
        chain.append(f"{previous}[{index}:v]xfade=transition=fade:duration={FADE_SECONDS}:offset={offset:.3f}{label}")
        previous = label
    total = sum(lengths) - FADE_SECONDS * (len(segments) - 1)
    graph = ";".join(chain) if chain else "[0:v]null[v0]"
    final = previous if chain else "[v0]"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *inputs, "-f", "lavfi", "-i",
                    "anullsrc=channel_layout=stereo:sample_rate=48000", "-filter_complex", graph,
                    "-map", final, "-map", f"{len(segments)}:a", "-t", f"{total:.3f}", "-c:v", "libx264", "-crf", "16",
                    "-preset", "medium", "-c:a", "aac", str(out)], check=True)
    return total


def build_episode(name: str, start: str, end: str, limit: int, title: str) -> Path:
    first = int(datetime.fromisoformat(start).replace(tzinfo=timezone.utc).timestamp())
    last = int(datetime.fromisoformat(end).replace(tzinfo=timezone.utc).timestamp()) + 86400
    event = [item for item in load_items() if first <= item.taken < last]
    picks = episode_picks(event, limit)
    if not picks:
        raise SystemExit(f"no usable photos between {start} and {end}")
    slug = f"{start}-{name}"
    work, ready = YOUTUBE / "work" / slug, YOUTUBE / "ready" / slug
    segments_dir = work / "segments"
    segments_dir.mkdir(parents=True, exist_ok=True)
    ready.mkdir(parents=True, exist_ok=True)
    logger.info("%d of %d items picked for %s", len(picks), len(event), slug)
    segments = []
    for index, item in enumerate(picks):
        out = segments_dir / f"{index:03d}.mp4"
        if not out.exists():
            clip_segment(item.path, out) if item.is_video else photo_segment(item.path, out, index % 2 == 0)
        segments.append(out)
    base = work / "base.mov"
    total = join_with_fades(segments, base)
    plan = {"slug": slug, "name": name, "kind": "nature", "trim": False, "width": WIDTH, "height": HEIGHT,
            "fps": FPS, "bitrate": "12M", "pace": False, "prefer_short": True, "stabilize": False,
            "clips": [{"path": str(base), "width": WIDTH, "height": HEIGHT, "fps": float(FPS), "duration": total,
                       "hdr": False, "has_audio": True, "camera": False, "created": datetime.fromtimestamp(
                           picks[0].taken, timezone.utc).isoformat()}]}
    (work / "plan.json").write_text(json.dumps(plan, indent=2))
    (work / "picks.json").write_text(json.dumps([item.path for item in picks], indent=1))
    edit = ready / "edit.json"
    if not edit.exists():
        edit.write_text(json.dumps({"music": None, "originalVolume": 0.0, "texts": []}, indent=2))
    meta = ready / "meta.json"
    if not meta.exists():
        meta.write_text(json.dumps({
            "title": title, "description": "", "tags": [], "categoryId": "19", "privacyStatus": "private",
            "publishAt": None, "selfDeclaredMadeForKids": False, "playlists": [], "notifySubscribers": False,
            "captionLanguage": None, "kind": "nature", "short": total <= 180, "duration": round(total, 1),
            "sources": [item.path for item in picks], "videoId": None}, indent=2, ensure_ascii=False))
    logger.info("base.mov is %.1f s; next: ytb render %s", total, slug)
    return ready


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description="Curate the photo library and turn events into videos")
    commands = parser.add_subparsers(dest="command", required=True)
    events = commands.add_parser("events", help="list events with at least --min items")
    events.add_argument("--min", type=int, default=20)
    review = commands.add_parser("review", help="write the cleanup review page")
    review.add_argument("--out", type=Path, default=WORK / "review" / "cleanup.html")
    episode = commands.add_parser("episode", help="build a slideshow base.mov and ytb folders for a date range")
    episode.add_argument("name")
    episode.add_argument("--from", dest="start", required=True)
    episode.add_argument("--to", dest="end", required=True)
    episode.add_argument("--limit", type=int, default=36)
    episode.add_argument("--title", default="")
    arguments = parser.parse_args()
    if arguments.command == "events":
        show_events(arguments.min)
    elif arguments.command == "review":
        write_review(arguments.out)
    else:
        build_episode(arguments.name, arguments.start, arguments.end, arguments.limit, arguments.title)


if __name__ == "__main__":
    main()
