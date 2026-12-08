import argparse
import json
import logging
import os
import sys
from pathlib import Path

from googleapiclient.errors import HttpError

from listing import DEFAULT_PRIVACY, PRIVACY, InvalidListing, edited_tags, listing_changes, listing_row, parse_publish_at
from gemini import ListenFailed
from media import MediaFailed
from pipeline import InvalidEdit, InvalidListening
from studio import KINDS, NotPublishable, adopt, import_recordings, list_music, process, publish, queue, listen, render, send_to_phone, show_beats, sync_music
from youtube import NotAuthorized, YouTube, authorize, stored_credentials

logger = logging.getLogger("ytb")

DEFAULT_PROFILE = "default"
DEFAULT_REGION = "CA"
IMPORT_SOURCE = Path.home() / "Downloads"
IMPORT_PATTERN = "Weixin*"
IMPORT_PREFIX = "wechat"
WORK_DIR = Path(os.environ.get("YTB_DIR", Path.home() / "Movies" / "Youtube"))


def work_file(name: str) -> Path:
    path = Path(name).expanduser()
    if path.is_absolute() or path.exists():
        return path
    return WORK_DIR / path


def output_file(name: str) -> Path:
    path = Path(name).expanduser()
    if not path.is_absolute():
        path = WORK_DIR / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def flag(text: str) -> bool:
    if text.lower() in ("yes", "true", "1"):
        return True
    if text.lower() in ("no", "false", "0"):
        return False
    raise argparse.ArgumentTypeError(f"expected yes or no, not {text}")


def publish_time(text: str) -> str | None:
    if text.lower() == "none":
        return None
    try:
        return parse_publish_at(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"not an ISO time like 2026-12-24T18:00 or 2026-12-24T18:00-05:00: {text}") from error


def description_text(args: argparse.Namespace) -> str | None:
    if args.description_file:
        return work_file(args.description_file).read_text(encoding="utf-8")
    return args.description


def split_tags(text: str | None) -> list[str]:
    if not text:
        return []
    return [tag.strip() for tag in text.split(",") if tag.strip()]


def emit(data) -> None:
    logger.info(json.dumps(data, ensure_ascii=False, indent=2))


def video_line(video: dict) -> str:
    row = listing_row(video)
    views = video.get("statistics", {}).get("viewCount", "-")
    scheduled = f" at {row['publishAt']}" if row["publishAt"] else ""
    return f"{row['id']}  {row['privacyStatus']:<8}{scheduled}  {views:>8} views  {row['title']}"


def changes_from(args: argparse.Namespace, current_tags: list[str]) -> dict:
    changes = {}
    if args.title is not None:
        changes["title"] = args.title
    description = description_text(args)
    if description is not None:
        changes["description"] = description
    if args.tags is not None:
        changes["tags"] = split_tags(args.tags)
    if getattr(args, "add_tags", None) or getattr(args, "remove_tags", None):
        base = changes.get("tags", current_tags)
        changes["tags"] = edited_tags(base, split_tags(args.add_tags), split_tags(args.remove_tags))
    if args.category is not None:
        changes["categoryId"] = args.category
    if args.privacy is not None:
        changes["privacyStatus"] = args.privacy
    if args.publish_at is not False:
        changes["publishAt"] = args.publish_at
    if args.made_for_kids is not None:
        changes["selfDeclaredMadeForKids"] = args.made_for_kids
    return changes


def run_auth(args: argparse.Namespace) -> None:
    authorize(args.profile)
    channel = YouTube(stored_credentials(args.profile)).channel()
    logger.info("profile %s signed in to channel %s (%s)", args.profile, channel["snippet"]["title"], channel["id"])


def run_channel(youtube: YouTube, args: argparse.Namespace) -> None:
    channel = youtube.channel()
    stats = channel["statistics"]
    logger.info("%s  %s", channel["snippet"]["title"], channel["id"])
    logger.info("subscribers %s  videos %s  views %s", stats.get("subscriberCount", "hidden"), stats["videoCount"], stats["viewCount"])
    logger.info("https://www.youtube.com/channel/%s", channel["id"])


def run_list(youtube: YouTube, args: argparse.Namespace) -> None:
    videos = youtube.my_videos(args.limit)
    if args.privacy:
        videos = [video for video in videos if video["status"]["privacyStatus"] == args.privacy]
    if args.json:
        emit([listing_row(video) | {"statistics": video.get("statistics", {})} for video in videos])
        return
    for video in videos:
        logger.info(video_line(video))


def run_show(youtube: YouTube, args: argparse.Namespace) -> None:
    emit(youtube.video(args.video_id))


def run_upload(youtube: YouTube, args: argparse.Namespace) -> None:
    path = work_file(args.file)
    if not path.is_file():
        raise InvalidListing(f"no video file at {path}")
    changes = changes_from(args, [])
    changes.setdefault("title", path.stem)
    changes.setdefault("privacyStatus", DEFAULT_PRIVACY)
    snippet = {key: changes[key] for key in ("title", "description", "tags", "categoryId") if key in changes}
    status = {key: changes[key] for key in ("privacyStatus", "publishAt", "selfDeclaredMadeForKids") if key in changes}
    video_id = youtube.upload(path, snippet, status, args.notify)
    logger.info("uploaded %s  https://youtu.be/%s", video_id, video_id)
    if args.thumbnail:
        youtube.set_thumbnail(video_id, work_file(args.thumbnail))
        logger.info("thumbnail set")
    for playlist_id in args.playlist or []:
        youtube.add_to_playlist(playlist_id, video_id)
        logger.info("added to playlist %s", playlist_id)


def run_update(youtube: YouTube, args: argparse.Namespace) -> None:
    current = listing_row(youtube.video(args.video_id))
    changes = listing_changes(current, changes_from(args, current["tags"]))
    if not changes:
        logger.info("nothing to change on %s", args.video_id)
        return
    for field, value in changes.items():
        logger.info("%s: %r -> %r", field, current.get(field), value)
    if args.dry_run:
        logger.info("dry run, nothing sent")
        return
    youtube.update(args.video_id, changes)
    logger.info("updated %s", args.video_id)


def run_export(youtube: YouTube, args: argparse.Namespace) -> None:
    rows = [listing_row(video) for video in youtube.my_videos(args.limit)]
    out = output_file(args.out)
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    logger.info("wrote %d listings to %s", len(rows), out)


def run_apply(youtube: YouTube, args: argparse.Namespace) -> None:
    wanted_rows = json.loads(work_file(args.file).read_text(encoding="utf-8"))
    current_rows = {row["id"]: row for row in map(listing_row, youtube.videos([row["id"] for row in wanted_rows]))}
    planned = []
    for wanted in wanted_rows:
        current = current_rows.get(wanted["id"])
        if current is None:
            logger.warning("%s: not found, skipped", wanted["id"])
            continue
        changes = listing_changes(current, wanted)
        if not changes:
            continue
        planned.append((wanted["id"], changes))
        for field, value in changes.items():
            logger.info("%s %s: %r -> %r", wanted["id"], field, current.get(field), value)
    logger.info("%d of %d videos would change", len(planned), len(wanted_rows))
    if not args.yes:
        logger.info("dry run; add --yes to send")
        return
    for video_id, changes in planned:
        youtube.update(video_id, changes)
        logger.info("updated %s", video_id)


def run_thumbnail(youtube: YouTube, args: argparse.Namespace) -> None:
    youtube.set_thumbnail(args.video_id, work_file(args.image))
    logger.info("thumbnail set on %s", args.video_id)


def run_delete(youtube: YouTube, args: argparse.Namespace) -> None:
    video = youtube.video(args.video_id)
    if not args.yes:
        logger.info("would delete %s, permanently and with its views and comments; add --yes", video_line(video))
        return
    youtube.delete(args.video_id)
    logger.info("deleted %s", args.video_id)


def run_playlists(youtube: YouTube, args: argparse.Namespace) -> None:
    for playlist in youtube.playlists():
        count = playlist["contentDetails"]["itemCount"]
        logger.info("%s  %-8s %4d videos  %s", playlist["id"], playlist["status"]["privacyStatus"], count, playlist["snippet"]["title"])


def run_playlist_create(youtube: YouTube, args: argparse.Namespace) -> None:
    playlist_id = youtube.create_playlist(args.title, args.description or "", args.privacy)
    logger.info("created playlist %s", playlist_id)


def run_playlist_add(youtube: YouTube, args: argparse.Namespace) -> None:
    for video_id in args.video_ids:
        youtube.add_to_playlist(args.playlist_id, video_id)
        logger.info("added %s", video_id)


def run_playlist_remove(youtube: YouTube, args: argparse.Namespace) -> None:
    for video_id in args.video_ids:
        removed = youtube.remove_from_playlist(args.playlist_id, video_id)
        logger.info("removed %s (%d entries)", video_id, removed)


def run_categories(youtube: YouTube, args: argparse.Namespace) -> None:
    for category in youtube.categories(args.region):
        logger.info("%4s  %s", category["id"], category["snippet"]["title"])


def run_process(args: argparse.Namespace) -> None:
    process(WORK_DIR, args.names, args.kind)


def run_publish(youtube: YouTube, args: argparse.Namespace) -> None:
    publish(youtube, WORK_DIR, args.target, args.yes)


def run_import(args: argparse.Namespace) -> None:
    import_recordings(WORK_DIR, Path(args.source).expanduser(), args.pattern, args.prefix)


def run_render(args: argparse.Namespace) -> None:
    render(WORK_DIR, args.slug)


def run_beats(args: argparse.Namespace) -> None:
    show_beats(WORK_DIR, args.track)


def run_listen(args: argparse.Namespace) -> None:
    listen(WORK_DIR, args.tracks, args.all, args.again)


def run_music(args: argparse.Namespace) -> None:
    list_music(WORK_DIR)


def run_music_sync(youtube: YouTube, args: argparse.Namespace) -> None:
    code = sync_music(youtube, WORK_DIR)
    if code:
        sys.exit(code)


def run_adopt(youtube: YouTube, args: argparse.Namespace) -> None:
    adopt(youtube, WORK_DIR, args.target, args.video_id, args.yes)


def run_phone(args: argparse.Namespace) -> None:
    send_to_phone(WORK_DIR, args.slug)


def run_queue(args: argparse.Namespace) -> None:
    queue(WORK_DIR)


def add_listing_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--title")
    parser.add_argument("--description")
    parser.add_argument("--description-file", help="read the description from a UTF-8 text file")
    parser.add_argument("--tags", help="comma-separated, replaces all tags")
    parser.add_argument("--category", help="category id; see the categories command")
    parser.add_argument("--privacy", choices=PRIVACY)
    parser.add_argument("--publish-at", type=publish_time, default=False, help="schedule: ISO time, local zone if none given; 'none' clears it")
    parser.add_argument("--made-for-kids", type=flag, help="yes or no")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=f"Manage a YouTube channel through the YouTube Data API. Relative file paths not found here are looked up in {WORK_DIR}")
    parser.add_argument("--profile", default=DEFAULT_PROFILE, help="which signed-in channel, one token per profile")
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("auth", help="sign in through the browser and store a token").set_defaults(handler=run_auth, needs_api=False)
    commands.add_parser("channel", help="channel name, id and totals").set_defaults(handler=run_channel)

    listing = commands.add_parser("list", help="your uploads, newest first")
    listing.add_argument("--limit", type=int, default=25)
    listing.add_argument("--privacy", choices=PRIVACY)
    listing.add_argument("--json", action="store_true")
    listing.set_defaults(handler=run_list)

    show = commands.add_parser("show", help="everything the API returns for one video")
    show.add_argument("video_id")
    show.set_defaults(handler=run_show)

    upload = commands.add_parser("upload", help=f"upload a video, {DEFAULT_PRIVACY} unless told otherwise")
    upload.add_argument("file")
    add_listing_options(upload)
    upload.add_argument("--thumbnail", help="image file, JPG or PNG under 2 MB")
    upload.add_argument("--playlist", action="append", help="playlist id; repeatable")
    upload.add_argument("--notify", action="store_true", help="notify subscribers")
    upload.set_defaults(handler=run_upload)

    update = commands.add_parser("update", help="edit a video's listing; only the fields given change")
    update.add_argument("video_id")
    add_listing_options(update)
    update.add_argument("--add-tags", help="comma-separated tags to add")
    update.add_argument("--remove-tags", help="comma-separated tags to remove")
    update.add_argument("--dry-run", action="store_true")
    update.set_defaults(handler=run_update)

    export = commands.add_parser("export", help="write your videos' listings to a JSON file for bulk editing")
    export.add_argument("--out", default="listings.json", help=f"relative paths land in {WORK_DIR}")
    export.add_argument("--limit", type=int)
    export.set_defaults(handler=run_export)

    apply = commands.add_parser("apply", help="push edits from an exported JSON file; dry run unless --yes")
    apply.add_argument("file")
    apply.add_argument("--yes", action="store_true")
    apply.set_defaults(handler=run_apply)

    thumbnail = commands.add_parser("thumbnail", help="set a custom thumbnail")
    thumbnail.add_argument("video_id")
    thumbnail.add_argument("image")
    thumbnail.set_defaults(handler=run_thumbnail)

    delete = commands.add_parser("delete", help="delete a video; shows it unless --yes")
    delete.add_argument("video_id")
    delete.add_argument("--yes", action="store_true")
    delete.set_defaults(handler=run_delete)

    commands.add_parser("playlists", help="list your playlists").set_defaults(handler=run_playlists)

    create = commands.add_parser("playlist-create", help="create a playlist, public unless told otherwise")
    create.add_argument("title")
    create.add_argument("--description")
    create.add_argument("--privacy", choices=PRIVACY, default="public")
    create.set_defaults(handler=run_playlist_create)

    for name, handler, summary in (("playlist-add", run_playlist_add, "add videos to a playlist"), ("playlist-remove", run_playlist_remove, "take videos out of a playlist")):
        command = commands.add_parser(name, help=summary)
        command.add_argument("playlist_id")
        command.add_argument("video_ids", nargs="+")
        command.set_defaults(handler=handler)

    importing = commands.add_parser("import", help=f"move recordings from {IMPORT_SOURCE} into the inbox")
    importing.add_argument("--source", default=str(IMPORT_SOURCE))
    importing.add_argument("--pattern", default=IMPORT_PATTERN, help=f"glob, default {IMPORT_PATTERN!r} (WeChat saves)")
    importing.add_argument("--prefix", default=IMPORT_PREFIX, help="inbox name prefix, followed by the recording time")
    importing.set_defaults(handler=run_import, needs_api=False)

    processing = commands.add_parser("process", help=f"turn recordings in {WORK_DIR}/inbox into upload-ready folders in ready/")
    processing.add_argument("names", nargs="*", help="inbox item names (file stem or folder); all when omitted")
    processing.add_argument("--kind", choices=KINDS, help="override the detected kind; talk also trims silences")
    processing.set_defaults(handler=run_process, needs_api=False)

    publishing = commands.add_parser("publish", help="upload a ready/ folder with its meta.json; dry run unless --yes")
    publishing.add_argument("target", help="slug in ready/ or a folder path")
    publishing.add_argument("--yes", action="store_true")
    publishing.set_defaults(handler=run_publish)

    adopting = commands.add_parser("adopt", help="apply a ready/ folder's meta.json to a video uploaded in the YouTube app; dry run unless --yes")
    adopting.add_argument("target", help="slug in ready/ or a folder path")
    adopting.add_argument("video_id", nargs="?", help="the uploaded video; your newest upload when omitted")
    adopting.add_argument("--yes", action="store_true")
    adopting.set_defaults(handler=run_adopt)

    phone = commands.add_parser("phone", help="copy ready/<slug>/video.mp4 to iCloud Drive/YouTube, for posting from the iPhone app")
    phone.add_argument("slug")
    phone.set_defaults(handler=run_phone, needs_api=False)

    rendering = commands.add_parser("render", help="re-render ready/<slug>/video.mp4 from its edit.json (texts, music)")
    rendering.add_argument("slug")
    rendering.set_defaults(handler=run_render, needs_api=False)

    commands.add_parser("music", help=f"tracks in {WORK_DIR}/music, by mood folder").set_defaults(handler=run_music, needs_api=False)

    beats = commands.add_parser("beats", help="tempo, beats, quiet stretches and loudness of a track in the music folder, for timing cuts and texts")
    beats.add_argument("track", help="path under the music folder, as ytb music lists it")
    beats.set_defaults(handler=run_beats, needs_api=False)

    hearing = commands.add_parser("listen", help="have Gemini listen to tracks in the music folder and describe them; cached beside each track")
    hearing.add_argument("tracks", nargs="*", help="paths under the music folder, as ytb music lists them")
    hearing.add_argument("--all", action="store_true", help="every track in the music folder")
    hearing.add_argument("--again", action="store_true", help="ignore the cached description and listen again")
    hearing.set_defaults(handler=run_listen, needs_api=False)

    commands.add_parser("music-sync", help=f"download the channel's starred Audio Library tracks into {WORK_DIR}/music/<mood>/").set_defaults(handler=run_music_sync)

    commands.add_parser("queue", help="what is in inbox, ready and uploaded").set_defaults(handler=run_queue, needs_api=False)

    categories = commands.add_parser("categories", help="assignable category ids")
    categories.add_argument("--region", default=DEFAULT_REGION)
    categories.set_defaults(handler=run_categories)

    return parser.parse_args()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    args = parse_args()
    try:
        if getattr(args, "needs_api", True) is False:
            args.handler(args)
            return
        args.handler(YouTube(stored_credentials(args.profile)), args)
    except (NotAuthorized, InvalidListing, LookupError, MediaFailed, NotPublishable, InvalidEdit, ListenFailed, InvalidListening) as error:
        logger.error("%s", error)
        sys.exit(1)
    except HttpError as error:
        logger.error("YouTube API %s: %s", error.status_code, error.reason)
        sys.exit(1)


if __name__ == "__main__":
    main()
