import json
import logging
import subprocess
from collections.abc import Sequence
from datetime import datetime, timezone
from functools import cache
from pathlib import Path

from media.pipeline import SHAKE_DETECT, Clip, filter_path, join_graph, parse_motion, parse_silences, thumbnail_filter, video_codec
from media.profile import setting

logger = logging.getLogger("media.ffmpeg")

MODELS = Path(setting("WHISPER_MODELS", str(Path.home() / ".cache" / "whisper")))
WHISPER_MODEL = MODELS / "ggml-large-v3-turbo.bin"
VAD_MODEL = MODELS / "ggml-silero-v5.1.2.bin"
HDR_TRANSFERS = ("arib-std-b67", "smpte2084")
SILENCE = "silencedetect=n=-35dB:d=0.7"
MOTION = "scale=160:-2,format=gray,tblend=all_mode=difference,scale=12:-2:flags=area,signalstats,metadata=print:key=lavfi.signalstats.YMAX:file=-"
BT709 = "h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1"
CLIP_TIMESCALE = 90000


class MediaFailed(RuntimeError):
    pass


class AnalysisUnavailable(MediaFailed):
    pass


def completed(command: list[str], **options) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(command, capture_output=True, **options)
    except FileNotFoundError:
        raise MediaFailed(f"{command[0]} is not installed") from None


def run(command: list[str]) -> str:
    result = completed(command, text=True, errors="replace")
    if result.returncode != 0:
        raise MediaFailed(f"{Path(command[0]).name} failed ({result.returncode}): {result.stderr.strip()[-1500:]}")
    return result.stderr


def run_output(command: list[str]) -> bytes:
    result = completed(command)
    if result.returncode != 0:
        stderr = result.stderr.decode(errors="replace").strip()[-1500:]
        raise MediaFailed(f"{Path(command[0]).name} failed ({result.returncode}): {stderr}")
    return result.stdout


@cache
def ffmpeg_listing(kind: str) -> str:
    return completed(["ffmpeg", "-hide_banner", f"-{kind}"], text=True).stdout


def hardware_encoder() -> bool:
    return "h264_videotoolbox" in ffmpeg_listing("encoders")


def can_stabilize() -> bool:
    return "vidstabdetect" in ffmpeg_listing("filters")


def detect_shake(clip: Clip, out: Path) -> None:
    partial = out.with_suffix(".partial")
    run(["ffmpeg", "-y", "-v", "error", "-i", clip.path, "-an", "-vf", f"{SHAKE_DETECT}:result={filter_path(str(partial))}", "-f", "null", "-"])
    partial.rename(out)


def ffprobe(path: Path) -> dict:
    return json.loads(run_output(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(path)]))


def rotation(stream: dict) -> int:
    for side in stream.get("side_data_list", []):
        if "rotation" in side:
            return int(side["rotation"])
    return int(stream.get("tags", {}).get("rotate", 0))


def frame_rate(text: str) -> float:
    numerator, _, denominator = text.partition("/")
    return float(numerator) / float(denominator or 1) if float(denominator or 1) else 0.0


def created_at(tags: dict, path: Path) -> str:
    text = tags.get("com.apple.quicktime.creationdate") or tags.get("creation_time")
    if text and not text.startswith("1970-01-01"):
        return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone().isoformat()
    return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).astimezone().isoformat()


def probe(path: Path) -> Clip:
    info = ffprobe(path)
    video = next((stream for stream in info["streams"] if stream["codec_type"] == "video"), None)
    if video is None:
        raise MediaFailed(f"{path} has no video stream")
    tags = info["format"].get("tags", {})
    width, height = video["width"], video["height"]
    if abs(rotation(video)) in (90, 270):
        width, height = height, width
    return Clip(
        path=str(path),
        width=width,
        height=height,
        fps=frame_rate(video.get("avg_frame_rate", "30/1")),
        duration=float(info["format"]["duration"]),
        hdr=video.get("color_transfer") in HDR_TRANSFERS,
        has_audio=any(stream["codec_type"] == "audio" for stream in info["streams"]),
        camera="com.apple.quicktime.make" in tags or "make" in tags,
        created=created_at(tags, path),
    )


def duration(path: Path) -> float:
    return float(ffprobe(path)["format"]["duration"])


def transcribe(source: Path, out_base: Path) -> tuple[list[tuple[float, float, str]], str | None]:
    if not WHISPER_MODEL.exists() or not VAD_MODEL.exists():
        raise MediaFailed(f"whisper models missing in {MODELS}; see others/media/README.md, Whisper")
    wav = out_base.with_suffix(".wav")
    run(["ffmpeg", "-y", "-v", "error", "-i", str(source), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)])
    run([
        "whisper-cli", "-m", str(WHISPER_MODEL), "-f", str(wav), "-l", "auto",
        "--vad", "-vm", str(VAD_MODEL), "-oj", "-osrt", "-of", str(out_base),
    ])
    wav.unlink()
    result = json.loads(out_base.with_suffix(".json").read_text(encoding="utf-8"))
    segments = [
        (item["offsets"]["from"] / 1000, item["offsets"]["to"] / 1000, item["text"])
        for item in result.get("transcription", [])
    ]
    return segments, result.get("result", {}).get("language")


def silences(path: Path) -> list[tuple[float, float]]:
    log = run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af", SILENCE, "-f", "null", "-"])
    return parse_silences(log)


def motion(path: Path) -> list[tuple[float, float]]:
    result = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-an", "-vf", MOTION, "-f", "null", "-"],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise MediaFailed(f"motion analysis failed: {result.stderr.strip()[-800:]}")
    return parse_motion(result.stdout)


def encode_clip(clip: Clip, graph: str, bitrate: str, out: Path, seek: Sequence[str] = (), extra: Sequence[str] = ()) -> None:
    gpu = hardware_encoder()
    device = ["-init_hw_device", "videotoolbox=vt", "-filter_hw_device", "vt"] if clip.hdr and gpu else []
    run([
        "ffmpeg", "-y", "-v", "error", *device, *seek, "-i", clip.path, *extra,
        "-filter_complex", graph, "-map", "[v]", "-map", "[a]",
        *video_codec(gpu, bitrate), "-bsf:v", BT709, "-video_track_timescale", str(CLIP_TIMESCALE),
        "-c:a", "pcm_s16le", str(out),
    ])


def join(parts: list[Path], out: Path, overlaps: list[float], bitrate: str) -> None:
    partial = out.with_name(f"{out.stem}.partial{out.suffix}")
    if any(overlaps):
        crossfade(parts, partial, overlaps, bitrate)
    else:
        concatenate(parts, partial)
    partial.rename(out)


def concatenate(parts: list[Path], out: Path) -> None:
    listing = out.with_suffix(".txt")
    listing.write_text("".join(f"file '{part}'\n" for part in parts), encoding="utf-8")
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", str(out)])
    listing.unlink()


def crossfade(parts: list[Path], out: Path, overlaps: list[float], bitrate: str) -> None:
    graph = join_graph([duration(part) for part in parts], overlaps)
    inputs = [argument for part in parts for argument in ("-i", str(part))]
    run([
        "ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", graph, "-map", "[v]", "-map", "[a]",
        *video_codec(hardware_encoder(), bitrate), "-bsf:v", BT709, "-video_track_timescale", str(CLIP_TIMESCALE),
        "-c:a", "pcm_s16le", str(out),
    ])


def render(base: Path, pictures: list[list[str]], music: Path | None, graph: str, bitrate: str, out: Path) -> None:
    inputs = ["-i", str(base), *(argument for picture in pictures for argument in picture)]
    if music is not None:
        inputs += ["-stream_loop", "-1", "-i", str(music)]
    video = ["-map", "[v]", *video_codec(hardware_encoder(), bitrate), "-bsf:v", BT709]
    if "[0:v]format=yuv420p[v]" in graph.split(";"):
        graph = ";".join(line for line in graph.split(";") if not line.startswith("[0:v]"))
        video = ["-map", "0:v", "-c:v", "copy"]
    run([
        "ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", graph, *video, "-map", "[a]", "-ar", "48000", "-c:a", "aac", "-b:a", "320k", "-shortest", "-movflags", "+faststart", str(out),
    ])


def thumbnail(video: Path, at: float, width: int, height: int, size: tuple[int, int], out: Path) -> None:
    run([
        "ffmpeg", "-y", "-v", "error", "-ss", str(at), "-i", str(video),
        "-vf", f"thumbnail=30,{thumbnail_filter(width, height, size)}", "-frames:v", "1", "-q:v", "3", str(out),
    ])


def music_analysis(path: Path) -> tuple[float, list[float], list[float], list[float]]:
    try:
        import librosa
        import numpy
    except ImportError as error:
        raise AnalysisUnavailable(f"{error.name} is not installed here; finding beats needs the editing container") from None

    samples, rate = librosa.load(str(path), sr=22050, mono=True)
    tempo, beat_frames = librosa.beat.beat_track(y=samples, sr=rate)
    rms = librosa.feature.rms(y=samples)[0]
    levels = librosa.amplitude_to_db(rms, ref=1.0)
    times = librosa.times_like(rms, sr=rate)
    beats = librosa.frames_to_time(beat_frames, sr=rate)
    return float(numpy.atleast_1d(tempo)[0]), beats.tolist(), times.tolist(), levels.tolist()


def compact_audio(path: Path) -> bytes:
    return run_output(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "22050", "-c:a", "libmp3lame", "-b:a", "64k", "-f", "mp3", "-"])
