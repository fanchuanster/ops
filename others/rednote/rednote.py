import argparse
import logging
import sys
from datetime import datetime, timezone

from edit import WORK_DIR, add_process, add_render
from notes import NoteFailed, approve, check, compose, note_dir, queue, read_note, schedule, summary
from rules import NoteRefused, beijing_label, toronto_time

logger = logging.getLogger("rednote")


def run_compose(args: argparse.Namespace) -> None:
    compose(WORK_DIR, args.slug)


def run_check(args: argparse.Namespace) -> None:
    problems = check(WORK_DIR, args.slug)
    for problem in problems:
        logger.info("%s: %s", problem.where, problem.message)
    if problems:
        sys.exit(1)
    logger.info("%s passes every check", args.slug)


def run_approve(args: argparse.Namespace) -> None:
    folder = note_dir(WORK_DIR, args.slug)
    for line in summary(folder, read_note(folder)):
        logger.info(line)
    if not args.yes:
        logger.info("dry run; add --yes once the owner has approved these slides or this video and the text")
        return
    approve(WORK_DIR, args.slug)
    logger.info("approved %s", args.slug)


def run_publish(args: argparse.Namespace) -> None:
    moved = schedule(WORK_DIR, args.slug, args.at, datetime.now(timezone.utc), dry_run=args.dry_run)
    when = f"for {args.at} Toronto time ({beijing_label(toronto_time(args.at))} Beijing)" if args.at else "to publish now"
    if moved is None:
        logger.info("dry run: the form is filled %s but not submitted; it stays as a draft in that Chrome profile", when)
        return
    if not args.at:
        logger.info("published %s; moved to %s", args.slug, moved)
        return
    logger.info("scheduled %s %s; moved to %s", args.slug, when, moved)


def run_queue(args: argparse.Namespace) -> None:
    for line in queue(WORK_DIR):
        logger.info(line)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="rednote", description="小红书 notes: compose, check, approve and publish.")
    commands = parser.add_subparsers(dest="command", required=True)
    add_process(commands)
    add_render(commands)
    composing = commands.add_parser("compose", help="draw the slides of an image note from its note.json")
    composing.add_argument("slug")
    composing.set_defaults(handler=run_compose)
    checking = commands.add_parser("check", help="limits, content rules and media of a note; exits 1 on any problem")
    checking.add_argument("slug")
    checking.set_defaults(handler=run_check)
    approving = commands.add_parser("approve", help="record the owner's approval of a note's media and text; dry run unless --yes")
    approving.add_argument("slug")
    approving.add_argument("--yes", action="store_true")
    approving.set_defaults(handler=run_approve)
    publishing = commands.add_parser("publish", aliases=["schedule"], help="publish an approved note on the creator site now, or with --at schedule it with 定时发布")
    publishing.add_argument("slug")
    publishing.add_argument("--at", help='schedule for this Toronto time, "YYYY-MM-DD HH:MM", instead of publishing now')
    publishing.add_argument("--dry-run", action="store_true", help="fill the form in the browser but do not submit it")
    publishing.set_defaults(handler=run_publish)
    commands.add_parser("queue", help="notes in ready and scheduled, with their state").set_defaults(handler=run_queue)
    return parser.parse_args()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    args = parse_args()
    try:
        args.handler(args)
    except (NoteFailed, NoteRefused) as error:
        logger.error("%s", error)
        sys.exit(1)


if __name__ == "__main__":
    main()
