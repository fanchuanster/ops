import argparse
import logging
import sys

from media.ffmpeg import MediaFailed
from media.pipeline import InvalidEdit
from media.stages import KINDS, NotReady, process, render
from outlet import REDNOTE

logger = logging.getLogger("rednote")

WORK_DIR = REDNOTE.root()
EDITING_ERRORS = (MediaFailed, InvalidEdit, NotReady, LookupError)


def run_process(args: argparse.Namespace) -> None:
    process(WORK_DIR, args.names, args.kind, REDNOTE)


def run_render(args: argparse.Namespace) -> None:
    render(WORK_DIR, args.slug, REDNOTE)


def add_process(commands) -> None:
    processing = commands.add_parser("process", help=f"turn recordings in {WORK_DIR}/inbox into video notes in ready/")
    processing.add_argument("names", nargs="*", help="inbox item names (file stem or folder); all when omitted")
    processing.add_argument("--kind", choices=KINDS, help="override the detected kind; talk also trims silences")
    processing.set_defaults(handler=run_process)


def add_render(commands) -> None:
    rendering = commands.add_parser("render", help="re-render ready/<slug>/video.mp4 from its edit.json and captions")
    rendering.add_argument("slug")
    rendering.set_defaults(handler=run_render)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    parser = argparse.ArgumentParser(prog="rednote", description="Editing commands, run in the editing container.")
    commands = parser.add_subparsers(dest="command", required=True)
    add_process(commands)
    add_render(commands)
    args = parser.parse_args()
    try:
        args.handler(args)
    except EDITING_ERRORS as error:
        logger.error("%s", error)
        sys.exit(1)


if __name__ == "__main__":
    main()
