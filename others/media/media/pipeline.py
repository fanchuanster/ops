import hashlib
import json
import math
import re
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime

from media.profile import Profile

VIDEO_SUFFIXES = (".mov", ".mp4", ".m4v")
STANDARD_FPS = (24, 25, 30, 50, 60)
LONG_SIDE_MAX = 3840
TALK_COVERAGE = 0.35
TRIM_PAD = 0.25
TRIM_MIN_KEEP = 0.3
TRIM_MIN_RETAINED = 0.2
THUMB_CANDIDATES = 6
STILL_MOTION = 4.5
STILL_MIN_SECONDS = 3.0
STILL_MERGE_GAP = 1.0
STILL_EDGE = 0.5
STILL_SPEED = 4.0
MOTION_BUCKET = 0.5
ATEMPO_MAX = 2.0
TEXT_SIZE = 0.065
TEXT_FADE = 0.2
TEXT_ANCHORS = {"top": 0.12, "upper": 0.25, "center": 0.5, "lower": 0.68, "bottom": 0.85}
CAPTION_ANCHOR = 0.8
CAPTION_SIZE = 0.05
MUSIC_LOUDNESS = {True: -30, False: -20}
MUSIC_FADE_IN = 0.5
MUSIC_FADE_OUT = 2.0
ORIGINAL_VOLUME_BY_KIND = {"talk": 1.0, "nature": 0.6, "screen": 1.0}
FINAL_LOUDNESS = "loudnorm=I=-14:TP=-1.5:LRA=11"
CAMERA_ASPECTS = (16 / 9, 4 / 3, 1.0)
ASPECT_TOLERANCE = 0.02
SHAKE_DETECT = "vidstabdetect=shakiness=8:accuracy=15"
SHAKE_SMOOTHING = 20
SHAKE_ZOOM_PERCENT = 8
SHAKE_MAX_SHIFT = 0.06
SOFTWARE_TONEMAP = "zscale=t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=mobius:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p,"
HARDWARE_TONEMAP = "format=p010le,hwupload,scale_vt=color_matrix=bt709:color_primaries=bt709:color_transfer=bt709,hwdownload,format=p010le,"
QUIET_BELOW_PEAK_DB = -20.0
QUIET_MIN_SECONDS = 1.0
ENERGY_SECTION_SECONDS = 5.0
BEAT_TEXT_SNAP = 0.3
BEAT_SHRINK = {True: TRIM_PAD, False: 1.0}
BEAT_MOVE_MAX = 1.0
BEAT_LENGTH_TOLERANCE = 0.5
TIME_ROUNDING = 0.001
TEXT_READABLE = 1.0
TEMPO_RANGE = (40, 240)
BITRATE_BY_SHORT_SIDE = ((2160, "45M"), (1440, "24M"), (1080, "12M"), (720, "7500k"))
LOWEST_BITRATE = "5M"
TRANSITION_SECONDS = 0.5
TRANSITION_ROOM = 3


@dataclass(frozen=True)
class Clip:
    path: str
    width: int
    height: int
    fps: float
    duration: float
    hdr: bool
    has_audio: bool
    camera: bool
    created: str


@dataclass(frozen=True)
class Plan:
    slug: str
    name: str
    kind: str
    trim: bool
    width: int
    height: int
    fps: int
    bitrate: str
    clips: list[Clip]
    pace: bool = True
    prefer_short: bool = True
    stabilize: bool = False
    transition: float = 0.0

    def as_json(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_json(data: dict) -> "Plan":
        stabilize = data.get("stabilize", stabilized_by_default(data["kind"]))
        return Plan(**{**data, "stabilize": stabilize, "clips": [Clip(**clip) for clip in data["clips"]]})


def stabilized_by_default(kind: str) -> bool:
    return kind != "screen"


def shake_name(index: int) -> str:
    settings = hashlib.sha1(SHAKE_DETECT.encode()).hexdigest()[:8]
    return f"shake_{index}_{settings}.trf"


def filter_path(path: str) -> str:
    option = path.replace("\\", "\\\\").replace("'", "\\'").replace(":", "\\:")
    return "'" + option.replace("'", "'\\''") + "'"


def slug_for(name: str, created: str) -> str:
    day = datetime.fromisoformat(created).date().isoformat()
    words = re.sub(r"[^\w]+", "-", name.casefold()).strip("-_")
    return f"{day}-{words}" if words else day


def even(value: float) -> int:
    return max(2, int(round(value / 2)) * 2)


def canvas(clips: list[Clip]) -> tuple[int, int]:
    width, height = clips[0].width, clips[0].height
    scale = min(1.0, LONG_SIDE_MAX / max(width, height))
    return even(width * scale), even(height * scale)


def shaped_canvas(width: int, height: int, length: float, prefer_short: bool, profile: Profile) -> tuple[int, int]:
    if not prefer_short or height >= width or length > profile.vertical_up_to:
        return width, height
    return width_for_vertical(min(width, height), profile.vertical_aspect)


def width_for_vertical(short_side: int, aspect: float) -> tuple[int, int]:
    return even(short_side), even(short_side * aspect)


def reshaped(plan: "Plan", length: float, profile: Profile) -> "Plan":
    width, height = shaped_canvas(*canvas(plan.clips), length, plan.prefer_short, profile)
    return Plan.from_json(plan.as_json() | {"width": width, "height": height, "bitrate": video_bitrate(width, height)})


def target_fps(clips: list[Clip]) -> int:
    return min(STANDARD_FPS, key=lambda standard: abs(standard - clips[0].fps))


def video_bitrate(width: int, height: int) -> str:
    short_side = min(width, height)
    for threshold, bitrate in BITRATE_BY_SHORT_SIDE:
        if short_side >= threshold:
            return bitrate
    return LOWEST_BITRATE


def speech_coverage(segments: list[tuple[float, float, str]], duration: float) -> float:
    if duration <= 0:
        return 0.0
    spoken = sum(end - start for start, end, text in segments if text.strip())
    return min(1.0, spoken / duration)


def looks_like_camera(clip: Clip) -> bool:
    if clip.camera:
        return True
    aspect = max(clip.width, clip.height) / min(clip.width, clip.height)
    return any(abs(aspect - camera) / camera <= ASPECT_TOLERANCE for camera in CAMERA_ASPECTS)


def imported_name(prefix: str, created: str) -> str:
    return f"{prefix}-{datetime.fromisoformat(created).strftime('%H%M%S')}"


def classify(clips: list[Clip], coverage: float) -> str:
    if not any(looks_like_camera(clip) for clip in clips):
        return "screen"
    if coverage >= TALK_COVERAGE:
        return "talk"
    return "nature"


def make_plan(name: str, clips: list[Clip], coverage: float) -> Plan:
    width, height = canvas(clips)
    return Plan(
        slug=slug_for(name, clips[0].created),
        name=name,
        kind=classify(clips, coverage),
        trim=coverage >= TALK_COVERAGE,
        width=width,
        height=height,
        fps=target_fps(clips),
        bitrate=video_bitrate(width, height),
        clips=clips,
        stabilize=stabilized_by_default(classify(clips, coverage)),
        transition=TRANSITION_SECONDS,
    )


def keep_segments(silences: list[tuple[float, float]], duration: float) -> list[tuple[float, float]]:
    keeps = []
    cursor = 0.0
    for start, end in sorted(silences):
        cut_start = max(start + TRIM_PAD, cursor) if start > 0 else 0.0
        cut_end = min(end - TRIM_PAD, duration) if end < duration else duration
        if cut_end <= cut_start:
            continue
        if cut_start - cursor >= TRIM_MIN_KEEP:
            keeps.append((round(cursor, 3), round(cut_start, 3)))
        cursor = cut_end
    if duration - cursor >= TRIM_MIN_KEEP:
        keeps.append((round(cursor, 3), round(duration, 3)))
    retained = sum(end - start for start, end in keeps)
    if retained < duration * TRIM_MIN_RETAINED:
        return [(0.0, duration)]
    return keeps


def parse_motion(log: str) -> list[tuple[float, float]]:
    times = [float(value) for value in re.findall(r"pts_time:([\d.]+)", log)]
    values = [float(value) for value in re.findall(r"YMAX=([\d.]+)", log)]
    return list(zip(times, values))


def still_spans(samples: list[tuple[float, float]]) -> list[tuple[float, float]]:
    buckets: dict[int, list[float]] = {}
    for at, value in samples:
        buckets.setdefault(int(at / MOTION_BUCKET), []).append(value)
    raw = []
    start = None
    for index in range(max(buckets, default=-1) + 2):
        values = buckets.get(index)
        quiet = values is not None and sum(values) / len(values) < STILL_MOTION
        if quiet and start is None:
            start = index * MOTION_BUCKET
        if not quiet and start is not None:
            raw.append((start, index * MOTION_BUCKET))
            start = None
    merged: list[tuple[float, float]] = []
    for span_start, span_end in raw:
        if merged and span_start - merged[-1][1] <= STILL_MERGE_GAP:
            merged[-1] = (merged[-1][0], span_end)
            continue
        merged.append((span_start, span_end))
    return [(span_start, span_end) for span_start, span_end in merged if span_end - span_start >= STILL_MIN_SECONDS]


def paced_segments(stills: list[tuple[float, float]], duration: float) -> list[tuple[float, float, float]]:
    segments = []
    cursor = 0.0
    for start, end in sorted(stills):
        fast_start, fast_end = max(start + STILL_EDGE, cursor), min(end - STILL_EDGE, duration)
        if fast_end - fast_start < STILL_MIN_SECONDS - 2 * STILL_EDGE:
            continue
        if fast_start > cursor:
            segments.append((round(cursor, 3), round(fast_start, 3), 1.0))
        segments.append((round(fast_start, 3), round(fast_end, 3), STILL_SPEED))
        cursor = fast_end
    if duration > cursor:
        segments.append((round(cursor, 3), round(duration, 3), 1.0))
    return segments


def output_length(segments: list[tuple[float, float, float]]) -> float:
    return sum((end - start) / speed for start, end, speed in segments)


Segment = tuple[float, float, float]


def nearest_frame(time: float, fps: int) -> int:
    return math.floor(round(time * fps, 3) + 0.5)


def rendered_length(segment: Segment, fps: int) -> float:
    start, end, speed = segment
    exact = (end - start) / speed
    if speed != 1.0:
        return exact
    frames = nearest_frame(end, fps) - nearest_frame(start, fps)
    return max(frames / fps, exact)


def beat_grid(beats: list[float], tempo: float, offset: float, length: float, track_length: float | None = None) -> list[float]:
    if tempo <= 0 or not beats:
        return []
    step = 60.0 / tempo
    horizon = length + step
    if track_length:
        loops = range(int((offset + horizon) / track_length) + 1)
        times = [beat + track_length * loop - offset for loop in loops for beat in beats if beat < track_length]
    else:
        times = [beat - offset for beat in beats]
        while times[-1] + step <= horizon:
            times.append(times[-1] + step)
    return [round(time, 3) for time in times if 0 <= time <= horizon]


def nearest_reachable(out_start: float, segment: Segment, low: float, high: float, beats: list[float]) -> float | None:
    start, end, speed = segment
    reachable = [source for source in (start + (beat - out_start) * speed for beat in beats) if low <= source <= high]
    return min(reachable, key=lambda source: abs(source - end), default=None)


def cut_range(segment: Segment, following: Segment | None, duration: float, talk: bool, keep_until: float) -> tuple[float, float]:
    start, end, speed = segment
    shortest = start + TRIM_MIN_KEEP * speed
    if following and following[0] == end:
        furthest = end + BEAT_MOVE_MAX * min(speed, following[2])
        return max(shortest, end - BEAT_MOVE_MAX * speed), min(furthest, following[1] - TRIM_MIN_KEEP * following[2])
    earliest = max(shortest, end - BEAT_SHRINK[talk] * speed)
    if following:
        return earliest, min(following[0], end + BEAT_MOVE_MAX * speed)
    if talk and end >= duration - TIME_ROUNDING:
        return end, end
    return max(earliest, min(keep_until, end)), end


def fit_to_beats(
    clips: list[list[Segment]], durations: list[float], beats: list[float], talk: bool, fps: int,
    keep_until: list[float] | None = None, overlaps: Sequence[float] = (),
) -> list[list[Segment]]:
    if not beats:
        return clips
    fitted = []
    out = 0.0
    for clip, (segments, duration, kept) in enumerate(zip(clips, durations, keep_until or [0.0] * len(clips))):
        out -= overlap_before(clip, overlaps)
        working = list(segments)
        for index, segment in enumerate(working):
            start, end, speed = segment
            following = working[index + 1] if index + 1 < len(working) else None
            low, high = cut_range(segment, following, duration, talk, kept)
            moved = nearest_reachable(out, segment, low, high, beats)
            if moved is not None:
                working[index] = (start, round(moved, 3), speed)
                if following and following[0] == end:
                    working[index + 1] = (round(moved, 3), *following[1:])
            out += rendered_length(working[index], fps)
        fitted.append(working)
    return fitted


def timeline_length(segments: list[Segment], fps: int) -> float:
    return sum(rendered_length(segment, fps) for segment in segments)


def transitions(lengths: list[float], seconds: float, fps: int) -> list[float]:
    overlap = round(seconds * fps) / fps
    return [overlap if overlap > 0 and min(first, second) >= TRANSITION_ROOM * overlap else 0.0 for first, second in zip(lengths, lengths[1:])]


def overlap_before(clip: int, overlaps: Sequence[float]) -> float:
    return overlaps[clip - 1] if clip and overlaps else 0.0


def clip_spans(clips: list[list[Segment]], fps: int, overlaps: Sequence[float] = ()) -> list[tuple[float, float]]:
    spans = []
    end = 0.0
    for clip, segments in enumerate(clips):
        start = end - overlap_before(clip, overlaps)
        end = start + timeline_length(segments, fps)
        spans.append((start, end))
    return spans


def matches_timeline(clips: list[list[Segment]], length: float, fps: int, overlaps: Sequence[float] = ()) -> bool:
    return abs(clip_spans(clips, fps, overlaps)[-1][1] - length) <= BEAT_LENGTH_TOLERANCE


def source_at(time: float, clips: list[list[Segment]], fps: int, overlaps: Sequence[float] = ()) -> tuple[int, float]:
    last = (0, 0.0)
    for clip, (segments, (out, _)) in enumerate(zip(clips, clip_spans(clips, fps, overlaps))):
        for segment in segments:
            start, end, speed = segment
            length = rendered_length(segment, fps)
            if time <= out + length:
                return clip, min(end, start + (time - out) * speed)
            out += length
            last = (clip, end)
    return last


def output_at(clip: int, source: float, clips: list[list[Segment]], fps: int, overlaps: Sequence[float] = ()) -> float:
    out = clip_spans(clips, fps, overlaps)[clip][0]
    for segment in clips[clip]:
        start, end, speed = segment
        if source <= start:
            return out
        if source <= end:
            return out + (source - start) / speed
        out += rendered_length(segment, fps)
    return out


def remap(time: float, before: list[list[Segment]], after: list[list[Segment]], fps: int, overlaps: Sequence[float] = ()) -> float:
    if before == after:
        return time
    return round(output_at(*source_at(time, before, fps, overlaps), after, fps, overlaps), 3)


def footage_to_keep(
    clips: list[list[Segment]], texts: list[dict], spoken: list[tuple[float, float, str]], fps: int, overlaps: Sequence[float] = (),
) -> list[float]:
    kept = [0.0] * len(clips)
    moments = [text["start"] + min(TEXT_READABLE, text["end"] - text["start"]) for text in texts]
    for clip_start, clip_end in clip_spans(clips, fps, overlaps):
        moments += [min(end, clip_end - TIME_ROUNDING) for start, end, text in spoken if text.strip() and start < clip_end and end > clip_start]
    for moment in moments:
        clip, source = source_at(moment, clips, fps, overlaps)
        kept[clip] = max(kept[clip], source)
    return kept


def snap_to_beat(time: float, beats: list[float]) -> float:
    near = [beat for beat in beats if abs(beat - time) <= BEAT_TEXT_SNAP]
    return min(near, key=lambda beat: abs(beat - time)) if near else time


def retimed_text(text: dict, move: Callable[[float], float], beats: list[float], length: float) -> dict | None:
    start, end = move(text["start"]), min(move(text["end"]), length)
    shown = end - start
    if shown <= 0 or shown < min(TEXT_FADE * 2, text["end"] - text["start"]) - TIME_ROUNDING:
        return None
    readable = min(TEXT_READABLE, shown)
    snapped_start = snap_to_beat(start, [beat for beat in beats if beat <= length - readable])
    snapped_end = min(snap_to_beat(end, beats), length)
    if snapped_end - snapped_start < readable:
        snapped_end = min(round(snapped_start + shown, 3), length)
    return {**text, "start": snapped_start, "end": snapped_end}


def retimed_segments(segments: list[tuple[float, float, str]], move: Callable[[float], float], length: float) -> list[tuple[float, float, str]]:
    moved = [(move(start), min(move(end), length), text) for start, end, text in segments]
    return [(start, end, text) for start, end, text in moved if end > start]


def atempo_chain(speed: float) -> list[str]:
    steps = []
    remaining = speed
    while remaining > ATEMPO_MAX:
        steps.append(f"atempo={ATEMPO_MAX}")
        remaining /= ATEMPO_MAX
    if remaining != 1.0:
        steps.append(f"atempo={remaining:g}")
    return steps


def parse_silences(log: str) -> list[tuple[float, float]]:
    starts = [float(value) for value in re.findall(r"silence_start: (-?[\d.]+)", log)]
    ends = [float(value) for value in re.findall(r"silence_end: ([\d.]+)", log)]
    return [(max(start, 0.0), end) for start, end in zip(starts, ends)]


def same_shape(clip: Clip, plan: Plan) -> bool:
    return abs(clip.width / clip.height - plan.width / plan.height) <= ASPECT_TOLERANCE * plan.width / plan.height


def tonemap(clip: Clip, hardware: bool) -> str:
    if not clip.hdr:
        return ""
    return HARDWARE_TONEMAP if hardware else SOFTWARE_TONEMAP


def steadying(clip: Clip, shake: str | None) -> str:
    if shake is None:
        return ""
    limit = int(min(clip.width, clip.height) * SHAKE_MAX_SHIFT)
    return (
        f"vidstabtransform=input={filter_path(shake)}:smoothing={SHAKE_SMOOTHING}:optzoom=0:zoom={SHAKE_ZOOM_PERCENT}"
        f":maxshift={limit}:crop=keep:interpol=bicubic,unsharp=5:5:0.8:3:3:0.4,"
    )


def video_graph(clip: Clip, plan: Plan, hardware: bool = True, shake: str | None = None) -> str:
    width, height = plan.width, plan.height
    tone = tonemap(clip, hardware) + steadying(clip, shake)
    finish = f"setsar=1,fps={plan.fps},format=yuv420p"
    if same_shape(clip, plan):
        return f"[0:v]{tone}scale={width}:{height},{finish}[vbase]"
    return ";".join([
        f"[0:v]{tone}split[bgsrc][fgsrc]",
        f"[bgsrc]scale={width // 4}:{height // 4}:force_original_aspect_ratio=increase,crop={width // 4}:{height // 4},boxblur=10,scale={width}:{height}[bg]",
        f"[fgsrc]scale={width}:{height}:force_original_aspect_ratio=decrease[fg]",
        f"[bg][fg]overlay=(W-w)/2:(H-h)/2,{finish}[vbase]",
    ])


def audio_chain(plan: Plan) -> str:
    steps = ["aresample=48000", "aformat=sample_fmts=fltp:channel_layouts=stereo", "highpass=f=80"]
    if plan.trim:
        steps.append("afftdn=nf=-25")
    return ",".join(steps)


def video_codec(hardware: bool, bitrate: str) -> list[str]:
    if hardware:
        return ["-c:v", "h264_videotoolbox", "-profile:v", "high", "-b:v", bitrate, "-maxrate", bitrate]
    return ["-c:v", "libx264", "-preset", "medium", "-profile:v", "high", "-crf", "17", "-maxrate", bitrate, "-bufsize", bitrate]


def clip_graph(clip: Clip, plan: Plan, segments: list[tuple[float, float, float]], hardware: bool = True, shake: str | None = None) -> str:
    audio_source = "[0:a]" if clip.has_audio else f"anullsrc=r=48000:cl=stereo,atrim=duration={clip.duration},"
    lines = [video_graph(clip, plan, hardware, shake), f"{audio_source}{audio_chain(plan)}[abase]"]
    count = len(segments)
    if count == 1 and segments[0] == (0.0, clip.duration, 1.0):
        lines += ["[vbase]null[v]", "[abase]anull[a]"]
        return ";".join(lines)
    lines.append(f"[vbase]split={count}" + "".join(f"[vs{index}]" for index in range(count)))
    lines.append(f"[abase]asplit={count}" + "".join(f"[as{index}]" for index in range(count)))
    pairs = []
    for index, (start, end, speed) in enumerate(segments):
        video_speed = "PTS-STARTPTS" if speed == 1.0 else f"(PTS-STARTPTS)/{speed:g},fps={plan.fps}"
        audio_speed = "".join(f",{step}" for step in atempo_chain(speed))
        lines.append(f"[vs{index}]trim=start={start}:end={end},setpts={video_speed}[vt{index}]")
        lines.append(f"[as{index}]atrim=start={start}:end={end},asetpts=PTS-STARTPTS{audio_speed}[at{index}]")
        pairs.append(f"[vt{index}][at{index}]")
    lines.append("".join(pairs) + f"concat=n={count}:v=1:a=1[v][a]")
    return ";".join(lines)


def join_graph(lengths: list[float], overlaps: list[float]) -> str:
    lines = []
    video, audio = "[0:v]", "[0:a]"
    end = lengths[0]
    for index, (length, overlap) in enumerate(zip(lengths[1:], overlaps), start=1):
        last = index == len(overlaps)
        joined_video, joined_audio = ("[v]", "[a]") if last else (f"[v{index}]", f"[a{index}]")
        if overlap:
            lines.append(f"{video}[{index}:v]xfade=transition=fade:duration={overlap:g}:offset={round(end - overlap, 3):g},format=yuv420p{joined_video}")
            lines.append(f"{audio}[{index}:a]acrossfade=d={overlap:g}:c1=qsin:c2=qsin{joined_audio}")
        else:
            lines.append(f"{video}{audio}[{index}:v][{index}:a]concat=n=2:v=1:a=1{joined_video}{joined_audio}")
        video, audio = joined_video, joined_audio
        end += length - overlap
    return ";".join(lines)


def quiet_spans(times: list[float], levels: list[float]) -> list[tuple[float, float]]:
    if not levels:
        return []
    threshold = max(levels) + QUIET_BELOW_PEAK_DB
    spans = []
    start = None
    for at, level in zip(times + [times[-1]], levels + [threshold]):
        if level < threshold and start is None:
            start = at
        if level >= threshold and start is not None:
            spans.append((round(start, 2), round(at, 2)))
            start = None
    return [(begin, end) for begin, end in spans if end - begin >= QUIET_MIN_SECONDS]


def energy_sections(times: list[float], levels: list[float]) -> list[tuple[float, float]]:
    buckets: dict[int, list[float]] = {}
    for at, level in zip(times, levels):
        buckets.setdefault(int(at / ENERGY_SECTION_SECONDS), []).append(level)
    peak = max(levels, default=0.0)
    return [(index * ENERGY_SECTION_SECONDS, round(sum(values) / len(values) - peak, 1)) for index, values in sorted(buckets.items())]


def music_summary(tempo: float, beats: list[float], times: list[float], levels: list[float]) -> dict:
    return {
        "tempo": round(tempo, 1),
        "beats": [round(beat, 2) for beat in beats],
        "quiet": quiet_spans(times, levels),
        "energy": energy_sections(times, levels),
    }


LISTEN_PROMPT = (
    "You are the ears of a video editor who cannot hear. Listen to this whole music track and describe it "
    "so they can choose it for short nature, walk and pet videos and cut to it. Be concrete about sound, not "
    "flattering. Give times in seconds from the start. In sections, cover the whole track, marking where the "
    "energy changes, instruments enter or drop out, and how it ends (fade or hard stop)."
)
LISTEN_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "summary": {"type": "STRING"},
        "moods": {"type": "ARRAY", "items": {"type": "STRING"}},
        "genre": {"type": "STRING"},
        "instruments": {"type": "ARRAY", "items": {"type": "STRING"}},
        "vocals": {"type": "STRING"},
        "energy": {"type": "STRING", "enum": ["low", "medium", "high"]},
        "sections": {"type": "ARRAY", "items": {
            "type": "OBJECT",
            "properties": {"start": {"type": "NUMBER"}, "end": {"type": "NUMBER"}, "sound": {"type": "STRING"}},
            "required": ["start", "end", "sound"],
        }},
        "ending": {"type": "STRING"},
        "suits": {"type": "ARRAY", "items": {"type": "STRING"}},
        "avoid_for": {"type": "ARRAY", "items": {"type": "STRING"}},
    },
    "required": ["summary", "moods", "genre", "instruments", "vocals", "energy", "sections", "ending", "suits", "avoid_for"],
}


class InvalidListening(ValueError):
    pass


def listen_prompt(duration: float) -> str:
    return f"{LISTEN_PROMPT} The track is {duration:.1f} seconds long; no time may exceed that."


def parse_listening(text: str, model: str, duration: float) -> dict:
    try:
        heard = json.loads(text)
    except json.JSONDecodeError as error:
        raise InvalidListening(f"the description is not JSON: {text[:200]}") from error
    missing = [field for field in LISTEN_SCHEMA["required"] if field not in heard]
    if missing:
        raise InvalidListening(f"the description lacks {', '.join(missing)}")
    sections = sorted(
        (section | {"end": round(min(section["end"], duration), 1)} for section in heard["sections"] if section["start"] < duration),
        key=lambda section: section["start"],
    )
    return heard | {"sections": sections, "model": model, "duration": round(duration, 1)}


def text_size(width: int, height: int, scale: float | None) -> int:
    return max(12, int(min(width, height) * (scale or TEXT_SIZE)))


def text_top(anchor: str | float, block_height: int, height: int, bottom_limit: float | None) -> int:
    centre = anchor if isinstance(anchor, (int, float)) else TEXT_ANCHORS[anchor]
    if bottom_limit is not None:
        centre = min(centre, bottom_limit)
    top = int(centre * height - block_height / 2)
    return max(0, min(top, height - block_height))


def text_lines(texts: list[dict], first_input: int, video: str, name: str = "", fps: int = STANDARD_FPS[2]) -> tuple[list[str], str]:
    lines = []
    for index, text in enumerate(texts, start=first_input):
        start, end = text["start"], text["end"]
        fade_out = max(start, end - TEXT_FADE)
        moved = f"fps={fps},{text['motion']}," if text.get("motion") else ""
        lines.append(f"[{index}:v]format=rgba,{moved and 'format=yuva444p,'}{moved}fade=t=in:st={start}:d={TEXT_FADE}:alpha=1,fade=t=out:st={fade_out}:d={TEXT_FADE}:alpha=1[{name}t{index}]")
        lines.append(f"{video}[{name}t{index}]overlay=0:0:enable='between(t,{start},{end})'[{name}v{index}]")
        video = f"[{name}v{index}]"
    return lines, video


def render_graph(
    texts: list[dict], music: dict | None, duration: float, speechy: bool, original_volume: float,
    video: str = "[0:v]", audio: str = "[0:a]", first_input: int = 1, fps: int = STANDARD_FPS[2],
) -> str:
    lines, video = text_lines(texts, first_input, video, fps=fps)
    lines.append(f"{video}format=yuv420p[v]")
    if music is None:
        lines.append(f"{audio}{FINAL_LOUDNESS},volume={original_volume:g}[a]")
        return ";".join(lines)
    lines.append(f"{audio}volume={original_volume:g}[orig]")
    music_input = len(texts) + first_input
    fade_out = max(0.0, duration - MUSIC_FADE_OUT)
    lines.append(
        f"[{music_input}:a]atrim=start={music.get('start', 0)},asetpts=PTS-STARTPTS,atrim=duration={duration},"
        f"aresample=48000,aformat=channel_layouts=stereo,loudnorm=I={MUSIC_LOUDNESS[speechy]},volume={music.get('volume', 1.0):g},"
        f"afade=t=in:d={MUSIC_FADE_IN},afade=t=out:st={fade_out}:d={MUSIC_FADE_OUT}[music]"
    )
    if speechy:
        lines.append("[orig]asplit=2[voice][key]")
        lines.append("[music][key]sidechaincompress=threshold=0.02:ratio=8:attack=20:release=500[ducked]")
        lines.append(f"[voice][ducked]amix=inputs=2:normalize=0:duration=first,{FINAL_LOUDNESS}[a]")
        return ";".join(lines)
    lines.append(f"[orig][music]amix=inputs=2:normalize=0:duration=first,{FINAL_LOUDNESS}[a]")
    return ";".join(lines)


def caption_texts(segments: list[tuple[float, float, str]], duration: float) -> list[dict]:
    texts = []
    for start, end, text in segments:
        words = "".join(char for char in text if not has_emoji(char)).strip()
        start, end = round(max(0.0, start), 2), round(min(end, duration), 2)
        if words and end > start:
            texts.append({"text": words, "start": start, "end": end, "anchor": CAPTION_ANCHOR, "size": CAPTION_SIZE})
    return texts


def draft_edit(plan: Plan) -> dict:
    return {"music": None, "texts": []}


def original_volume(edit: dict, kind: str) -> float:
    if "originalVolume" in edit:
        return float(edit["originalVolume"])
    return ORIGINAL_VOLUME_BY_KIND[kind] if edit.get("music") else 1.0


class InvalidEdit(ValueError):
    pass


def has_emoji(text: str) -> bool:
    return any(ord(char) >= 0x1F000 or 0x2600 <= ord(char) <= 0x27BF or ord(char) == 0xFE0F for char in text)


def validate_edit(edit: dict, duration: float, music_exists: bool) -> None:
    for index, text in enumerate(edit.get("texts", []), start=1):
        if not str(text.get("text", "")).strip():
            raise InvalidEdit(f"text {index} is empty")
        if has_emoji(text["text"]):
            raise InvalidEdit(f"text {index} has an emoji, which the on-screen font cannot draw")
        if not 0 <= text["start"] < text["end"] <= duration + 0.05:
            raise InvalidEdit(f"text {index} runs {text['start']}-{text['end']}s, outside 0-{duration:.1f}s")
        anchor = text.get("anchor", "top")
        if not isinstance(anchor, (int, float)) and anchor not in TEXT_ANCHORS:
            raise InvalidEdit(f"text {index} anchor must be one of {', '.join(TEXT_ANCHORS)} or a 0-1 fraction")
    volume = edit.get("originalVolume", 1.0)
    if not isinstance(volume, (int, float)) or volume < 0:
        raise InvalidEdit(f"originalVolume must be a number of 0 or more, not {volume!r}")
    if not edit.get("music") and volume > 1:
        raise InvalidEdit(f"originalVolume {volume:g} would clip without music; without music it can only lower the recording (0-1)")
    tempo = edit.get("tempo")
    if tempo is not None and not (isinstance(tempo, dict) and isinstance(tempo.get("bpm"), (int, float)) and TEMPO_RANGE[0] <= tempo["bpm"] <= TEMPO_RANGE[1]):
        raise InvalidEdit(f"tempo must be {{\"bpm\": {TEMPO_RANGE[0]}-{TEMPO_RANGE[1]}, \"first\": seconds}}, not {tempo!r}")
    if tempo is not None and (not isinstance(tempo.get("first", 0.0), (int, float)) or tempo.get("first", 0.0) < 0):
        raise InvalidEdit(f"tempo first must be a number of 0 or more, not {tempo['first']!r}")
    if edit.get("music") and not music_exists:
        raise InvalidEdit(f"music track {edit['music'].get('track')} not found in the music folder")


def with_attribution(description: str, attribution: str) -> str:
    attribution = attribution.strip()
    if not attribution or attribution in description:
        return description
    return f"{description.rstrip()}\n\n{attribution}" if description.strip() else attribution


def thumbnail_times(duration: float) -> list[float]:
    step = duration / (THUMB_CANDIDATES + 1)
    return [round(step * index, 3) for index in range(1, THUMB_CANDIDATES + 1)]


def thumbnail_filter(width: int, height: int, size: tuple[int, int]) -> str:
    target_width, target_height = size
    if width * target_height == height * target_width:
        return f"scale={target_width}:{target_height}"
    return (
        f"split[bg][fg];[bg]scale={target_width}:{target_height}:force_original_aspect_ratio=increase,"
        f"crop={target_width}:{target_height},boxblur=20[blurred];[fg]scale=-2:{target_height}[front];"
        "[blurred][front]overlay=(W-w)/2:(H-h)/2"
    )


def timestamp(seconds: float) -> str:
    whole = int(seconds)
    hours, remainder = divmod(whole, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


def transcript_lines(segments: list[tuple[float, float, str]]) -> list[str]:
    return [f"[{timestamp(start)}] {text.strip()}" for start, _, text in segments if text.strip()]


def srt_time(seconds: float) -> str:
    whole, millis = divmod(round(seconds * 1000), 1000)
    minutes, secs = divmod(whole, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def srt_text(segments: list[tuple[float, float, str]]) -> str:
    spoken = [(start, end, text.strip()) for start, end, text in segments if text.strip()]
    return "\n".join(f"{index}\n{srt_time(start)} --> {srt_time(end)}\n{text}\n" for index, (start, end, text) in enumerate(spoken, start=1))
