import argparse
import hashlib
import json
import logging
import sqlite3
import subprocess
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import cv2
import imagehash
import numpy
import pillow_heif
from PIL import Image, ImageOps

from quality import judge
from takeout import is_media, is_video, live_photo_partner, sidecars_in

pillow_heif.register_heif_opener()
logger = logging.getLogger("photos.index")

SKIPPED_FOLDERS = {"Trash", "Bin"}

SCHEMA = """
create table if not exists media (
  path text primary key,
  account text,
  name text,
  extension text,
  bytes integer,
  sha256 text,
  taken integer,
  taken_source text,
  latitude real,
  longitude real,
  favorited integer,
  camera_make text,
  camera_model text,
  width integer,
  height integer,
  duration real,
  live_partner text,
  phash text,
  sharpness real,
  brightness real,
  screenshot integer,
  blurry integer,
  dark integer,
  accidental_video integer
);
create index if not exists media_sha on media(sha256);
create index if not exists media_taken on media(taken);
"""


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def image_metrics(path: Path) -> tuple[str | None, float | None, float | None]:
    try:
        with Image.open(path) as image:
            image = ImageOps.exif_transpose(image)
            image.thumbnail((512, 512))
            perceptual = str(imagehash.phash(image))
            grey = numpy.asarray(image.convert("L"))
    except Exception:
        return None, None, None
    sharpness = float(cv2.Laplacian(grey, cv2.CV_64F).var())
    return perceptual, sharpness, float(grey.mean())


def exif_batch(paths: list[Path]) -> dict[str, dict]:
    if not paths:
        return {}
    arguments = ["exiftool", "-json", "-fast", "-n", "-q", "-q",
                 "-DateTimeOriginal", "-CreateDate", "-OffsetTimeOriginal", "-Make", "-Model",
                 "-ImageWidth", "-ImageHeight", "-Duration", "-GPSLatitude", "-GPSLongitude", "-@", "-"]
    listing = "\n".join(str(path) for path in paths)
    result = subprocess.run(arguments, input=listing, capture_output=True, text=True)
    try:
        return {entry["SourceFile"]: entry for entry in json.loads(result.stdout or "[]")}
    except ValueError:
        return {}


def exif_timestamp(entry: dict) -> int | None:
    for field in ("DateTimeOriginal", "CreateDate"):
        value = entry.get(field)
        if not isinstance(value, str) or value.startswith("0000"):
            continue
        try:
            moment = datetime.strptime(value[:19], "%Y:%m:%d %H:%M:%S")
        except ValueError:
            continue
        return int(moment.replace(tzinfo=timezone.utc).timestamp())
    return None


def analyze(job: tuple[str, bool]) -> tuple[str, str, str | None, float | None, float | None]:
    path_text, video = job
    path = Path(path_text)
    digest = sha256_of(path)
    if video:
        return path_text, digest, None, None, None
    return (path_text, digest, *image_metrics(path))


def collect(root: Path) -> list[dict]:
    rows = []
    for account in sorted(child for child in root.iterdir() if child.is_dir()):
        for directory in sorted({path.parent for path in account.rglob("*") if path.is_file()}):
            if directory.name in SKIPPED_FOLDERS:
                continue
            sidecars = sidecars_in(directory)
            names = {path.name for path in directory.iterdir()}
            for path in sorted(directory.iterdir()):
                if not path.is_file() or not is_media(path):
                    continue
                rows.append({
                    "path": str(path),
                    "account": account.name,
                    "name": path.name,
                    "extension": path.suffix.lower(),
                    "bytes": path.stat().st_size,
                    "sidecar": sidecars.get(path.name),
                    "live_partner": live_photo_partner(path, names),
                })
    return rows


def build(root: Path, database: Path, workers: int) -> None:
    rows = collect(root)
    logger.info("%d media files found", len(rows))
    exif: dict[str, dict] = {}
    for start in range(0, len(rows), 500):
        exif.update(exif_batch([Path(row["path"]) for row in rows[start:start + 500]]))
    logger.info("metadata read")
    jobs = [(row["path"], is_video(Path(row["path"]))) for row in rows]
    metrics: dict[str, tuple] = {}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for count, result in enumerate(pool.map(analyze, jobs, chunksize=16), 1):
            metrics[result[0]] = result[1:]
            if count % 1000 == 0:
                logger.info("analyzed %d/%d", count, len(jobs))
    connection = sqlite3.connect(database)
    connection.executescript(SCHEMA)
    connection.execute("delete from media")
    for row in rows:
        entry = exif.get(row["path"], {})
        sidecar = row["sidecar"]
        digest, perceptual, sharpness, brightness = metrics[row["path"]]
        exif_time = exif_timestamp(entry)
        sidecar_time = sidecar.taken if sidecar else None
        taken, source = (sidecar_time, "sidecar") if sidecar_time else (exif_time, "exif")
        latitude = (sidecar.latitude if sidecar else None) or entry.get("GPSLatitude")
        longitude = (sidecar.longitude if sidecar else None) or entry.get("GPSLongitude")
        duration = entry.get("Duration") if is_video(Path(row["path"])) else None
        verdict = judge(row["extension"], entry.get("ImageWidth"), entry.get("ImageHeight"), entry.get("Make"),
                        sharpness, brightness, duration, row["live_partner"] is not None)
        connection.execute(
            "insert into media values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (row["path"], row["account"], row["name"], row["extension"], row["bytes"], digest, taken, source,
             latitude, longitude, int(bool(sidecar and sidecar.favorited)), entry.get("Make"), entry.get("Model"),
             entry.get("ImageWidth"), entry.get("ImageHeight"), duration, row["live_partner"], perceptual,
             sharpness, brightness, int(verdict.screenshot), int(verdict.blurry), int(verdict.dark),
             int(verdict.accidental_video)),
        )
    connection.commit()
    connection.close()
    logger.info("index written to %s", database)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description="Index a Google Photos Takeout export")
    parser.add_argument("--root", type=Path, default=Path.home() / "Photos-work" / "takeout")
    parser.add_argument("--db", type=Path, default=Path.home() / "Photos-work" / "index.sqlite")
    parser.add_argument("--workers", type=int, default=6)
    arguments = parser.parse_args()
    build(arguments.root, arguments.db, arguments.workers)


if __name__ == "__main__":
    main()
