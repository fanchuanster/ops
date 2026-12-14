import argparse
import logging
import sys

from media.ffmpeg import MediaFailed
from media.pipeline import InvalidEdit
from media.stages import KINDS, NotReady, process, render, show_beats
from outlet import YOUTUBE

logger = logging.getLogger("ytb")

WORK_DIR = YOUTUBE.root()
EDITING_ERRORS = (MediaFailed, InvalidEdit, NotReady, LookupError)


def run_process(args: argparse.Namespace) -> None:
    process(WORK_DIR, args.names, args.kind, YOUTUBE)


def run_render(args: argparse.Namespace) -> None:
    render(WORK_DIR, args.slug, YOUTUBE)


def run_beats(args: argparse.Namespace) -> None:
    show_beats(WORK_DIR, args.track)


def add_process(commands) -> None:
    processing = commands.add_parser("process", help=f"turn recordings in {WORK_DIR}/inbox into upload-ready folders in ready/")
    processing.add_argument("names", nargs="*", help="inbox item names (file stem or folder); all when omitted")
    processing.add_argument("--kind", choices=KINDS, help="override the detected kind; talk also trims silences")
    processing.set_defaults(handler=run_process, needs_api=False)


def add_render(commands) -> None:
    rendering = commands.add_parser("render", help="re-render ready/<slug>/video.mp4 from its edit.json (texts, music)")
    rendering.add_argument("slug")
    rendering.set_defaults(handler=run_render, needs_api=False)


def add_beats(commands) -> None:
    beats = commands.add_parser("beats", help="tempo, beats, quiet stretches and loudness of a track in the music folder, for timing cuts and texts")
    beats.add_argument("track", help="path under the music folder, as ytb music lists it")
    beats.set_defaults(handler=run_beats, needs_api=False)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    parser = argparse.ArgumentParser(prog="ytb", description="Editing commands, run in the editing container.")
    parser.add_argument("--profile", help="ignored here; editing does not use a channel")
    commands = parser.add_subparsers(dest="command", required=True)
    add_process(commands)
    add_render(commands)
    add_beats(commands)
    args = parser.parse_args()
    try:
        args.handler(args)
    except EDITING_ERRORS as error:
        logger.error("%s", error)
        sys.exit(1)


if __name__ == "__main__":
    main()
